"""Schede di riparazione: accettazione del dispositivo, test prima/dopo, archivio.

Ogni scheda è una cartella in Documenti\\DeviceDesk\\Riparazioni\\<numero> con:
  scheda.json   tutti i dati (cliente, dispositivo, difetto, preventivo, test...)
  foto\\        le foto dei danni all'ingresso
  report e certificati generati
"""

import datetime as dt
import json
import os
import re
import shutil

STATI = ["Accettato", "In lavorazione", "Pronto", "Consegnato"]


def cartella_base():
    base = os.environ.get("DEVICEDESK_RIPARAZIONI") or os.path.join(os.path.expanduser("~"), "Documents",
                                                                     "DeviceDesk", "Riparazioni")
    os.makedirs(base, exist_ok=True)
    return base


def cartella(numero):
    return os.path.join(cartella_base(), numero)


def _nuovo_numero():
    anno = dt.date.today().year
    esistenti = [n for n in os.listdir(cartella_base()) if re.fullmatch(rf"{anno}-\d{{4}}", n)]
    ultimo = max((int(n.split("-")[1]) for n in esistenti), default=0)
    return f"{anno}-{ultimo + 1:04d}"


def vuota():
    """Una scheda nuova, con tutti i campi."""
    return {
        "numero": "", "stato": STATI[0], "ingresso": dt.datetime.now().isoformat(timespec="minutes"),
        "cliente": {"nome": "", "telefono": "", "email": ""},
        "dispositivo": {"tipo": "", "marca": "", "modello": "", "codice_modello": "", "imei": "", "seriale": "",
                        "sistema": "", "colore": "", "batteria_pct": None, "cicli": None},
        "difetto": "", "sblocco": "", "accessori": "", "estetica": "", "foto": [],
        "preventivo": "", "acconto": "", "lavori": "", "note": "",
        "test_prima": {}, "test_dopo": {}, "consegna": "",
    }


def nuova():
    s = vuota()
    s["numero"] = _nuovo_numero()
    os.makedirs(os.path.join(cartella(s["numero"]), "foto"), exist_ok=True)
    salva(s)
    return s


def salva(s):
    d = cartella(s["numero"])
    os.makedirs(d, exist_ok=True)
    tmp = os.path.join(d, "scheda.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=2)
    os.replace(tmp, os.path.join(d, "scheda.json"))


def carica(numero):
    with open(os.path.join(cartella(numero), "scheda.json"), encoding="utf-8") as f:
        s = json.load(f)
    base = vuota()
    for k, v in base.items():          # campi aggiunti nelle versioni nuove
        if isinstance(v, dict):
            s[k] = {**v, **(s.get(k) or {})}
        else:
            s.setdefault(k, v)
    return s


def elenco(cerca=""):
    """Tutte le schede, dalla più recente. cerca: testo libero (cliente, modello, IMEI, numero)."""
    out = []
    for n in os.listdir(cartella_base()):
        if not os.path.exists(os.path.join(cartella(n), "scheda.json")):
            continue
        try:
            s = carica(n)
        except (OSError, ValueError):
            continue
        if cerca:
            testo = " ".join([s["numero"], s["cliente"]["nome"], s["cliente"]["telefono"], s["dispositivo"]["modello"],
                              s["dispositivo"]["imei"], s["dispositivo"]["seriale"], s["difetto"]]).lower()
            if not all(p in testo for p in cerca.lower().split()):
                continue
        out.append(s)
    out.sort(key=lambda s: (s.get("ingresso", ""), s["numero"]), reverse=True)
    return out


def elimina(numero):
    shutil.rmtree(cartella(numero), ignore_errors=True)


def aggiungi_foto(s, percorso):
    """Copia una foto dei danni nella cartella della scheda e la registra."""
    d = os.path.join(cartella(s["numero"]), "foto")
    os.makedirs(d, exist_ok=True)
    est = os.path.splitext(percorso)[1].lower() or ".jpg"
    nome = f"danno_{len(s['foto']) + 1:02d}_{dt.datetime.now():%H%M%S}{est}"
    shutil.copy2(percorso, os.path.join(d, nome))
    s["foto"].append(nome)
    return nome


def salva_foto_pil(s, immagine):
    """Salva una foto scattata con la webcam (immagine PIL)."""
    d = os.path.join(cartella(s["numero"]), "foto")
    os.makedirs(d, exist_ok=True)
    nome = f"danno_{len(s['foto']) + 1:02d}_{dt.datetime.now():%H%M%S}.jpg"
    immagine.convert("RGB").save(os.path.join(d, nome), quality=90)
    s["foto"].append(nome)
    return nome


def percorso_foto(s, nome):
    return os.path.join(cartella(s["numero"]), "foto", nome)


def riempi_da_diagnosi(s, d):
    """Copia nella scheda i dati letti dal telefono (diagnostica + identità)."""
    disp = s["dispositivo"]
    for k_scheda, k_diag in (("marca", "marca"), ("modello", "modello"), ("codice_modello", "codice_modello"),
                             ("sistema", "sistema"), ("seriale", "seriale"), ("imei", "imei"), ("colore", "colore")):
        if d.get(k_diag):
            disp[k_scheda] = d[k_diag]
    disp["tipo"] = "iPhone" if d.get("piattaforma") == "iOS" else "Android"
    b = d.get("batteria") or {}
    if b.get("capacita_pct"):
        disp["batteria_pct"] = b["capacita_pct"]
    if b.get("cicli") is not None:
        disp["cicli"] = b["cicli"]
    return s
