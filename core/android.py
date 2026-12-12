"""Telefoni Android: diagnostica e importazione foto tramite ADB (strumento ufficiale di Google).

Sul telefono serve il "Debug USB":
  Impostazioni > Info sul telefono > Informazioni software > tocca 7 volte "Numero build"
  poi Impostazioni > Opzioni sviluppatore > attiva "Debug USB"
  e alla prima connessione accetta "Consentire debug USB?" sul telefono.
"""

import io
import json
import os
import re
import shutil
import subprocess
import urllib.request
import zipfile

URL_PLATFORM_TOOLS = "https://dl.google.com/android/repository/platform-tools-latest-windows.zip"
CARTELLE_FOTO = ["/sdcard/DCIM", "/sdcard/Pictures", "/sdcard/Movies",
                 "/sdcard/Android/media/com.whatsapp/WhatsApp/Media/WhatsApp Images",
                 "/sdcard/Android/media/com.whatsapp/WhatsApp/Media/WhatsApp Video"]
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class ErroreAndroid(Exception):
    pass


# =========================================================================== adb
def cartella_dati():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    p = os.path.join(base, "DeviceDesk")
    os.makedirs(p, exist_ok=True)
    return p


def percorso_adb():
    trovato = shutil.which("adb")
    if trovato:
        return trovato
    p = os.path.join(cartella_dati(), "platform-tools", "adb.exe" if os.name == "nt" else "adb")
    return p if os.path.exists(p) else None


def scarica_adb(log=print):
    """Scarica gli strumenti ufficiali Google (circa 7 MB) la prima volta."""
    log("Scarico gli strumenti Android di Google (solo la prima volta)…")
    with urllib.request.urlopen(URL_PLATFORM_TOOLS, timeout=60) as r:
        dati = r.read()
    with zipfile.ZipFile(io.BytesIO(dati)) as z:
        z.extractall(cartella_dati())
    p = percorso_adb()
    if not p:
        raise ErroreAndroid("Download degli strumenti Android non riuscito.")
    log("Strumenti Android pronti.")
    return p


def adb(*args, seriale=None, timeout=30):
    exe = percorso_adb()
    if not exe:
        raise ErroreAndroid("ADB non presente.")
    cmd = [exe] + (["-s", seriale] if seriale else []) + list(args)
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout, creationflags=NO_WINDOW)
    return r.stdout


def shell(cmd, seriale=None, timeout=30):
    return adb("shell", cmd, seriale=seriale, timeout=timeout)


def dispositivi(unici=False):
    """Elenco dei telefoni collegati: [{seriale, stato, modello}].

    unici=True: lo stesso telefono collegato sia via cavo sia via Wi-Fi compare una volta sola (via cavo)."""
    lista = _dispositivi()
    if not unici:
        return lista
    cavo = [d for d in lista if d["stato"] == "device" and not e_wifi(d["seriale"])]
    wifi = [d for d in lista if e_wifi(d["seriale"])]
    if not cavo or not wifi:
        return lista
    id_cavo = {id_stabile(d["seriale"]) for d in cavo}
    doppi = {d["seriale"] for d in wifi if d["stato"] == "device" and id_stabile(d["seriale"]) in id_cavo}
    return [d for d in lista if d["seriale"] not in doppi]


def _dispositivi():
    out = adb("devices", "-l")
    lista = []
    for riga in out.splitlines()[1:]:
        parti = riga.split()
        if len(parti) < 2:
            continue
        modello = next((p.split(":", 1)[1] for p in parti if p.startswith("model:")), "")
        lista.append({"seriale": parti[0], "stato": parti[1], "modello": modello.replace("_", " ")})
    return lista


# =========================================================================== lettura dati
def parse_kv(testo, sep=":"):
    d = {}
    for riga in testo.splitlines():
        if sep in riga:
            k, v = riga.split(sep, 1)
            d[k.strip()] = v.strip()
    return d


def parse_meminfo(testo):
    d = {}
    for riga in testo.splitlines():
        m = re.match(r"(\w+):\s+(\d+)\s*kB", riga)
        if m:
            d[m.group(1)] = int(m.group(2)) * 1024
    return d


def parse_df(testo):
    """df -k /data -> (totale, usato, libero) in byte."""
    for riga in testo.splitlines()[1:]:
        p = riga.split()
        if len(p) >= 4 and p[1].isdigit():
            return int(p[1]) * 1024, int(p[2]) * 1024, int(p[3]) * 1024
    return None


