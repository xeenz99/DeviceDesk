"""Raggruppa le foto per persona, sul PC e senza internet (dopo il primo download dei modelli).

Usa due piccoli modelli open source di OpenCV (opencv_zoo, licenza Apache/MIT):
  - YuNet: trova i volti nella foto;
  - SFace: trasforma ogni volto in 128 numeri; volti della stessa persona hanno numeri «vicini».
I volti vengono poi raggruppati per somiglianza. I risultati (non le foto) restano in cache sul PC.
"""

import base64
import json
import os
import urllib.request

from core import android

URL_YUNET = "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx"
URL_SFACE = "https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx"
SOGLIA = 0.42          # somiglianza (coseno) oltre la quale due volti sono la stessa persona
LATO_MAX = 1280        # le foto vengono ridotte prima di cercare i volti
VOLTO_MIN = 48         # volti più piccoli (in pixel) vengono ignorati: troppo pochi dettagli


def disponibile():
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
        return True
    except Exception:
        return False


def cartella():
    p = os.path.join(android.cartella_dati(), "volti")
    os.makedirs(p, exist_ok=True)
    return p


def modelli(log=print):
    """Percorsi dei due modelli; li scarica la prima volta (circa 40 MB)."""
    out = []
    for url in (URL_YUNET, URL_SFACE):
        p = os.path.join(cartella(), os.path.basename(url))
        if not os.path.exists(p) or os.path.getsize(p) < 100_000:
            log(f"Scarico il modello {os.path.basename(url)} (solo la prima volta)…")
            req = urllib.request.Request(url, headers={"User-Agent": "DeviceDesk"})
            with urllib.request.urlopen(req, timeout=120) as r:
                dati = r.read()
            if len(dati) < 100_000:
                raise RuntimeError("download del modello non riuscito")
            with open(p + ".part", "wb") as f:
                f.write(dati)
            os.replace(p + ".part", p)
        out.append(p)
    return out


def _carica_bgr(path):
    import numpy as np
    from PIL import Image, ImageOps
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
    except Exception:
        pass
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((LATO_MAX, LATO_MAX))
        return np.ascontiguousarray(np.asarray(im)[:, :, ::-1])


class Riconoscitore:
    def __init__(self, log=print):
        import cv2
        yunet, sface = modelli(log)
        self.cv2 = cv2
        self.det = cv2.FaceDetectorYN.create(yunet, "", (320, 320), 0.85, 0.3, 5000)
        self.rec = cv2.FaceRecognizerSF.create(sface, "")

    def volti(self, path):
        """[(vettore[128] normalizzato, riquadro(x, y, w, h), immagine_volto_bgr)]"""
        import numpy as np
        img = _carica_bgr(path)
        h, w = img.shape[:2]
        self.det.setInputSize((w, h))
        _, trovati = self.det.detect(img)
        out = []
        if trovati is None:
            return out
        for f in trovati:
            if min(f[2], f[3]) < VOLTO_MIN:
                continue
            allineato = self.rec.alignCrop(img, f)
            v = self.rec.feature(allineato).flatten().astype("float32")
            v /= (np.linalg.norm(v) or 1)
            out.append((v, tuple(int(x) for x in f[:4]), allineato))
        return out


# --------------------------------------------------------------------------- cache
def _file_cache():
    return os.path.join(cartella(), "volti.json")


def carica_cache():
    try:
        with open(_file_cache(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def salva_cache(cache):
    tmp = _file_cache() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cache, f)
    os.replace(tmp, _file_cache())


def _codifica(v):
    import numpy as np
    return base64.b64encode(np.asarray(v, dtype="float16").tobytes()).decode()


def _decodifica(s):
    import numpy as np
    return np.frombuffer(base64.b64decode(s), dtype="float16").astype("float32")


def analizza(percorsi, log=print, stop=None, avanzamento=None):
    """Trova i volti in tutte le foto (riusando la cache). Restituisce la cache aggiornata."""
    import cv2
    cache = carica_cache()
    mancanti = []
    for p in percorsi:
        try:
            mt = int(os.path.getmtime(p))
        except OSError:
            continue
        if cache.get(p, {}).get("mt") != mt:
            mancanti.append((p, mt))
    if not mancanti:
        return cache
    r = Riconoscitore(log)
    miniature = os.path.join(cartella(), "miniature")
    os.makedirs(miniature, exist_ok=True)
    for i, (p, mt) in enumerate(mancanti, 1):
        if stop is not None and stop.is_set():
            break
        voci = []
        try:
            for j, (v, box, volto) in enumerate(r.volti(p)):
                nome = f"{abs(hash((p, mt, j))) % 10**12}.jpg"
                ok, buf = cv2.imencode(".jpg", cv2.resize(volto, (96, 96)))
                if ok:  # imencode + open: cv2.imwrite non gestisce le cartelle con lettere accentate
                    with open(os.path.join(miniature, nome), "wb") as fm:
                        fm.write(buf.tobytes())
                voci.append({"v": _codifica(v), "box": box, "mini": nome})
        except Exception as exc:
            log(f"Saltata {os.path.basename(p)}: {exc}")
        cache[p] = {"mt": mt, "volti": voci}
        if avanzamento:
            avanzamento(i, len(mancanti))
        if i % 50 == 0:
            salva_cache(cache)
    salva_cache(cache)
    return cache


def raggruppa(cache, percorsi=None, soglia=SOGLIA):
    """Gruppi di volti simili: [{"volti": [(percorso, mini)], "foto": set, "centro": vettore}] dal più numeroso."""
    import numpy as np
    ammessi = set(percorsi) if percorsi is not None else None
    gruppi = []
    for p, c in cache.items():
        if ammessi is not None and p not in ammessi:
            continue
        for v in c.get("volti", []):
            vec = _decodifica(v["v"])
            migliore, sim = None, soglia
            for g in gruppi:
                s = float(np.dot(g["centro"], vec))
                if s >= sim:
                    migliore, sim = g, s
            if migliore is None:
                gruppi.append({"volti": [(p, v["mini"])], "foto": {p}, "somma": vec.copy(), "centro": vec.copy()})
            else:
                migliore["volti"].append((p, v["mini"]))
                migliore["foto"].add(p)
                migliore["somma"] += vec
                migliore["centro"] = migliore["somma"] / (np.linalg.norm(migliore["somma"]) or 1)
    gruppi.sort(key=lambda g: -len(g["foto"]))
    return gruppi


# --------------------------------------------------------------------------- nomi
def _file_nomi():
    return os.path.join(cartella(), "persone.json")


def carica_nomi():
    try:
        with open(_file_nomi(), encoding="utf-8") as f:
            return [(n, _decodifica(v)) for n, v in json.load(f)]
    except (OSError, ValueError):
        return []


def dai_nome(gruppo, nome):
    import numpy as np
    nomi = [(n, v) for n, v in carica_nomi() if float(np.dot(v, gruppo["centro"])) < 0.5]
    if nome:
        nomi.append((nome, gruppo["centro"]))
    with open(_file_nomi(), "w", encoding="utf-8") as f:
        json.dump([(n, _codifica(v)) for n, v in nomi], f, ensure_ascii=False)


def nome_di(gruppo, nomi=None):
    import numpy as np
    nomi = carica_nomi() if nomi is None else nomi
    migliore, sim = None, 0.5
    for n, v in nomi:
        s = float(np.dot(v, gruppo["centro"]))
        if s >= sim:
            migliore, sim = n, s
    return migliore
