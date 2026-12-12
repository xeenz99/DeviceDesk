"""Log dei riavvii improvvisi dell'iPhone («panic») e cosa indicano.

Quando un iPhone si riavvia da solo salva un file panic-full-….ips. Dentro c'è il motivo: spesso
un sensore che non risponde, e il sensore dice quale flat o componente controllare.
Le corrispondenze sono quelle usate di solito nei laboratori: sono un indizio forte, non una certezza,
e possono cambiare un po' da modello a modello.
"""

import datetime as dt
import json
import os
import re

# sensore mancante -> (componente probabile, spiegazione)
SENSORI = {
    "mic1": ("Flat del connettore di ricarica", "Il microfono in basso è sulla flat di ricarica (iPhone 8–11)."),
    "mic2": ("Flat accensione / volume (o flat superiore)", "Su molti modelli il secondo microfono è su quella flat."),
    "prs0": ("Flat del connettore di ricarica", "Il barometro è sulla flat di ricarica (iPhone X–14)."),
    "tg0b": ("Batteria o connettore della batteria", "Il sensore di temperatura della batteria non risponde: "
                                                      "batteria non originale, guasta o connettore rovinato."),
    "tg0v": ("Batteria o connettore della batteria", "Il sensore di temperatura della batteria non risponde."),
    "tg0f": ("Batteria o connettore della batteria", "Il sensore di temperatura della batteria non risponde."),
    "als": ("Flat dei sensori anteriori (luminosità/prossimità)", "Il sensore di luminosità non risponde."),
    "aop": ("Flat dei sensori anteriori / Face ID", "Il coprocessore dei sensori segnala un sensore mancante."),
}

# testo nel log -> (componente probabile, spiegazione); in ordine di importanza
FIRME = [
    (r"Missing sensor\(s\):\s*([^\n\\\"]+)", None, None),   # gestito a parte con SENSORI
    (r"thermalmonitord", "Sensori di temperatura / flat",
     "Il controllo della temperatura non riceve dati da un sensore: di solito una flat staccata o guasta."),
    (r"AOP PANIC|AOP_PANIC|aop:", "Flat dei sensori anteriori / Face ID",
     "Errore del coprocessore dei sensori (prossimità, luminosità, Face ID)."),
    (r"SEP Panic|SEP panic|sep:", "Secure Enclave / Face ID - Touch ID",
     "Errore del chip di sicurezza: spesso legato a Face ID / Touch ID o alla scheda logica."),
    (r"ANS2|nand|NVMe|apple-nvme|ANS ", "Memoria (NAND) / scheda logica",
     "Errore della memoria interna: guasto della scheda logica o della memoria."),
    (r"baseband|BBPanic|bbpanic|Baseband", "Modem (segnale telefonico)",
     "Errore del modem: rete, SIM o chip del modem."),
    (r"AppleBCMWLAN|wlan|WLAN", "Wi-Fi / Bluetooth", "Errore del chip Wi-Fi/Bluetooth."),
    (r"i2c\d|I2C", "Bus I2C (una flat o un componente)", "Un componente collegato al bus I2C non risponde."),
    (r"SMC PANIC|SMC panic|smc panic", "Gestione alimentazione", "Errore del controllo alimentazione: batteria, ricarica o scheda logica."),
    (r"watchdog", "Blocco del sistema (watchdog)", "Il sistema si è bloccato: può essere software o hardware."),
]


def interpreta(testo):
    """Lista di indizi: [{componente, spiegazione, riga}] dal più importante."""
    out, visti = [], set()
    m = re.search(r"Missing sensor\(s\):\s*([^\n\\\"]+)", testo, re.I)
    if m:
        for nome in re.split(r"[,\s]+", m.group(1).strip()):
            chiave = nome.strip().lower()
            if not chiave:
                continue
            comp, spieg = SENSORI.get(chiave, (f"Sensore «{nome}»", "Il sensore indicato non risponde: cerca su quale "
                                                                   "flat si trova per questo modello."))
            if comp not in visti:
                out.append({"componente": comp, "spiegazione": spieg, "riga": f"Missing sensor(s): {nome}"})
                visti.add(comp)
    for regola, comp, spieg in FIRME[1:]:
        if regola == "watchdog" and out:
            continue  # il watchdog è solo l'effetto: se c'è già una causa, non lo ripeto
        m = re.search(regola, testo)
        if m and comp not in visti:
            inizio = testo.rfind("\n", 0, m.start()) + 1
            fine = testo.find("\n", m.end())
            riga = testo[inizio:fine if fine > 0 else None].strip()[:160]
            out.append({"componente": comp, "spiegazione": spieg, "riga": riga})
            visti.add(comp)
    return out


def testo_panic(contenuto):
    """Il .ips nuovo è JSON (prima riga intestazione, poi corpo con «panicString»): ne ricavo il testo."""
    if isinstance(contenuto, bytes):
        contenuto = contenuto.decode("utf-8", "replace")
    righe = contenuto.split("\n", 1)
    if len(righe) == 2:
        try:
            corpo = json.loads(righe[1])
            if isinstance(corpo, dict) and corpo.get("panicString"):
                return str(corpo["panicString"]).replace("\\n", "\n")
        except ValueError:
            pass
    return contenuto


def data_da_nome(nome):
    m = re.search(r"(\d{4}-\d{2}-\d{2})-(\d{6})", nome)
    if not m:
        return None
    try:
        return dt.datetime.strptime(m.group(1) + m.group(2), "%Y-%m-%d%H%M%S")
    except ValueError:
        return None


def leggi_panic(seriale=None, log=print, cartella=None):
    """Scarica i panic log dall'iPhone. [{nome, data, indizi, testo, file}] dal più recente."""
    from core import ios
    try:
        from pymobiledevice3.services.crash_reports import CrashReportsManager
    except Exception as exc:
        raise ios.ErroreIOS("Componente iPhone non disponibile.") from exc
    ld = ios._lockdown(seriale)
    log("Leggo i log dell'iPhone…")
    m = CrashReportsManager(ld)
    try:
        ios._s(m.flush())   # sposta i log nuovi dove si possono leggere
    except Exception:
        pass
    try:
        voci = ios._s(m.ls("/", -1))
    except TypeError:
        voci = ios._s(m.ls("/"))
    voci = [v for v in (voci or []) if "panic" in os.path.basename(str(v)).lower()]
    afc = getattr(m, "afc", None)
    out = []
    for v in sorted(voci, reverse=True)[:30]:
        try:
            dati = ios._s(afc.get_file_contents(v))
        except Exception:
            continue
        testo = testo_panic(dati)
        nome = os.path.basename(str(v))
        voce = {"nome": nome, "data": data_da_nome(nome), "indizi": interpreta(testo), "testo": testo[:6000]}
        if cartella:
            os.makedirs(cartella, exist_ok=True)
            p = os.path.join(cartella, nome)
            with open(p, "wb") as f:
                f.write(dati if isinstance(dati, bytes) else str(dati).encode("utf-8"))
            voce["file"] = p
        out.append(voce)
    out.sort(key=lambda x: x["data"] or dt.datetime.min, reverse=True)
    log(f"Trovati {len(out)} log di riavvio.")
    return out


def riepilogo(voci):
    """Componenti più indicati, con quante volte: [(componente, volte)]."""
    conto = {}
    for v in voci:
        for i in v["indizi"][:1]:   # il primo indizio di ogni log è il più significativo
            conto[i["componente"]] = conto.get(i["componente"], 0) + 1
    return sorted(conto.items(), key=lambda x: -x[1])