def parse_diskstats(testo):
    """dumpsys diskstats: spazio per categoria e app più pesanti."""
    cat = {}
    for chiave, nome in (("Photos Size", "Foto"), ("Videos Size", "Video"), ("Audio Size", "Audio"),
                         ("Downloads Size", "Download"), ("App Size", "App"), ("App Data Size", "Dati app"),
                         ("App Cache Size", "Cache app"), ("Other Size", "Altro"), ("System Size", "Sistema")):
        m = re.search(rf"^{chiave}:\s*(\d+)", testo, re.M)
        if m:
            cat[nome] = int(m.group(1))
    app = []
    try:
        nomi = json.loads(re.search(r"^Package Names:\s*(\[.*\])", testo, re.M).group(1))
        dim = json.loads(re.search(r"^App Sizes:\s*(\[.*\])", testo, re.M).group(1))
        dati = json.loads(re.search(r"^App Data Sizes:\s*(\[.*\])", testo, re.M).group(1))
        cache_m = re.search(r"^Cache Sizes:\s*(\[.*\])", testo, re.M)
        cache = json.loads(cache_m.group(1)) if cache_m else [0] * len(nomi)
        for n, a, b, c in zip(nomi, dim, dati, cache):
            app.append({"nome": n, "totale": a + b + c, "cache": c})
        app.sort(key=lambda x: x["totale"], reverse=True)
    except Exception:
        pass
    return cat, app[:10]


def parse_batteria(testo):
    """dumpsys battery. Su Samsung ci sono anche capacità residua (ASOC) e cicli."""
    kv = parse_kv(testo)
    b = {}
    try:
        b["livello"] = int(kv.get("level", 0))
        b["temperatura"] = int(kv.get("temperature", 0)) / 10
        b["tensione"] = int(kv.get("voltage", 0)) / 1000
    except ValueError:
        pass
    salute = {"1": "sconosciuta", "2": "buona", "3": "surriscaldata", "4": "esaurita",
              "5": "sovratensione", "6": "guasto", "7": "fredda"}
    b["stato_salute"] = salute.get(kv.get("health", ""), "sconosciuta")
    stato = {"1": "sconosciuto", "2": "in carica", "3": "in uso", "4": "non in carica", "5": "carica"}
    b["carica"] = stato.get(kv.get("status", ""), "")
    # chiavi che compaiono solo su alcuni modelli (Samsung, Android 14+)
    for k, v in kv.items():
        kl = k.lower()
        num = re.match(r"-?\d+", v)
        if not num:
            continue
        n = int(num.group(0))
        if ("asoc" in kl or "state of health" in kl or kl == "battery health") and 0 < n <= 100:
            b["capacita_pct"] = n
        elif "batteryusage" in kl and n >= 0:
            b["cicli"] = n // 100  # Samsung "mSavedBatteryUsage": centesimi di ciclo
        elif "cycle" in kl and n >= 0:
            b["cicli"] = n
    return b


def parse_temperature(testo):
    temps = {}
    for m in re.finditer(r"Temperature\{mValue=([\d.]+), mType=(\d+), mName=([^,]+),", testo):
        valore, tipo, nome = float(m.group(1)), m.group(2), m.group(3)
        if tipo in ("0", "1", "2", "3") and 0 < valore < 120:  # CPU, GPU, batteria, pelle
            temps[nome] = valore
    return temps


