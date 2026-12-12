"""Test guidati dei telefoni per le riparazioni, identità (IMEI, seriale) e corrente di ricarica.

Android: quasi tutto si comanda dal PC con ADB (vibrazione, colori a tutto schermo, tono di prova,
tasti e touch letti in tempo reale, sensori, fotocamere, Wi-Fi, Bluetooth, NFC, ricarica).
iPhone: Apple non permette di comandare questi test dal PC, quindi la lista si spunta a mano;
batteria e ricarica si leggono in automatico.
"""

import math
import os
import re
import struct
import subprocess
import tempfile
import threading
import time
import wave

from core import android

OK, KO, NT = "ok", "ko", "nt"
NOMI_ESITO = {OK: "OK", KO: "Difetto", NT: "Non provato"}

# chiave, nome, come si prova, azione automatica su Android (o None)
TEST = [
    ("touch", "Touch", "Passa il dito su tutto lo schermo: sul PC le zone toccate si colorano. "
                       "Le zone che restano grigie non rispondono.", "touch"),
    ("schermo", "Schermo e pixel", "Colori pieni a tutto schermo (scorri per cambiare colore): cerca pixel morti, "
                                   "macchie, aloni, righe e immagini rimaste impresse.", "colori"),
    ("altoparlante", "Altoparlante", "Suona un tono di prova: deve sentirsi forte e senza gracchiare.", "tono"),
    ("capsula", "Capsula (auricolare)", "Fai una chiamata (anche alla segreteria) e ascolta dall'orecchio.",
     "chiamata"),
    ("microfono", "Microfono", "Registra un vocale parlando normalmente e riascoltalo. Prova anche in vivavoce.",
     "registratore"),
    ("vibrazione", "Vibrazione", "Il telefono vibra per circa un secondo.", "vibra"),
    ("sensori", "Sensori (prossimità, luce, giroscopio…)", "Controllo che il telefono veda tutti i sensori. "
                                                           "In chiamata, coprendo la parte alta lo schermo deve spegnersi.",
     "sensori"),
    ("fotocamere", "Fotocamere", "Apri la fotocamera: prova tutte le posteriori (anche lo zoom), l'anteriore, "
                                 "la messa a fuoco e il flash.", "fotocamera"),
    ("tasti", "Tasti", "Premi volume su, volume giù e accensione: si spuntano da soli.", "tasti"),
    ("wifi", "Wi-Fi", "Il Wi-Fi si accende e vede le reti.", "radio"),
    ("bluetooth", "Bluetooth", "Il Bluetooth si accende.", "radio"),
    ("nfc", "NFC", "L'NFC è presente e si accende (pagamenti contactless).", "radio"),
    ("ricarica", "Ricarica", "Collega il caricatore: il telefono deve risultare in carica.", "ricarica"),
    ("biometria", "Impronta / Face ID", "Prova lo sblocco con impronta o con il volto.", None),
]


def risultati_vuoti():
    return {k: {"esito": NT, "nota": ""} for k, *_ in TEST}


def riassunto(risultati):
    """(ok, difetti, non provati)."""
    es = [r.get("esito", NT) for r in (risultati or {}).values()]
    return es.count(OK), es.count(KO), es.count(NT)


# =========================================================================== identità
def _luhn_ok(numero):
    if not numero.isdigit() or len(numero) != 15:
        return False
    tot = 0
    for i, c in enumerate(reversed(numero)):
        n = int(c)
        if i % 2:
            n *= 2
            n -= 9 if n > 9 else 0
        tot += n
    return tot % 10 == 0


def parse_parcel(testo):
    """Estrae il testo da una risposta «service call» (Parcel) di Android."""
    pezzi = re.findall(r"'([^']*)'", testo)
    return re.sub(r"\D", "", "".join(pezzi).replace(".", ""))


def imei_android(seriale):
    """IMEI se il telefono lo concede via cavo (su molti Android recenti no: allora stringa vuota)."""
    for cmd in ("service call iphonesubinfo 1 s16 com.android.shell",
                "service call iphonesubinfo 4 i32 0 s16 com.android.shell",
                "service call iphonesubinfo 1"):
        try:
            n = parse_parcel(android.shell(cmd, seriale))
        except Exception:
            continue
        if _luhn_ok(n[:15]):
            return n[:15]
    for prop in ("ril.imei", "persist.radio.imei", "ro.ril.oem.imei", "persist.sys.imei"):
        try:
            v = android.shell(f"getprop {prop}", seriale).strip()
        except Exception:
            continue
        if _luhn_ok(v):
            return v
    return ""


