"""Controlli per l'usato e la rivendita: blocchi account, sicurezza, ricambi, cancellazione dati.

Ogni controllo restituisce (titolo, valore, esito, consiglio) come la diagnostica normale,
con esito OK / ATTENZIONE / PROBLEMA.
"""

import re

from core import android
from core.diagnosi import ATTENZIONE, OK, PROBLEMA

ACCOUNT = {"com.google": "Google", "com.osp.app.signin": "Samsung", "com.xiaomi": "Xiaomi",
           "com.huawei.hwid": "Huawei", "com.oplus.account": "OPPO / OnePlus", "com.heytap.account": "OPPO / OnePlus"}


def parse_account(testo):
    """dumpsys account -> [(tipo leggibile, nome account)] senza doppioni."""
    visti, out = set(), []
    for nome, tipo in re.findall(r"Account \{name=([^,]+), type=([^}]+)\}", testo):
        chiave = (tipo.strip(), nome.strip())
        if chiave in visti:
            continue
        visti.add(chiave)
        for pref, leggibile in ACCOUNT.items():
            if tipo.startswith(pref):
                out.append((leggibile, nome.strip()))
                break
    return out


def nascondi(email):
    """mario.rossi@gmail.com -> ma•••••••@gmail.com (per i report da mostrare)."""
    if "@" not in email:
        return email[:2] + "•••"
    nome, dom = email.split("@", 1)
    return nome[:2] + "•" * max(3, len(nome) - 2) + "@" + dom


def controlli_android(seriale):
    prop = {}
    for riga in android.shell("getprop", seriale).splitlines():
        m = re.match(r"\[(.+?)\]: \[(.*)\]", riga)
        if m:
            prop[m.group(1)] = m.group(2)
    c = []
    account = parse_account(android.shell("dumpsys account", seriale, timeout=30))
    blocchi = [a for a in account if a[0] in ("Google", "Samsung", "Xiaomi", "Huawei")]
    if blocchi:
        elenco = ", ".join(f"{t} ({nascondi(n)})" for t, n in blocchi)
        c.append(("Account collegati", elenco, PROBLEMA,
                  "Dopo il ripristino il telefono chiederà questo account (blocco FRP / Riattivazione). "
                  "Prima di venderlo o resettarlo: Impostazioni › Account › rimuovi l'account."))
    else:
        c.append(("Account collegati", "nessuno", OK, "Nessun blocco account dopo il ripristino."))

    stato_boot = prop.get("ro.boot.verifiedbootstate", "")
    if stato_boot == "green":
        c.append(("Sistema originale", "verificato", OK, "Bootloader bloccato e sistema originale."))
    elif stato_boot in ("orange", "yellow"):
        c.append(("Sistema originale", "bootloader sbloccato", ATTENZIONE,
                  "Il sistema è stato modificato (root o ROM non ufficiale): app bancarie e pagamenti possono non funzionare."))
    if prop.get("ro.boot.warranty_bit") == "1" or prop.get("ro.warranty_bit") == "1":
        c.append(("Knox (Samsung)", "compromesso", ATTENZIONE,
                  "Il telefono è stato modificato in passato: Samsung Pay e Cartella protetta non funzionano più."))
    elif prop.get("ro.boot.warranty_bit") == "0":
        c.append(("Knox (Samsung)", "integro", OK, "Mai modificato."))

    cifr = prop.get("ro.crypto.state", "")
    tipo = prop.get("ro.crypto.type", "")
    if cifr == "encrypted":
        c.append(("Crittografia dei dati", f"attiva ({'per file' if tipo == 'file' else tipo or 'sì'})", OK,
                  "Con il ripristino di fabbrica le chiavi vengono distrutte: i dati non sono più recuperabili."))
    elif cifr:
        c.append(("Crittografia dei dati", cifr, ATTENZIONE,
                  "Dati non cifrati: prima della vendita fai il ripristino e, per sicurezza, riempi e ri-azzera la memoria."))
    if prop.get("ro.oem_unlock_supported") == "1" or prop.get("sys.oem_unlock_allowed"):
        consentito = prop.get("sys.oem_unlock_allowed") == "1"
        c.append(("Sblocco OEM", "consentito" if consentito else "non consentito",
                  ATTENZIONE if consentito else OK,
                  "Lo sblocco OEM attivo indebolisce la protezione antifurto." if consentito else "Normale."))
    rete = prop.get("gsm.sim.state", "")
    if rete:
        c.append(("SIM", rete.split(",")[0].replace("_", " ").lower(), OK, "Stato della SIM letto dal telefono."))
    return c