# nomi commerciali dei Samsung più comuni (il telefono dice solo il codice, es. SM-S928B)
SAMSUNG = {
    "SM-S928": "Galaxy S24 Ultra", "SM-S926": "Galaxy S24+", "SM-S921": "Galaxy S24", "SM-S721": "Galaxy S24 FE",
    "SM-S938": "Galaxy S25 Ultra", "SM-S936": "Galaxy S25+", "SM-S931": "Galaxy S25", "SM-S937": "Galaxy S25 Edge",
    "SM-S918": "Galaxy S23 Ultra", "SM-S916": "Galaxy S23+", "SM-S911": "Galaxy S23", "SM-S711": "Galaxy S23 FE",
    "SM-S908": "Galaxy S22 Ultra", "SM-S906": "Galaxy S22+", "SM-S901": "Galaxy S22", "SM-G998": "Galaxy S21 Ultra",
    "SM-G996": "Galaxy S21+", "SM-G991": "Galaxy S21", "SM-G990": "Galaxy S21 FE", "SM-G988": "Galaxy S20 Ultra",
    "SM-G986": "Galaxy S20+", "SM-G981": "Galaxy S20", "SM-G780": "Galaxy S20 FE", "SM-G781": "Galaxy S20 FE",
    "SM-F946": "Galaxy Z Fold5", "SM-F956": "Galaxy Z Fold6", "SM-F966": "Galaxy Z Fold7", "SM-F731": "Galaxy Z Flip5",
    "SM-F741": "Galaxy Z Flip6", "SM-F766": "Galaxy Z Flip7", "SM-F936": "Galaxy Z Fold4", "SM-F721": "Galaxy Z Flip4",
    "SM-A566": "Galaxy A56", "SM-A556": "Galaxy A55", "SM-A546": "Galaxy A54", "SM-A536": "Galaxy A53",
    "SM-A356": "Galaxy A35", "SM-A366": "Galaxy A36", "SM-A346": "Galaxy A34", "SM-A256": "Galaxy A25",
    "SM-A266": "Galaxy A26", "SM-A156": "Galaxy A15 5G", "SM-A155": "Galaxy A15", "SM-A166": "Galaxy A16 5G",
    "SM-A165": "Galaxy A16", "SM-A145": "Galaxy A14", "SM-A146": "Galaxy A14 5G", "SM-A057": "Galaxy A05s",
    "SM-A525": "Galaxy A52", "SM-A526": "Galaxy A52 5G", "SM-A528": "Galaxy A52s", "SM-A515": "Galaxy A51",
    "SM-N986": "Galaxy Note20 Ultra", "SM-N981": "Galaxy Note20", "SM-N975": "Galaxy Note10+", "SM-N970": "Galaxy Note10",
}


def nome_samsung(codice):
    c = codice.upper()
    return SAMSUNG.get(c[:7], "")


# =========================================================================== diagnostica completa
def diagnostica(seriale, log=print):
    log("Leggo le informazioni del telefono…")
    prop = {}
    for riga in shell("getprop", seriale).splitlines():
        m = re.match(r"\[(.+?)\]: \[(.*)\]", riga)
        if m:
            prop[m.group(1)] = m.group(2)
    if not prop.get("ro.product.marketname") and prop.get("ro.product.model", "").upper().startswith("SM-"):
        prop["ro.product.marketname"] = nome_samsung(prop["ro.product.model"])
    d = {
        "piattaforma": "Android",
        "marca": prop.get("ro.product.manufacturer", "").capitalize(),
        "modello": prop.get("ro.product.marketname") or prop.get("ro.product.model", ""),
        "codice_modello": prop.get("ro.product.model", ""),
        "sistema": f"Android {prop.get('ro.build.version.release', '?')}",
        "interfaccia": f"One UI {prop['ro.build.version.oneui']}" if prop.get("ro.build.version.oneui") else "",
        "patch_sicurezza": prop.get("ro.build.version.security_patch", ""),
        "seriale": seriale,
    }
    if d["interfaccia"]:
        oneui = prop["ro.build.version.oneui"]  # es. 60100 -> 6.1
        try:
            d["interfaccia"] = f"One UI {int(oneui) // 10000}.{(int(oneui) // 100) % 100}"
        except ValueError:
            pass

    log("Leggo la batteria…")
    d["batteria"] = parse_batteria(shell("dumpsys battery", seriale))

    log("Leggo memoria e spazio…")
    d["spazio"] = parse_df(shell("df -k /data", seriale))
    cat, app = parse_diskstats(shell("dumpsys diskstats", seriale, timeout=60))
    d["spazio_categorie"], d["app_pesanti"] = cat, app
    mem = parse_meminfo(shell("cat /proc/meminfo", seriale))
    d["ram"] = (mem.get("MemTotal"), mem.get("MemAvailable"))
    try:
        d["acceso_da_ore"] = float(shell("cat /proc/uptime", seriale).split()[0]) / 3600
    except (ValueError, IndexError):
        d["acceso_da_ore"] = None
    d["temperature"] = parse_temperature(shell("dumpsys thermalservice", seriale))
    log("Diagnostica Android completata.")
    return d


