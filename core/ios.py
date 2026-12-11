"""iPhone: diagnostica e importazione foto tramite pymobiledevice3.

Su Windows serve l'app "Apple Devices" (Microsoft Store) oppure iTunes: installano il
driver USB di Apple. Alla prima connessione sblocca l'iPhone e tocca "Autorizza".
"""

import asyncio
import inspect
import os


class ErroreIOS(Exception):
    pass


def _s(valore):
    """Alcune versioni della libreria sono asincrone: questa funzione rende tutto sincrono."""
    if inspect.isawaitable(valore):
        return asyncio.run(valore)
    return valore


def disponibile():
    try:
        import pymobiledevice3  # noqa: F401
        return True
    except Exception:
        return False


def _lockdown(seriale=None):
    try:
        from pymobiledevice3.lockdown import create_using_usbmux
    except Exception as exc:
        raise ErroreIOS("Componente iPhone non disponibile.") from exc
    try:
        return _s(create_using_usbmux(serial=seriale) if seriale else create_using_usbmux())
    except Exception as exc:
        testo = str(exc).lower()
        if "pair" in testo or "trust" in testo:
            raise ErroreIOS("Sblocca l'iPhone e tocca 'Autorizza' su 'Vuoi autorizzare questo computer?'.") from exc
        raise ErroreIOS("iPhone non raggiungibile. Collega il cavo, sbloccalo e controlla che "
                        "l'app 'Apple Devices' o iTunes sia installata.") from exc


def dispositivi():
    try:
        from pymobiledevice3.usbmux import list_devices
        lista = _s(list_devices())
    except Exception:
        return []
    out = []
    for dev in lista:
        seriale = getattr(dev, "serial", None) or getattr(dev, "udid", "")
        try:
            nome = _lockdown(seriale).all_values.get("DeviceName", "iPhone")
        except Exception:
            nome = "iPhone (da autorizzare)"
        out.append({"seriale": seriale, "stato": "device", "modello": nome})
    return out


# nomi commerciali dei modelli più comuni (ProductType -> nome)
MODELLI = {
    "iPhone12,1": "iPhone 11", "iPhone12,3": "iPhone 11 Pro", "iPhone12,5": "iPhone 11 Pro Max",
    "iPhone12,8": "iPhone SE (2ª gen.)", "iPhone13,1": "iPhone 12 mini", "iPhone13,2": "iPhone 12",
    "iPhone13,3": "iPhone 12 Pro", "iPhone13,4": "iPhone 12 Pro Max", "iPhone14,4": "iPhone 13 mini",
    "iPhone14,5": "iPhone 13", "iPhone14,2": "iPhone 13 Pro", "iPhone14,3": "iPhone 13 Pro Max",
    "iPhone14,6": "iPhone SE (3ª gen.)", "iPhone14,7": "iPhone 14", "iPhone14,8": "iPhone 14 Plus",
    "iPhone15,2": "iPhone 14 Pro", "iPhone15,3": "iPhone 14 Pro Max", "iPhone15,4": "iPhone 15",
    "iPhone15,5": "iPhone 15 Plus", "iPhone16,1": "iPhone 15 Pro", "iPhone16,2": "iPhone 15 Pro Max",
    "iPhone17,3": "iPhone 16", "iPhone17,4": "iPhone 16 Plus", "iPhone17,1": "iPhone 16 Pro",
    "iPhone17,2": "iPhone 16 Pro Max", "iPhone17,5": "iPhone 16e",
}


def _numero(d, *chiavi):
    for k in chiavi:
        v = d.get(k)
        if isinstance(v, (int, float)) and v > 0:
            return v
    return None