def controlli_ios(seriale):
    from core import ios
    ld = ios._lockdown(seriale)
    v = ld.all_values
    c = []
    fmip = None
    try:
        fmip = ios._s(ld.get_value(domain="com.apple.fmip", key="IsAssociated"))
    except Exception:
        pass
    if fmip is True:
        c.append(("Trova il mio iPhone", "attivo", PROBLEMA,
                  "Blocco attivazione attivo: dopo il ripristino servirà l'ID Apple del proprietario. "
                  "Fallo disattivare: Impostazioni › [nome] › Dov'è › Trova il mio iPhone."))
    elif fmip is False:
        c.append(("Trova il mio iPhone", "disattivato", OK, "Nessun blocco attivazione."))
    else:
        c.append(("Trova il mio iPhone", "non leggibile", ATTENZIONE,
                  "Controlla a mano: Impostazioni › [nome] › Dov'è › Trova il mio iPhone deve essere disattivato."))
    stato = v.get("ActivationState", "")
    if stato:
        c.append(("Attivazione", {"Activated": "attivato", "Unactivated": "da attivare (azzerato)"}.get(stato, stato),
                  OK, "Stato di attivazione letto dall'iPhone."))
    c.append(("Crittografia dei dati", "sempre attiva", OK,
              "Su iPhone «Inizializza contenuto e impostazioni» distrugge le chiavi: i dati non sono più recuperabili."))
    c.append(("Ricambi originali", "da controllare sull'iPhone", ATTENZIONE,
              "Impostazioni › Generali › Info: in fondo «Cronologia parti e assistenza» elenca i ricambi "
              "sostituiti e quelli non originali (schermo, batteria, fotocamera). Se la voce non c'è, nessun ricambio segnalato."))
    return c


def indizi_batteria(b):
    """Segnali di batteria sostituita o non originale dai numeri (non è una certezza)."""
    note = []
    cicli, cap = b.get("cicli"), b.get("capacita_pct")
    if cicli is not None and cap is not None:
        if cicli < 30 and cap < 90:
            note.append("Pochi cicli ma capacità già bassa: possibile batteria non originale o di bassa qualità.")
        if cicli > 300 and cap >= 100:
            note.append("Molti cicli ma capacità al 100%: possibile batteria sostituita da poco o dati letti male.")
    return note


PASSI_CANCELLAZIONE = {
    "Android": [
        "Rimuovi tutti gli account (Impostazioni › Account): Google, Samsung e altri.",
        "Togli SIM e scheda di memoria.",
        "Impostazioni › Gestione generale › Ripristina › Ripristino dati di fabbrica (Samsung), "
        "oppure Impostazioni › Sistema › Opzioni di ripristino › Cancella tutti i dati.",
        "Alla riaccensione deve comparire la schermata di benvenuto, senza richiesta di account.",
    ],
    "iPhone": [
        "Disattiva Trova il mio iPhone ed esci dall'ID Apple (Impostazioni › [nome] › Esci).",
        "Togli la SIM (o elimina le eSIM se il cliente è d'accordo).",
        "Impostazioni › Generali › Trasferisci o inizializza iPhone › Inizializza contenuto e impostazioni.",
        "Alla riaccensione deve comparire «Ciao» senza richiesta di ID Apple.",
    ],
}
