"""Ottimizzazioni per il gaming: solo impostazioni ufficiali di Windows, sicure e reversibili.

Prima di ogni modifica il valore originale viene salvato in gaming_backup.json:
«Ripristina» rimette tutto com'era.
"""

import ctypes
import json
import os
import re
import subprocess

try:
    import winreg
except ImportError:  # fuori da Windows (test)
    winreg = None

from . import android  # solo per la cartella dati

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PIANO_PRESTAZIONI = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
PIANO_BILANCIATO = "381b4222-f694-41f0-9685-ff5bb260df2e"


def amministratore():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


# --------------------------------------------------------------------------- registro
def _radice(nome):
    return {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}[nome]


def leggi(radice, chiave, nome):
    try:
        with winreg.OpenKey(_radice(radice), chiave) as k:
            return winreg.QueryValueEx(k, nome)[0]
    except OSError:
        return None


def scrivi(radice, chiave, nome, valore):
    tipo = winreg.REG_SZ if isinstance(valore, str) else winreg.REG_DWORD
    with winreg.CreateKeyEx(_radice(radice), chiave, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, nome, 0, tipo, valore)


def cancella(radice, chiave, nome):
    try:
        with winreg.OpenKey(_radice(radice), chiave, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, nome)
    except OSError:
        pass