def mostra_imei(seriale):
    """Apre il compositore con *#06#: l'IMEI compare sullo schermo del telefono."""
    android.shell("am start -a android.intent.action.DIAL -d tel:*%2306%23", seriale)


def identita_android(seriale):
    prop = {}
    for riga in android.shell("getprop", seriale).splitlines():
        m = re.match(r"\[(.+?)\]: \[(.*)\]", riga)
        if m:
            prop[m.group(1)] = m.group(2)
    ser = prop.get("ril.serialnumber") or prop.get("ro.boot.serialno") or prop.get("ro.serialno") or ""
    return {"imei": imei_android(seriale), "seriale": ser.strip()}


def identita_ios(seriale):
    from core import ios
    v = ios._lockdown(seriale).all_values
    colori = {"1": "nero", "2": "bianco", "3": "oro", "4": "oro rosa", "5": "grigio siderale", "6": "rosso"}
    colore = str(v.get("DeviceEnclosureColor") or v.get("DeviceColor") or "")
    return {"imei": v.get("InternationalMobileEquipmentIdentity", "") or "",
            "seriale": v.get("SerialNumber", "") or "",
            "colore": colori.get(colore, "" if colore.startswith("#") or not colore else colore)}


# =========================================================================== comandi semplici (Android)
def vibra(seriale, ms=900):
    for cmd in (f"cmd vibrator_manager synced -f oneshot {ms}", f"cmd vibrator_manager synced oneshot {ms}",
                f"cmd vibrator vibrate -f {ms} devicedesk", f"cmd vibrator vibrate {ms}"):
        out = android.shell(cmd, seriale).lower()
        if not any(p in out for p in ("unknown", "error", "exception", "usage", "not found")):
            return True
    return False


def apri_fotocamera(seriale):
    android.shell("am start -a android.media.action.STILL_IMAGE_CAMERA", seriale)


def apri_registratore(seriale):
    out = android.shell("am start -a android.provider.MediaStore.RECORD_SOUND", seriale)
    if "Error" in out or "unable" in out.lower():
        android.shell("monkey -p com.sec.android.app.voicenote -c android.intent.category.LAUNCHER 1", seriale)


def apri_telefono(seriale):
    android.shell("am start -a android.intent.action.DIAL", seriale)


def risoluzione(seriale):
    out = android.shell("wm size", seriale)
    m = re.findall(r"(\d+)x(\d+)", out)
    if m:
        w, h = map(int, m[-1])  # «Override size» viene dopo «Physical size»
        return w, h
    return 1080, 2400


CARTELLA_TEL = "/sdcard/Download/DeviceDesk_test"


def _apri_media(seriale, remoto, mime, tabella):
    """Apre un file sul telefono con l'app predefinita (Galleria, lettore musicale)."""
    nome = remoto.rsplit("/", 1)[1]
    android.shell(f"am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d file://{remoto}", seriale)
    uri = None
    for _ in range(6):
        out = android.shell(f"content query --uri content://media/external/{tabella}/media --projection _id "
                            f"--where \"_display_name='{nome}'\"", seriale)
        m = re.search(r"_id=(\d+)", out)
        if m:
            uri = f"content://media/external/{tabella}/media/{m.group(1)}"
            break
        time.sleep(0.5)
    uri = uri or f"file://{remoto}"
    android.shell(f"am start -a android.intent.action.VIEW -d {uri} -t {mime} "
                  "--grant-read-uri-permission", seriale)


COLORI = [("1_rosso", (255, 0, 0)), ("2_verde", (0, 255, 0)), ("3_blu", (0, 0, 255)), ("4_bianco", (255, 255, 255)),
          ("5_nero", (0, 0, 0)), ("6_grigio", (128, 128, 128))]


def mostra_colori(seriale):
    """Copia sul telefono sei immagini di colore pieno e apre la prima: si scorre per le altre."""
    from PIL import Image
    w, h = risoluzione(seriale)
    tmp = tempfile.mkdtemp(prefix="dd_colori_")
    android.shell(f"mkdir -p {CARTELLA_TEL}", seriale)
    for nome, rgb in COLORI:
        p = os.path.join(tmp, f"devicedesk_{nome}.png")
        Image.new("RGB", (w, h), rgb).save(p)
        android.adb("push", p, f"{CARTELLA_TEL}/devicedesk_{nome}.png", seriale=seriale, timeout=60)
    _apri_media(seriale, f"{CARTELLA_TEL}/devicedesk_{COLORI[0][0]}.png", "image/png", "images")


