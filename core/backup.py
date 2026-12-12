"""Backup del telefono sul PC.

Android (ADB):
  - foto, video, documenti, download, musica e media di WhatsApp: copia incrementale
    (la seconda volta copia solo i file nuovi o cambiati);
  - contatti (.vcf), SMS e registro chiamate (.csv) in una cartella con la data del backup;
  - il backup cifrato delle chat di WhatsApp (msgstore.db.crypt*), che WhatsApp sa ripristinare.
iPhone (pymobiledevice3): backup completo nello stesso formato di iTunes/Apple Devices.
"""

import csv
import datetime
import os
import re

from core import android
from core.sincronizza import elenco_remoto, q

WA = "/sdcard/Android/media/com.whatsapp/WhatsApp"
CARTELLE = {
    "foto": [("DCIM", "/sdcard/DCIM"), ("Pictures", "/sdcard/Pictures")],
    "video": [("Movies", "/sdcard/Movies")],
    "documenti": [("Documents", "/sdcard/Documents"), ("Download", "/sdcard/Download")],
    "musica": [("Music", "/sdcard/Music"), ("Recordings", "/sdcard/Recordings")],
    "whatsapp": [("WhatsApp/Media", WA + "/Media"), ("WhatsApp/Databases", WA + "/Databases"),
                 ("WhatsApp/Backups", WA + "/Backups")],
}
NOMI = {"foto": "Foto", "video": "Video", "documenti": "Documenti e download", "musica": "Musica e registrazioni",
        "whatsapp": "WhatsApp (foto, video e backup delle chat)", "rubrica": "Contatti, SMS e chiamate"}


def cartella_backup(base, modello):
    nome = re.sub(r'[\\/:*?"<>|]+', "_", modello or "Telefono").strip() or "Telefono"
    return os.path.join(base, nome)


# --------------------------------------------------------------------------- file
def _esiste(seriale, cartella):
    return android.shell(f"[ -d {q(cartella)} ] && echo si", seriale).strip() == "si"


