"""Riconoscimento del soggetto delle foto con un'IA locale (Ollama, sul PC: le foto non escono).

Segnala come "forse inutili" solo le foto senza persone E senza niente che valga la pena
conservare (documenti, scontrini, schermi, promemoria, scatti accidentali, foto senza valore).
Animali, paesaggi, viaggi, eventi, oggetti di valore ecc. non vengono mai segnalati.
"""

import base64
import io
import json
import urllib.request

try:
    from PIL import Image, ImageOps
except ImportError:
    Image = None

OLLAMA = "http://127.0.0.1:11434"
MODELLO = "qwen2.5vl:3b"   # leggero e veloce; con più tempo a disposizione: qwen2.5vl:7b

CATEGORIE = {
    "documento": "Documenti_scontrini",
    "scontrino": "Documenti_scontrini",
    "schermo": "Schermi_fotografati",
    "oggetto": "Oggetti_promemoria",
    "accidentale": "Scatti_accidentali",
    "altro": "Senza_valore",
}
PROMPT = (
    "Guarda questa foto scattata con uno smartphone e decidi se è un ricordo da conservare.\n"
    "Rispondi SOLO in JSON con le chiavi:\n"
    '"persone": true se si vede almeno una persona o un volto, altrimenti false;\n'
    '"da_conservare": true se la foto ha un valore come ricordo o un soggetto che vale la pena tenere: '
    "animali, paesaggi, viaggi, luoghi, monumenti, feste ed eventi, piatti di un'occasione, regali, "
    "opere d'arte, hobby, collezioni, auto o moto curate, oggetti di valore affettivo o economico, "
    "foto belle o creative. false se è una foto di servizio o senza soggetto;\n"
    '"categoria": una tra "documento", "scontrino", "schermo", "oggetto", "accidentale", "altro".\n'
    'Usa "documento" per fogli, appunti, lavagne, moduli, biglietti; "scontrino" per ricevute e fatture; '
    '"schermo" per foto di monitor, TV, telefoni; "oggetto" per prodotti, etichette, cartellini, parcheggi, '
    'foto fatte per ricordarsi qualcosa; "accidentale" per pavimento, soffitto, tasca, dita sull\'obiettivo, '
    'foto mosse senza soggetto; "altro" per tutto il resto.\n'
    "Nel dubbio rispondi da_conservare: true."
)


def _get(path, timeout=3):
    with urllib.request.urlopen(OLLAMA + path, timeout=timeout) as r:
        return json.loads(r.read().decode())


def _post(path, dati, timeout=120):
    req = urllib.request.Request(OLLAMA + path, data=json.dumps(dati).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def stato(modello=MODELLO):
    """('spento' | 'manca_modello' | 'pronto')"""
    try:
        nomi = {m.get("name", "") for m in _get("/api/tags").get("models", [])}
    except Exception:
        return "spento"
    return "pronto" if modello in nomi or f"{modello}:latest" in nomi else "manca_modello"


def scarica_modello(modello=MODELLO):
    """Scarica il modello (circa 3 GB la prima volta)."""
    _post("/api/pull", {"model": modello, "stream": False}, timeout=3 * 3600)


def _immagine_b64(path, lato=448):
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((lato, lato))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode()


def classifica(path, modello=MODELLO):
    """Restituisce il motivo ("Documenti_scontrini", …) oppure "" se la foto va bene."""
    r = _post("/api/generate", {"model": modello, "prompt": PROMPT, "images": [_immagine_b64(path)],
                                "format": "json", "stream": False, "options": {"temperature": 0}})
    try:
        dati = json.loads(r.get("response", "{}"))
    except json.JSONDecodeError:
        return ""
    def vero(v):
        return v is True or str(v).lower() == "true"
    # si segnala solo se non ci sono persone E non c'è niente che valga la pena conservare
    if vero(dati.get("persone")) or vero(dati.get("da_conservare", True)):
        return ""
    return CATEGORIE.get(str(dati.get("categoria", "")).lower().strip(), "Senza_valore")


TUTTE = ("Documenti_scontrini", "Schermi_fotografati", "Oggetti_promemoria", "Scatti_accidentali", "Senza_valore")


def analizza_soggetti(ops, log=print, stop=None, modello=MODELLO, cerca=None):
    """Classifica le foto non ancora segnalate. Modifica ops (campo motivo) e restituisce quante ne segnala."""
    from .organizer import e_screenshot
    candidati = [x for x in ops if x["tipo"] == "foto" and not x["motivo"] and not e_screenshot(x["path"])]
    segnalate = 0
    for i, x in enumerate(candidati, 1):
        if stop is not None and stop.is_set():
            log("Analisi dei soggetti interrotta.")
            break
        try:
            m = classifica(x["path"], modello)
        except Exception as exc:
            log(f"IA non raggiungibile: {exc}")
            break
        if m and (cerca is None or m in cerca):
            x["motivo"] = m
            segnalate += 1
        if i % 10 == 0 or i == len(candidati):
            log(f"IA soggetti: {i}/{len(candidati)} foto guardate · {segnalate} forse inutili")
    return segnalate