def parse_batteria(io_reg, base):
    """Calcola salute (%) e cicli dai dati del chip della batteria."""
    b = {}
    liv = base.get("BatteryCurrentCapacity")
    if liv is not None:
        b["livello"] = liv
    b["carica"] = "in carica" if base.get("BatteryIsCharging") else "in uso"
    reg = io_reg or {}
    if isinstance(reg.get("IORegistry"), dict):
        reg = reg["IORegistry"]
    cicli = _numero(reg, "CycleCount")
    if cicli:
        b["cicli"] = int(cicli)
    progetto = _numero(reg, "DesignCapacity")
    attuale = _numero(reg, "AppleRawMaxCapacity", "NominalChargeCapacity")
    if attuale is None:
        dati = reg.get("BatteryData") or {}
        attuale = _numero(dati, "MaximumCapacity", "FccComp1")
    if progetto and attuale:
        b["capacita_pct"] = max(1, min(100, round(attuale / progetto * 100)))
    temp = _numero(reg, "Temperature", "VirtualTemperature")
    if temp:
        b["temperatura"] = temp / 100
    tens = _numero(reg, "Voltage")
    if tens:
        b["tensione"] = tens / 1000
    return b


def diagnostica(seriale=None, log=print):
    log("Mi collego all'iPhone…")
    ld = _lockdown(seriale)
    v = ld.all_values
    tipo = v.get("ProductType", "")
    d = {
        "piattaforma": "iOS",
        "marca": "Apple",
        "modello": MODELLI.get(tipo, tipo or "iPhone"),
        "codice_modello": tipo,
        "sistema": f"iOS {v.get('ProductVersion', '?')}",
        "interfaccia": v.get("DeviceName", ""),
        "patch_sicurezza": "",
        "seriale": v.get("SerialNumber", ""),
    }

    log("Leggo lo spazio…")
    try:
        disco = _s(ld.get_value(domain="com.apple.disk_usage")) or {}
        totale = disco.get("TotalDiskCapacity") or disco.get("TotalDataCapacity")
        libero = disco.get("AmountDataAvailable") or disco.get("TotalDataAvailable")
        d["spazio"] = (totale, totale - libero, libero) if totale and libero is not None else None
    except Exception:
        d["spazio"] = None

    log("Leggo la batteria…")
    try:
        base = _s(ld.get_value(domain="com.apple.mobile.battery")) or {}
    except Exception:
        base = {}
    io_reg = {}
    try:
        from pymobiledevice3.services.diagnostics import DiagnosticsService
        servizio = DiagnosticsService(ld)
        io_reg = _s(servizio.get_battery()) if hasattr(servizio, "get_battery") else \
            _s(servizio.ioregistry(ioclass="IOPMPowerSource"))
    except Exception:
        pass
    d["batteria"] = parse_batteria(io_reg, base)
    d["spazio_categorie"], d["app_pesanti"] = {}, []
    d["ram"] = (None, None)
    d["acceso_da_ore"] = None
    d["temperature"] = {}
    log("Diagnostica iPhone completata.")
    return d


def importa_foto(seriale, destinazione, log=print):
    """Copia la cartella DCIM dell'iPhone (foto e video del Rullino)."""
    try:
        from pymobiledevice3.services.afc import AfcService
    except Exception as exc:
        raise ErroreIOS("Componente iPhone non disponibile.") from exc
    afc = AfcService(_lockdown(seriale))
    dest = os.path.join(destinazione, "iPhone_DCIM")
    os.makedirs(dest, exist_ok=True)
    copiate = 0
    cartelle = [c for c in _s(afc.listdir("/DCIM")) if c not in (".", "..")]
    for c in sorted(cartelle):
        nomi = [n for n in _s(afc.listdir(f"/DCIM/{c}")) if n not in (".", "..")]
        log(f"Copio /DCIM/{c} ({len(nomi)} file)…")
        os.makedirs(os.path.join(dest, c), exist_ok=True)
        for n in nomi:
            locale = os.path.join(dest, c, n)
            if os.path.exists(locale):
                continue
            try:
                dati = _s(afc.get_file_contents(f"/DCIM/{c}/{n}"))
                with open(locale, "wb") as f:
                    f.write(dati)
                copiate += 1
            except Exception as exc:
                log(f"  saltato {n}: {exc}")
            if copiate and copiate % 100 == 0:
                log(f"  {copiate} file copiati…")
    log(f"Importazione completata: {copiate} file in {dest}")
    return copiate