def copia_file(seriale, dest, scelte, log=print, stop=None, avanzamento=None):
    """Copia incrementale delle cartelle scelte in dest/File. Restituisce (copiati, saltati, byte)."""
    copiati = saltati = byte = 0
    radice = os.path.join(dest, "File")
    for chiave in scelte:
        for nome, remota in CARTELLE.get(chiave, []):
            if stop is not None and stop.is_set():
                return copiati, saltati, byte
            if not _esiste(seriale, remota):
                continue
            locale = os.path.join(radice, *nome.split("/"))
            log(f"Controllo {remota}…")
            remoti = elenco_remoto(seriale, remota)
            mancanti = []
            for rel, dim in remoti.items():
                p = os.path.join(locale, *rel.split("/"))
                try:
                    if os.path.getsize(p) == dim:
                        saltati += 1
                        continue
                except OSError:
                    pass
                mancanti.append((rel, dim, p))
            if not mancanti:
                log(f"  {nome}: già tutto salvato ({len(remoti)} file)")
                continue
            log(f"  {nome}: {len(mancanti)} file da copiare")
            for i, (rel, dim, p) in enumerate(mancanti, 1):
                if stop is not None and stop.is_set():
                    return copiati, saltati, byte
                os.makedirs(os.path.dirname(p), exist_ok=True)
                parziale = p + ".part"
                android.adb("pull", "-a", f"{remota}/{rel}", parziale, seriale=seriale,
                            timeout=max(120, dim // (5 * 1024 * 1024)))
                try:
                    if os.path.getsize(parziale) == dim:
                        os.replace(parziale, p)
                        copiati += 1
                        byte += dim
                    else:
                        os.remove(parziale)
                        log(f"  copia incompleta, la riprovo la prossima volta: {rel}")
                except OSError:
                    log(f"  non copiato: {rel}")
                if avanzamento:
                    avanzamento(nome, i, len(mancanti))
    return copiati, saltati, byte


# --------------------------------------------------------------------------- rubrica, SMS, chiamate
RIGA = re.compile(r"^Row: \d+ ", re.M)


def _righe(testo):
    parti = RIGA.split(testo)
    return [p.rstrip("\n") for p in parti[1:]]


def parse_contatti(testo):
    """content query su .../data con projection display_name:mimetype:data1 → {nome: {"tel": [], "email": []}}"""
    contatti = {}
    for r in _righe(testo):
        m = re.match(r"display_name=(.*?), mimetype=(.*?), data1=(.*)$", r, re.S)
        if not m:
            continue
        nome, tipo, valore = m.group(1).strip(), m.group(2), m.group(3).strip()
        if not nome or nome == "NULL" or valore in ("", "NULL"):
            continue
        c = contatti.setdefault(nome, {"tel": [], "email": []})
        if tipo.endswith("phone_v2") and valore not in c["tel"]:
            c["tel"].append(valore)
        elif tipo.endswith("email_v2") and valore not in c["email"]:
            c["email"].append(valore)
    return {n: c for n, c in contatti.items() if c["tel"] or c["email"]}


def vcard(contatti):
    righe = []
    for nome, c in sorted(contatti.items(), key=lambda x: x[0].lower()):
        n = nome.replace(",", r"\,").replace(";", r"\;")
        righe += ["BEGIN:VCARD", "VERSION:3.0", f"FN:{n}", f"N:{n};;;;"]
        righe += [f"TEL;TYPE=CELL:{t}" for t in c["tel"]]
        righe += [f"EMAIL:{e}" for e in c["email"]]
        righe.append("END:VCARD")
    return "\r\n".join(righe) + "\r\n"


def parse_sms(testo):
    """projection address:date:type:body (body per ultimo: può contenere virgole e a capo)."""
    out = []
    for r in _righe(testo):
        m = re.match(r"address=(.*?), date=(\d+), type=(\d+), body=(.*)$", r, re.S)
        if not m:
            continue
        data = datetime.datetime.fromtimestamp(int(m.group(2)) / 1000)
        out.append({"data": data.strftime("%Y-%m-%d %H:%M"), "numero": m.group(1),
                    "verso": {"1": "ricevuto", "2": "inviato"}.get(m.group(3), m.group(3)),
                    "testo": m.group(4)})
    return out


def parse_chiamate(testo):
    out = []
    for r in _righe(testo):
        m = re.match(r"number=(.*?), name=(.*?), date=(\d+), duration=(\d+), type=(\d+)", r)
        if not m:
            continue
        data = datetime.datetime.fromtimestamp(int(m.group(3)) / 1000)
        out.append({"data": data.strftime("%Y-%m-%d %H:%M"), "numero": m.group(1),
                    "nome": "" if m.group(2) == "NULL" else m.group(2), "secondi": int(m.group(4)),
                    "tipo": {"1": "ricevuta", "2": "fatta", "3": "persa", "5": "rifiutata"}.get(m.group(5), m.group(5))})
    return out


def _csv(percorso, righe, campi):
    with open(percorso, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=campi, delimiter=";")
        w.writeheader()
        w.writerows(righe)


def salva_rubrica(seriale, dest, log=print):
    """Contatti, SMS e chiamate in dest/<data>. Restituisce un riassunto {"contatti": n, ...} (None = non leggibile)."""
    cartella = os.path.join(dest, "Rubrica " + datetime.datetime.now().strftime("%Y-%m-%d %H.%M"))
    os.makedirs(cartella, exist_ok=True)
    esito = {}
    log("Leggo i contatti…")
    t = android.shell("content query --uri content://com.android.contacts/data "
                      "--projection display_name:mimetype:data1", seriale, timeout=180)
    contatti = parse_contatti(t)
    esito["contatti"] = len(contatti) if contatti or "Row:" in t or "No result" in t else None
    if contatti:
        with open(os.path.join(cartella, "contatti.vcf"), "w", encoding="utf-8") as f:
            f.write(vcard(contatti))
    log("Leggo gli SMS…")
    t = android.shell("content query --uri content://sms --projection address:date:type:body", seriale, timeout=300)
    sms = parse_sms(t)
    esito["sms"] = len(sms) if sms or "No result" in t else None
    if sms:
        _csv(os.path.join(cartella, "sms.csv"), sms, ["data", "numero", "verso", "testo"])
    log("Leggo il registro chiamate…")
    t = android.shell("content query --uri content://call_log/calls "
                      "--projection number:name:date:duration:type", seriale, timeout=180)
    chiamate = parse_chiamate(t)
    esito["chiamate"] = len(chiamate) if chiamate or "No result" in t else None
    if chiamate:
        _csv(os.path.join(cartella, "chiamate.csv"), chiamate, ["data", "numero", "nome", "secondi", "tipo"])
    if not any(esito.values()):
        try:
            os.rmdir(cartella)
        except OSError:
            pass
    return esito


def backup_android(seriale, base, modello, scelte, log=print, stop=None, avanzamento=None):
    dest = cartella_backup(base, modello)
    os.makedirs(dest, exist_ok=True)
    riass = {"cartella": dest}
    file_scelti = [s for s in scelte if s in CARTELLE]
    if file_scelti:
        riass["copiati"], riass["saltati"], riass["byte"] = copia_file(seriale, dest, file_scelti, log, stop, avanzamento)
    if "rubrica" in scelte and not (stop is not None and stop.is_set()):
        riass["rubrica"] = salva_rubrica(seriale, dest, log)
    return riass


# --------------------------------------------------------------------------- iPhone
def backup_iphone(seriale, base, modello, log=print, avanzamento=None):
    """Backup completo (come iTunes). Se sull'iPhone è attivo «Codifica backup» resta cifrato."""
    from core import ios
    try:
        from pymobiledevice3.services.mobilebackup2 import Mobilebackup2Service
    except Exception as exc:
        raise ios.ErroreIOS("Componente iPhone non disponibile.") from exc
    dest = cartella_backup(base, modello)
    os.makedirs(dest, exist_ok=True)
    log("Backup dell'iPhone: tienilo sbloccato e collegato. La prima volta può durare a lungo.")
    servizio = Mobilebackup2Service(ios._lockdown(seriale))

    def progresso(p):
        if avanzamento:
            try:
                avanzamento("iPhone", float(p), 100.0)
            except (TypeError, ValueError):
                pass
    ios._s(servizio.backup(full=True, backup_directory=dest, progress_callback=progresso))
    log("Backup dell'iPhone completato.")
    return {"cartella": dest}


# --------------------------------------------------------------------------- ripristino (dopo la riparazione)
def ripristina_android(seriale, cartella, log=print, stop=None, avanzamento=None):
    """Rimette sul telefono foto, video, documenti e media salvati da backup_android (cartella …/File).
    Copia solo i file che sul telefono mancano. I contatti (.vcf) si aprono sul telefono per importarli."""
    radice = os.path.join(cartella, "File")
    copiati = 0
    for voci in CARTELLE.values():
        for nome, remota in voci:
            locale = os.path.join(radice, *nome.split("/"))
            if not os.path.isdir(locale):
                continue
            presenti = elenco_remoto(seriale, remota) if _esiste(seriale, remota) else {}
            da_copiare = []
            for base, _, files in os.walk(locale):
                for f in files:
                    p = os.path.join(base, f)
                    rel = os.path.relpath(p, locale).replace("\\", "/")
                    if presenti.get(rel) != os.path.getsize(p):
                        da_copiare.append((p, rel))
            if da_copiare:
                log(f"Rimetto {nome}: {len(da_copiare)} file…")
            for i, (p, rel) in enumerate(da_copiare, 1):
                if stop is not None and stop.is_set():
                    return copiati
                dest = f"{remota}/{rel}"
                android.shell(f"mkdir -p {q(dest.rsplit('/', 1)[0])}", seriale)
                android.adb("push", p, dest, seriale=seriale, timeout=max(120, os.path.getsize(p) // (5 * 1024 * 1024)))
                copiati += 1
                if avanzamento:
                    avanzamento(nome, i, len(da_copiare))
    if copiati:
        android.shell("am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d file:///sdcard/DCIM", seriale)
    vcf = []
    for base, _, files in os.walk(cartella):
        vcf += [os.path.join(base, f) for f in files if f.lower().endswith(".vcf")]
    if vcf:
        ultimo = max(vcf, key=os.path.getmtime)
        android.adb("push", ultimo, "/sdcard/Download/contatti_devicedesk.vcf", seriale=seriale, timeout=60)
        android.shell("am start -a android.intent.action.VIEW -d file:///sdcard/Download/contatti_devicedesk.vcf "
                      "-t text/x-vcard", seriale)
        log("Contatti copiati: sul telefono conferma l'importazione.")
    log(f"Ripristino completato: {copiati} file rimessi sul telefono.")
    return copiati


def ripristina_iphone(seriale, cartella, log=print, avanzamento=None):
    """Ripristina sull'iPhone un backup completo fatto con DeviceDesk (come iTunes)."""
    import inspect
    from core import ios
    from pymobiledevice3.services.mobilebackup2 import Mobilebackup2Service
    servizio = Mobilebackup2Service(ios._lockdown(seriale))
    # il backup è in una sottocartella con l'UDID: il servizio vuole la cartella che la contiene
    log("Ripristino dell'iPhone: tienilo collegato, si riavvierà alla fine.")
    parametri = inspect.signature(servizio.restore).parameters
    opz = {"backup_directory": cartella, "system": False, "reboot": True, "copy": False, "settings": True,
           "remove": False, "password": ""}

    def progresso(p):
        if avanzamento:
            try:
                avanzamento("iPhone", float(p), 100.0)
            except (TypeError, ValueError):
                pass
    if "progress_callback" in parametri:
        opz["progress_callback"] = progresso
    ios._s(servizio.restore(**{k: v for k, v in opz.items() if k in parametri}))
    log("Ripristino dell'iPhone completato.")
