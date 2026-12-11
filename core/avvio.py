"""Programmi che partono con Windows: elenco e interruttore attiva/disattiva.

Usa lo stesso meccanismo di Gestione attività (chiavi «StartupApproved»): disattivare un programma
non lo cancella e non tocca la sua voce di avvio, quindi si può riattivare in ogni momento, anche
da Gestione attività.
"""

import os
import re
import struct
import time

RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN32 = r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run"
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"


def _fonti():
    import winreg
    appdata = os.environ.get("APPDATA", "")
    programdata = os.environ.get("ProgramData", r"C:\ProgramData")
    return [
        ("utente", winreg.HKEY_CURRENT_USER, RUN, "Run", None),
        ("tutti", winreg.HKEY_LOCAL_MACHINE, RUN, "Run", None),
        ("tutti", winreg.HKEY_LOCAL_MACHINE, RUN32, "Run32", None),
        ("utente", winreg.HKEY_CURRENT_USER, None, "StartupFolder",
         os.path.join(appdata, r"Microsoft\Windows\Start Menu\Programs\Startup")),
        ("tutti", winreg.HKEY_LOCAL_MACHINE, None, "StartupFolder",
         os.path.join(programdata, r"Microsoft\Windows\Start Menu\Programs\StartUp")),
    ]


def stato_approvato(dati):
    """True = attivo. Primo byte pari (02, 06) = attivo, dispari (03, 07) = disattivato."""
    if not dati:
        return True
    return dati[0] % 2 == 0


def valore_approvato(attivo):
    if attivo:
        return bytes([2, 0, 0, 0]) + bytes(8)
    # FILETIME: centinaia di nanosecondi dal 1601 (Gestione attività lo usa come «disattivato il»)
    ft = int((time.time() + 11644473600) * 10_000_000)
    return bytes([3, 0, 0, 0]) + struct.pack("<Q", ft)


def eseguibile(comando):
    comando = os.path.expandvars(comando or "").strip()
    m = re.match(r'^"([^"]+)"', comando)
    if m:
        return m.group(1)
    m = re.match(r"^(.+?\.(exe|bat|cmd|com|lnk))\b", comando, re.I)
    return m.group(1) if m else comando.split(" ")[0]


def elenco():
    """[{nome, comando, eseguibile, attivo, per, radice, gruppo, cartella}]"""
    if os.name != "nt":
        return []
    import winreg
    voci = []
    for per, radice, chiave, gruppo, cartella in _fonti():
        try:
            with winreg.OpenKey(radice, APPROVED + "\\" + gruppo) as k:
                approvati = {}
                i = 0
                while True:
                    try:
                        n, v, _ = winreg.EnumValue(k, i)
                        approvati[n.lower()] = v
                        i += 1
                    except OSError:
                        break
        except OSError:
            approvati = {}
        if chiave:
            try:
                with winreg.OpenKey(radice, chiave) as k:
                    i = 0
                    while True:
                        try:
                            n, v, _ = winreg.EnumValue(k, i)
                            i += 1
                        except OSError:
                            break
                        if not n:
                            continue
                        voci.append({"nome": n, "comando": str(v), "eseguibile": eseguibile(str(v)),
                                     "attivo": stato_approvato(approvati.get(n.lower())), "per": per,
                                     "radice": radice, "gruppo": gruppo, "cartella": None})
            except OSError:
                pass
        elif cartella and os.path.isdir(cartella):
            for f in sorted(os.listdir(cartella)):
                if f.lower() == "desktop.ini":
                    continue
                voci.append({"nome": os.path.splitext(f)[0], "comando": os.path.join(cartella, f),
                             "eseguibile": os.path.join(cartella, f), "file": f,
                             "attivo": stato_approvato(approvati.get(f.lower())), "per": per,
                             "radice": radice, "gruppo": gruppo, "cartella": cartella})
    return voci


def imposta(voce, attivo):
    """Attiva o disattiva una voce. Le voci «per tutti gli utenti» richiedono l'amministratore."""
    import winreg
    nome = voce.get("file") or voce["nome"]
    with winreg.CreateKeyEx(voce["radice"], APPROVED + "\\" + voce["gruppo"], 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, nome, 0, winreg.REG_BINARY, valore_approvato(attivo))
    voce["attivo"] = attivo