# =========================================================================== importazione foto
def importa_foto(seriale, destinazione, log=print):
    """Copia DCIM, Pictures, Movies e i media di WhatsApp nella cartella scelta."""
    os.makedirs(destinazione, exist_ok=True)
    copiate = 0
    for cartella in CARTELLE_FOTO:
        esiste = shell(f'[ -d "{cartella}" ] && echo si', seriale).strip() == "si"
        if not esiste:
            continue
        log(f"Copio {cartella} … (può richiedere parecchi minuti)")
        out = adb("pull", "-a", cartella, destinazione, seriale=seriale, timeout=6 * 3600)
        m = re.search(r"(\d+) files? pulled", out)
        n = int(m.group(1)) if m else 0
        copiate += n
        log(f"  {n} file copiati")
    log(f"Importazione completata: {copiate} file in {destinazione}")
    return copiate


# =========================================================================== collegamento Wi-Fi (debug wireless)
def id_stabile(seriale):
    """Lo stesso telefono ha un seriale diverso via cavo e via Wi-Fi: questo invece non cambia."""
    try:
        s = shell("getprop ro.serialno", seriale).strip()
        return s or seriale
    except Exception:
        return seriale


def e_wifi(seriale):
    return ":" in seriale or seriale.startswith("adb-")


def ip_telefono(seriale):
    out = shell("ip -f inet addr show wlan0", seriale)
    m = re.search(r"inet (\d+\.\d+\.\d+\.\d+)", out)
    return m.group(1) if m else None


def attiva_wifi_da_cavo(seriale, log=print):
    """Con il telefono collegato via cavo: apre il collegamento Wi-Fi sulla porta 5555 (valido fino al riavvio)."""
    ip = ip_telefono(seriale)
    if not ip:
        raise ErroreAndroid("Il telefono non risulta collegato a una rete Wi-Fi.")
    adb("tcpip", "5555", seriale=seriale)
    import time
    time.sleep(2)
    indirizzo = f"{ip}:5555"
    out = adb("connect", indirizzo, timeout=15)
    if "connected" not in out:
        raise ErroreAndroid(f"Connessione Wi-Fi non riuscita: {out.strip()}")
    log(f"Collegamento Wi-Fi attivo: {indirizzo}. Ora puoi staccare il cavo.")
    return indirizzo


def associa(indirizzo_associazione, codice, log=print):
    """Android 11+: Debug wireless › «Associa dispositivo con codice di accoppiamento»."""
    out = adb("pair", indirizzo_associazione.strip(), codice.strip(), timeout=30)
    if "Successfully paired" not in out:
        raise ErroreAndroid(f"Associazione non riuscita: {out.strip() or 'nessuna risposta'}")
    log("Telefono associato.")
    return True


def connetti(indirizzo):
    out = adb("connect", indirizzo.strip(), timeout=15)
    return "connected" in out and "cannot" not in out and "failed" not in out


def servizi_wifi():
    """Telefoni con debug wireless attivo trovati sulla rete (mDNS): ['192.168.1.23:37123', ...]."""
    out = adb("mdns", "services", timeout=10)
    return re.findall(r"_adb-tls-connect\._tcp\.?\s+(\d+\.\d+\.\d+\.\d+:\d+)", out)


def riconnetti(indirizzi_salvati=(), log=None):
    """Prova a ricollegare via Wi-Fi: prima gli indirizzi salvati, poi quelli trovati in rete."""
    for ind in list(indirizzi_salvati) + servizi_wifi():
        try:
            if connetti(ind):
                if log:
                    log(f"Ricollegato via Wi-Fi: {ind}")
                return ind
        except Exception:
            pass
    return None


# --------------------------------------------------------------------------- file sul telefono
def q(percorso):
    """Mette un percorso tra apici per la shell del telefono (anche con spazi e apostrofi)."""
    return "'" + percorso.replace("'", "'\\''") + "'"


def elenco_remoto(seriale, cartella):
    """{percorso_relativo: dimensione} dei file nella cartella del telefono."""
    shell(f"mkdir -p {q(cartella)}", seriale)
    out = shell(f"find {q(cartella)} -type f -exec stat -c '%s %n' {{}} +", seriale, timeout=120)
    remoti = {}
    prefisso = cartella.rstrip("/") + "/"
    for riga in out.splitlines():
        dim, _, percorso = riga.strip().partition(" ")
        if not dim.isdigit() or not percorso.startswith(prefisso):
            continue
        remoti[percorso[len(prefisso):]] = int(dim)
    return remoti