# --------------------------------------------------------------------------- impostazioni
# Ogni voce del registro: (radice, chiave, nome, valore_ottimale)
VOCI = {
    "modalita_gioco": {
        "titolo": "Modalità gioco di Windows",
        "descr": "Dà priorità al gioco e blocca aggiornamenti e notifiche mentre giochi.",
        "registro": [("HKCU", r"Software\Microsoft\GameBar", "AutoGameModeEnabled", 1)],
    },
    "registrazione_sfondo": {
        "titolo": "Disattiva la registrazione in background (Xbox Game Bar)",
        "descr": "Windows registra di continuo gli ultimi secondi di gioco: toglierla libera risorse.",
        "registro": [("HKCU", r"System\GameConfigStore", "GameDVR_Enabled", 0),
                     ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\GameDVR", "AppCaptureEnabled", 0)],
    },
    "hags": {
        "titolo": "Pianificazione GPU con accelerazione hardware",
        "descr": "Riduce la latenza su schede video moderne (RTX 20 e successive). Serve un riavvio.",
        "registro": [("HKLM", r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers", "HwSchMode", 2)],
        "admin": True, "riavvio": True,
    },
    "finestra_ottimizzata": {
        "titolo": "Ottimizzazioni per i giochi in finestra",
        "descr": "Riduce la latenza dei giochi in finestra o finestra senza bordi (Windows 11).",
        "registro": [("HKCU", r"Software\Microsoft\DirectX\UserGpuPreferences", "DirectXUserGlobalSettings",
                      "SwapEffectUpgradeEnable=1;")],
    },
    "mouse": {
        "titolo": "Disattiva l'accelerazione del mouse",
        "descr": "«Precisione puntatore avanzata» rende la mira incoerente: i giocatori la tengono spenta.",
        "registro": [("HKCU", r"Control Panel\Mouse", "MouseSpeed", "0"),
                     ("HKCU", r"Control Panel\Mouse", "MouseThreshold1", "0"),
                     ("HKCU", r"Control Panel\Mouse", "MouseThreshold2", "0")],
        "dopo": "mouse",
    },
    "piano_energetico": {
        "titolo": "Piano energetico «Prestazioni elevate»",
        "descr": "La CPU resta pronta al massimo. Nota: il PC scalda un po' di più anche a riposo "
                 "(con il Ryzen le ventole possono girare di più).",
        "piano": PIANO_PRESTAZIONI,
    },
}


def _piano_attivo():
    out = subprocess.run(["powercfg", "/getactivescheme"], capture_output=True, text=True,
                         creationflags=NO_WINDOW).stdout
    m = re.search(r"([0-9a-f]{8}-[0-9a-f-]{27})", out, re.I)
    return m.group(1).lower() if m else None


def stato(chiave):
    """True = già ottimizzato, False = no, None = non leggibile."""
    v = VOCI[chiave]
    if "piano" in v:
        try:
            return _piano_attivo() == v["piano"]
        except Exception:
            return None
    try:
        return all(str(leggi(r, k, n)) == str(val) for r, k, n, val in v["registro"])
    except Exception:
        return None


def elenco():
    admin = amministratore()
    out = []
    for chiave, v in VOCI.items():
        out.append({"chiave": chiave, "titolo": v["titolo"], "descr": v["descr"], "attiva": stato(chiave),
                    "bloccata": v.get("admin", False) and not admin, "riavvio": v.get("riavvio", False)})
    return out


# --------------------------------------------------------------------------- backup
def _file_backup():
    return os.path.join(android.cartella_dati(), "gaming_backup.json")


def _leggi_backup():
    try:
        with open(_file_backup(), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _salva_backup(b):
    with open(_file_backup(), "w", encoding="utf-8") as f:
        json.dump(b, f, indent=2, ensure_ascii=False)


def _applica_mouse():
    try:  # applica subito senza disconnettersi
        valori = (ctypes.c_int * 3)(0, 0, 0)
        ctypes.windll.user32.SystemParametersInfoW(0x0004, 0, valori, 0x01 | 0x02)
    except Exception:
        pass


def _ripristina_mouse(vecchi):
    try:
        v = [int(vecchi.get(n) or d) for n, d in (("MouseThreshold1", 6), ("MouseThreshold2", 10), ("MouseSpeed", 1))]
        valori = (ctypes.c_int * 3)(*v)
        ctypes.windll.user32.SystemParametersInfoW(0x0004, 0, valori, 0x01 | 0x02)
    except Exception:
        pass


def applica(chiave, log=print):
    v = VOCI[chiave]
    b = _leggi_backup()
    if v.get("admin") and not amministratore():
        log(f"«{v['titolo']}»: serve avviare DeviceDesk come amministratore.")
        return False
    if "piano" in v:
        attuale = _piano_attivo()
        b.setdefault(chiave, {"piano": attuale})
        r = subprocess.run(["powercfg", "/setactive", v["piano"]], capture_output=True, text=True,
                           creationflags=NO_WINDOW)
        if r.returncode != 0:
            log("Questo PC non ha il piano «Prestazioni elevate»: lasciato com'era.")
            return False
    else:
        if chiave not in b:  # salvo i valori originali solo la prima volta
            b[chiave] = {"registro": [[r, k, n, leggi(r, k, n)] for r, k, n, _ in v["registro"]]}
        for r, k, n, val in v["registro"]:
            scrivi(r, k, n, val)
        if v.get("dopo") == "mouse":
            _applica_mouse()
    _salva_backup(b)
    log(f"✓ {v['titolo']}" + (" (attiva dopo il riavvio)" if v.get("riavvio") else ""))
    return True


def ripristina(chiavi=None, log=print):
    b = _leggi_backup()
    for chiave in list(chiavi or b.keys()):
        orig = b.get(chiave)
        if not orig:
            continue
        try:
            if "piano" in orig:
                if orig["piano"]:
                    subprocess.run(["powercfg", "/setactive", orig["piano"]], creationflags=NO_WINDOW)
            else:
                for r, k, n, val in orig["registro"]:
                    if val is None:
                        cancella(r, k, n)
                    else:
                        scrivi(r, k, n, val)
                if VOCI.get(chiave, {}).get("dopo") == "mouse":
                    _ripristina_mouse({n: val for _, _, n, val in orig["registro"]})
            b.pop(chiave)
            log(f"↶ ripristinato: {VOCI.get(chiave, {}).get('titolo', chiave)}")
        except OSError as exc:
            log(f"Non riesco a ripristinare {chiave}: {exc}")
    _salva_backup(b)


# --------------------------------------------------------------------------- controlli informativi
def controlli_hardware():
    """Frequenza dei monitor e velocità della RAM (si sistemano a mano: qui solo il consiglio)."""
    out = []
    # monitor: frequenza attuale e massima
    try:
        class DEVMODE(ctypes.Structure):
            _fields_ = [("dmDeviceName", ctypes.c_wchar * 32), ("dmSpecVersion", ctypes.c_ushort),
                        ("dmDriverVersion", ctypes.c_ushort), ("dmSize", ctypes.c_ushort),
                        ("dmDriverExtra", ctypes.c_ushort), ("dmFields", ctypes.c_ulong),
                        ("dmPositionX", ctypes.c_long), ("dmPositionY", ctypes.c_long),
                        ("dmDisplayOrientation", ctypes.c_ulong), ("dmDisplayFixedOutput", ctypes.c_ulong),
                        ("dmColor", ctypes.c_short), ("dmDuplex", ctypes.c_short), ("dmYResolution", ctypes.c_short),
                        ("dmTTOption", ctypes.c_short), ("dmCollate", ctypes.c_short), ("dmFormName", ctypes.c_wchar * 32),
                        ("dmLogPixels", ctypes.c_ushort), ("dmBitsPerPel", ctypes.c_ulong), ("dmPelsWidth", ctypes.c_ulong),
                        ("dmPelsHeight", ctypes.c_ulong), ("dmDisplayFlags", ctypes.c_ulong),
                        ("dmDisplayFrequency", ctypes.c_ulong)] + [("_r%d" % i, ctypes.c_ulong) for i in range(8)]

        class DISPLAY_DEVICE(ctypes.Structure):
            _fields_ = [("cb", ctypes.c_ulong), ("DeviceName", ctypes.c_wchar * 32), ("DeviceString", ctypes.c_wchar * 128),
                        ("StateFlags", ctypes.c_ulong), ("DeviceID", ctypes.c_wchar * 128), ("DeviceKey", ctypes.c_wchar * 128)]
        u32 = ctypes.windll.user32
        i = 0
        while True:
            dd = DISPLAY_DEVICE(cb=ctypes.sizeof(DISPLAY_DEVICE))
            if not u32.EnumDisplayDevicesW(None, i, ctypes.byref(dd), 0):
                break
            i += 1
            if not dd.StateFlags & 1:  # non attivo
                continue
            mon = DISPLAY_DEVICE(cb=ctypes.sizeof(DISPLAY_DEVICE))
            u32.EnumDisplayDevicesW(dd.DeviceName, 0, ctypes.byref(mon), 0)
            cur = DEVMODE(dmSize=ctypes.sizeof(DEVMODE))
            u32.EnumDisplaySettingsW(dd.DeviceName, -1, ctypes.byref(cur))
            massima, j = cur.dmDisplayFrequency, 0
            m = DEVMODE(dmSize=ctypes.sizeof(DEVMODE))
            while u32.EnumDisplaySettingsW(dd.DeviceName, j, ctypes.byref(m)):
                if m.dmPelsWidth == cur.dmPelsWidth and m.dmPelsHeight == cur.dmPelsHeight:
                    massima = max(massima, m.dmDisplayFrequency)
                j += 1
            nome = mon.DeviceString or dd.DeviceName
            ok = cur.dmDisplayFrequency >= massima - 1
            out.append({"titolo": f"Schermo {nome}", "valore": f"{cur.dmDisplayFrequency} Hz (massimo {massima} Hz)",
                        "ok": ok, "azione": "ms-settings:display-advanced",
                        "consiglio": "Usa già la frequenza massima." if ok else
                        f"Lo schermo va a {cur.dmDisplayFrequency} Hz ma ne supporta {massima}: impostalo al massimo "
                        "in Schermo avanzato (per i film sulla TV ci pensa MPC-HC a passare a 50 Hz)."})
    except Exception:
        pass
    # RAM: velocità configurata rispetto a quella dichiarata (XMP)
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "Get-CimInstance Win32_PhysicalMemory | Select-Object Speed,ConfiguredClockSpeed | ConvertTo-Json"],
                           capture_output=True, text=True, creationflags=NO_WINDOW, timeout=30)
        mod = json.loads(r.stdout)
        mod = [mod] if isinstance(mod, dict) else mod
        dich = max(m.get("Speed") or 0 for m in mod)
        att = min(m.get("ConfiguredClockSpeed") or 0 for m in mod)
        if dich and att:
            ok = att >= dich - 50
            out.append({"titolo": "Velocità della RAM", "valore": f"{att} MT/s (dichiarata {dich})", "ok": ok,
                        "azione": None,
                        "consiglio": "La RAM va alla velocità dichiarata." if ok else
                        "La RAM va più piano del previsto: nel BIOS attiva il profilo XMP "
                        "(su MSI si chiama «A-XMP»). Con i Ryzen fa una differenza netta negli FPS."})
    except Exception:
        pass
    return out