def crea_tono(percorso, secondi=6, frequenza=1000):
    """Tono di prova: 2 s fisso, poi una scala dai bassi agli acuti (fa sentire gracchii e vibrazioni)."""
    campioni = 44100
    with wave.open(percorso, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(campioni)
        dati = bytearray()
        fase = 0.0
        n = int(secondi * campioni)
        for i in range(n):
            t = i / campioni
            f = frequenza if t < 2 else 150 * (8000 / 150) ** ((t - 2) / (secondi - 2))
            fase += 2 * math.pi * f / campioni
            dati += struct.pack("<h", int(0.8 * 32767 * math.sin(fase)))
        w.writeframes(bytes(dati))
    return percorso


def suona_tono(seriale):
    p = crea_tono(os.path.join(tempfile.mkdtemp(prefix="dd_tono_"), "devicedesk_tono.wav"))
    android.shell(f"mkdir -p {CARTELLA_TEL}", seriale)
    android.adb("push", p, f"{CARTELLA_TEL}/devicedesk_tono.wav", seriale=seriale, timeout=60)
    for cmd in ("cmd media_session volume --stream 3 --set 12", "media volume --stream 3 --set 12"):
        if "error" not in android.shell(cmd, seriale).lower():
            break
    _apri_media(seriale, f"{CARTELLA_TEL}/devicedesk_tono.wav", "audio/wav", "audio")


def pulisci_file_test(seriale):
    android.shell(f"rm -rf {CARTELLA_TEL}", seriale)


# =========================================================================== controlli letti dal telefono
SENSORI_ATTESI = {"android.sensor.accelerometer": "accelerometro", "android.sensor.proximity": "prossimità",
                  "android.sensor.light": "luminosità", "android.sensor.gyroscope": "giroscopio",
                  "android.sensor.magnetic_field": "bussola"}


def parse_sensori(testo):
    tipi = set(re.findall(r"type:\s*(android\.sensor\.[a-z_]+)", testo))
    if not tipi:  # formati più vecchi: «| android.sensor.proximity |»
        tipi = set(re.findall(r"(android\.sensor\.[a-z_]+)", testo))
    return tipi


def sensori(seriale):
    """(presenti, mancanti) tra quelli che quasi tutti i telefoni hanno."""
    tipi = parse_sensori(android.shell("dumpsys sensorservice", seriale, timeout=30))
    presenti = [n for t, n in SENSORI_ATTESI.items() if t in tipi]
    mancanti = [n for t, n in SENSORI_ATTESI.items() if t not in tipi]
    return presenti, mancanti, len(tipi)


def parse_fotocamere(testo):
    m = re.search(r"Number of camera devices:\s*(\d+)", testo)
    return int(m.group(1)) if m else None


def fotocamere(seriale):
    return parse_fotocamere(android.shell("dumpsys media.camera", seriale, timeout=30))


def parse_radio(wifi, bt, nfc):
    r = {}
    w = wifi.lower()
    if "wifi is enabled" in w or "wi-fi is enabled" in w:
        r["wifi"] = "acceso"
    elif "wifi is disabled" in w or "wi-fi is disabled" in w:
        r["wifi"] = "spento"
    else:
        r["wifi"] = "sconosciuto"
    m = re.search(r"connected to \"?([^\"\n]+)", wifi)
    if m and r["wifi"] == "acceso":
        r["wifi"] += f", collegato a {m.group(1).strip()}"
    b = bt.lower()
    if re.search(r"enabled:\s*true", b) or "state: on" in b:
        r["bluetooth"] = "acceso"
    elif re.search(r"enabled:\s*false", b) or "state: off" in b:
        r["bluetooth"] = "spento"
    else:
        r["bluetooth"] = "sconosciuto"
    n = nfc.lower()
    if "can't find service" in n or not n.strip():
        r["nfc"] = "non presente"
    elif "mstate=on" in n or "state: on" in n:
        r["nfc"] = "acceso"
    elif "mstate=off" in n or "state: off" in n:
        r["nfc"] = "spento"
    else:
        r["nfc"] = "presente"
    return r


def radio(seriale):
    wifi = android.shell("cmd wifi status", seriale)
    if "unknown" in wifi.lower() or not wifi.strip():
        wifi = android.shell("dumpsys wifi | grep -i 'wi-fi is'", seriale)
    return parse_radio(wifi, android.shell("dumpsys bluetooth_manager | head -40", seriale),
                       android.shell("dumpsys nfc | head -30", seriale))


def parse_alimentazione(testo):
    kv = android.parse_kv(testo)
    fonti = [n for k, n in (("AC powered", "caricatore"), ("USB powered", "USB"), ("Wireless powered", "wireless"),
                            ("Dock powered", "base")) if kv.get(k, "").lower() == "true"]
    stato = {"2": "in carica", "3": "in uso", "4": "non in carica", "5": "carica completa"}.get(kv.get("status", ""), "")
    corrente_max = None
    try:
        if kv.get("Max charging current"):
            corrente_max = int(kv["Max charging current"]) / 1000  # µA -> mA
    except ValueError:
        pass
    return {"fonti": fonti, "stato": stato, "corrente_max_ma": corrente_max}


def alimentazione(seriale):
    return parse_alimentazione(android.shell("dumpsys battery", seriale))


def _numero_file(seriale, *percorsi):
    for p in percorsi:
        out = android.shell(f"cat {p} 2>/dev/null", seriale).strip()
        if re.fullmatch(r"-?\d+", out):
            return int(out)
    return None


def corrente(seriale):
    """Corrente della batteria in mA (positiva = entra, negativa = esce), tensione in V."""
    c = _numero_file(seriale, "/sys/class/power_supply/battery/current_now",
                     "/sys/class/power_supply/battery/batt_current_ua_now",
                     "/sys/class/power_supply/bms/current_now")
    v = _numero_file(seriale, "/sys/class/power_supply/battery/voltage_now",
                     "/sys/class/power_supply/bms/voltage_now")
    a = alimentazione(seriale)
    ma = None
    if c is not None:
        ma = c / 1000 if abs(c) > 20000 else float(c)   # alcuni danno µA, Samsung dà mA
        in_carica = a["stato"] in ("in carica", "carica completa") or bool(a["fonti"])
        # il segno cambia da marca a marca: lo allineo allo stato
        ma = abs(ma) if in_carica else -abs(ma)
    volt = None
    if v is not None:
        volt = v / 1_000_000 if v > 100000 else v / 1000
    return {"ma": ma, "volt": volt, **a}


def giudizio_corrente(ma, fonti):
    if ma is None:
        return "Questo telefono non mostra la corrente di ricarica."
    if not fonti:
        return "Nessun caricatore collegato: il valore è il consumo del telefono."
    if ma < 100:
        return "Quasi niente entra: connettore sporco o rovinato, cavo guasto o batteria piena."
    if ma < 500:
        return "Ricarica lenta: prova un altro cavo e un caricatore più potente; se resta bassa, connettore."
    if ma < 1200:
        return "Ricarica normale."
    return "Ricarica rapida: connettore, cavo e caricatore funzionano bene."


# =========================================================================== tasti e touch in tempo reale
class Ascoltatore:
    """Legge gli eventi di tasti e touch dal telefono (getevent) mentre il test è aperto."""

    def __init__(self, seriale, su_tasto=None, su_tocco=None):
        self.seriale, self.su_tasto, self.su_tocco = seriale, su_tasto, su_tocco
        self.proc = None
        self.massimi = {}   # dispositivo -> (max_x, max_y)
        self.ultimo = {}    # dispositivo -> [x, y]

    def _leggi_massimi(self):
        out = android.shell("getevent -lp", self.seriale, timeout=20)
        disp = None
        for riga in out.splitlines():
            m = re.match(r"add device \d+: (\S+)", riga)
            if m:
                disp = m.group(1)
                continue
            m = re.search(r"ABS_MT_POSITION_([XY])\s*:.*max (\d+)", riga)
            if m and disp:
                mx = list(self.massimi.get(disp, (0, 0)))
                mx[0 if m.group(1) == "X" else 1] = int(m.group(2))
                self.massimi[disp] = tuple(mx)

    def avvia(self):
        self._leggi_massimi()
        exe = android.percorso_adb()
        self.proc = subprocess.Popen([exe, "-s", self.seriale, "shell", "getevent", "-l"], stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                                     creationflags=android.NO_WINDOW)
        threading.Thread(target=self._ciclo, daemon=True).start()

    def _ciclo(self):
        for riga in self.proc.stdout:
            self.elabora(riga)

    def elabora(self, riga):
        m = re.match(r"(\S+):\s+EV_KEY\s+(KEY_\w+)\s+(DOWN|UP)", riga)
        if m and m.group(3) == "DOWN" and self.su_tasto:
            self.su_tasto(m.group(2))
            return
        m = re.match(r"(\S+):\s+EV_ABS\s+ABS_MT_POSITION_([XY])\s+([0-9a-f]+)", riga)
        if m and self.su_tocco:
            disp = m.group(1)
            pos = self.ultimo.setdefault(disp, [None, None])
            pos[0 if m.group(2) == "X" else 1] = int(m.group(3), 16)
            mx = self.massimi.get(disp)
            if mx and all(p is not None for p in pos) and mx[0] and mx[1]:
                self.su_tocco(min(1.0, pos[0] / mx[0]), min(1.0, pos[1] / mx[1]))

    def ferma(self):
        if self.proc:
            try:
                self.proc.kill()
            except Exception:
                pass
            self.proc = None


TASTI_ATTESI = {"KEY_VOLUMEUP": "volume su", "KEY_VOLUMEDOWN": "volume giù", "KEY_POWER": "accensione"}


# =========================================================================== iPhone: ricarica
def ricarica_ios(seriale):
    from core import ios
    ld = ios._lockdown(seriale)
    b = ios._s(ld.get_value(domain="com.apple.mobile.battery")) or {}
    return {"collegato": bool(b.get("ExternalConnected")), "in_carica": bool(b.get("BatteryIsCharging")),
            "livello": b.get("BatteryCurrentCapacity")}


def corrente_ios(seriale):
    """Corrente istantanea della batteria dell'iPhone (mA, positiva = entra) dal chip della batteria."""
    from core import ios
    from pymobiledevice3.services.diagnostics import DiagnosticsService
    ld = ios._lockdown(seriale)
    servizio = DiagnosticsService(ld)
    reg = ios._s(servizio.get_battery()) if hasattr(servizio, "get_battery") else \
        ios._s(servizio.ioregistry(ioclass="IOPMPowerSource"))
    reg = reg or {}
    if isinstance(reg.get("IORegistry"), dict):
        reg = reg["IORegistry"]
    ma = reg.get("InstantAmperage", reg.get("Amperage"))
    if isinstance(ma, int) and ma > 2 ** 31:   # a volte arriva come intero senza segno
        ma -= 2 ** 64 if ma > 2 ** 63 else 2 ** 32
    volt = reg.get("Voltage")
    collegato = bool(reg.get("ExternalConnected"))
    adattatore = reg.get("AdapterDetails") or {}
    watt = adattatore.get("Watts") if isinstance(adattatore, dict) else None
    return {"ma": float(ma) if isinstance(ma, (int, float)) else None,
            "volt": volt / 1000 if isinstance(volt, (int, float)) and volt else None,
            "fonti": ["caricatore"] if collegato else [], "stato": "in carica" if reg.get("IsCharging") else "",
            "corrente_max_ma": None, "watt": watt}


def salva_dati_batteria(seriale):
    """Salva in un file i dati grezzi della batteria (per capire dove ogni modello mette corrente e capacità)."""
    comandi = ["getprop ro.product.model", "getprop ro.build.version.release", "dumpsys battery",
               "ls /sys/class/power_supply/", "ls /sys/class/power_supply/battery/",
               "for f in /sys/class/power_supply/battery/*; do echo \"$f=$(cat $f 2>&1 | head -c 120)\"; done",
               "dumpsys batteryproperties", "dumpsys android.hardware.health.IHealth/default",
               "dumpsys batterystats --checkin | grep -i -m 20 'bt,\\|cha'"]
    righe = []
    for c in comandi:
        try:
            out = android.shell(c, seriale, timeout=30)
        except Exception as exc:
            out = f"ERRORE: {exc}"
        righe.append(f"===== {c}\n{out[:20000]}")
    p = os.path.join(android.cartella_dati(), "dati_batteria.txt")
    with open(p, "w", encoding="utf-8") as f:
        f.write("\n".join(righe))
    return p
