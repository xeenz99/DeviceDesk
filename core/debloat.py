"""Rimozione delle app preinstallate superflue (debloat) su Android, senza root.

Usa `pm uninstall -k --user 0`: l'app viene tolta solo per l'utente, il sistema resta intatto.
Si ripristina con `cmd package install-existing` (o con un ripristino di fabbrica).
Ogni rimozione viene registrata, così il pulsante "Ripristina" sa cosa rimettere.
"""

import datetime as dt
import json
import os

from . import android

CONSIGLIATA, FACOLTATIVA = "consigliata", "facoltativa"

# pacchetto: (nome leggibile, livello, descrizione)
ELENCO = {
    # --- Meta / Microsoft preinstallati
    "com.facebook.appmanager": ("Facebook App Manager", CONSIGLIATA, "Servizio Meta preinstallato, non serve a Facebook"),
    "com.facebook.services": ("Facebook Services", CONSIGLIATA, "Servizio Meta in background"),
    "com.facebook.system": ("Facebook App Installer", CONSIGLIATA, "Installer Meta preinstallato"),
    "com.facebook.katana": ("Facebook", FACOLTATIVA, "L'app Facebook preinstallata"),
    "com.microsoft.skydrive": ("OneDrive", FACOLTATIVA, "Cloud Microsoft"),
    "com.microsoft.office.officehubrow": ("Microsoft 365 (Office)", FACOLTATIVA, "Suite Office"),
    "com.linkedin.android": ("LinkedIn", CONSIGLIATA, "Preinstallata da Samsung"),
    "com.netflix.partner.activation": ("Netflix (attivazione)", CONSIGLIATA, "Servizio partner, non è l'app Netflix"),
    # --- Samsung
    "com.samsung.android.app.tips": ("Suggerimenti Samsung", CONSIGLIATA, "Notifiche con consigli d'uso"),
    "com.samsung.android.arzone": ("AR Zone", CONSIGLIATA, "Effetti di realtà aumentata"),
    "com.samsung.android.aremoji": ("AR Emoji", CONSIGLIATA, "Emoji animate con la fotocamera"),
    "com.samsung.android.aremojieditor": ("Editor AR Emoji", CONSIGLIATA, "Editor delle AR Emoji"),
    "com.samsung.android.ardrawing": ("AR Doodle", CONSIGLIATA, "Disegni in realtà aumentata"),
    "com.samsung.android.app.spage": ("Samsung Free / Daily", CONSIGLIATA, "Pannello notizie a sinistra della home"),
    "com.samsung.android.tvplus": ("Samsung TV Plus", CONSIGLIATA, "Canali TV in streaming"),
    "com.samsung.sree": ("Samsung Global Goals", CONSIGLIATA, "App di beneficenza con pubblicità"),
    "com.samsung.android.kidsinstaller": ("Samsung Kids", FACOLTATIVA, "Modalità bambini"),
    "com.samsung.android.voc": ("Samsung Members", FACOLTATIVA, "Community e diagnostica Samsung"),
    "com.samsung.android.bixby.agent": ("Bixby (assistente vocale)", FACOLTATIVA, "Se usi Google Assistant/Gemini"),
    "com.samsung.android.bixby.wakeup": ("Bixby attivazione vocale", FACOLTATIVA, "'Hi Bixby'"),
    "com.samsung.android.visionintelligence": ("Bixby Vision", FACOLTATIVA, "Riconoscimento oggetti in fotocamera"),
    "com.samsung.android.oneconnect": ("SmartThings", FACOLTATIVA, "Domotica Samsung: tienila se hai TV o elettrodomestici Samsung"),
    "com.samsung.android.app.watchmanagerstub": ("Galaxy Wearable (stub)", FACOLTATIVA, "Tienila se hai Galaxy Watch o Buds"),
    "com.samsung.android.service.peoplestripe": ("Pannello Edge Persone", FACOLTATIVA, "Contatti nel pannello laterale"),
    "com.samsung.android.game.gamehome": ("Game Launcher", FACOLTATIVA, "Raccoglitore giochi (Game Booster resta)"),
    "com.samsung.android.spayfw": ("Samsung Wallet", FACOLTATIVA, "Tienila se paghi con Samsung Pay"),
    # --- Google
    "com.google.android.apps.tachyon": ("Google Meet", FACOLTATIVA, "Videochiamate Google"),
    "com.google.android.videos": ("Google TV", CONSIGLIATA, "Noleggio film Google"),
    "com.google.android.apps.youtube.music": ("YouTube Music", FACOLTATIVA, "Musica Google"),
}

# app da non togliere mai, anche se qualcuno le suggerisce online
PROTETTE = {
    "com.samsung.android.app.galaxyfinder", "com.samsung.android.dialer", "com.samsung.android.messaging",
    "com.sec.android.app.camera", "com.samsung.android.lool", "com.samsung.knox.securefolder",
    "com.google.android.gms", "com.android.vending", "com.google.android.apps.photos",
    "com.samsung.android.app.sharelive", "com.samsung.android.bixby.service",
}


def _registro(seriale):
    return os.path.join(android.cartella_dati(), f"debloat_{seriale}.json")


def _leggi_registro(seriale):
    try:
        with open(_registro(seriale), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _scrivi_registro(seriale, dati):
    with open(_registro(seriale), "w", encoding="utf-8") as f:
        json.dump(dati, f, indent=2, ensure_ascii=False)


def pacchetti_installati(seriale):
    out = android.shell("pm list packages", seriale)
    return {r.split(":", 1)[1].strip() for r in out.splitlines() if r.startswith("package:")}


def candidati(seriale):
    """App dell'elenco presenti sul telefono, più quelle già rimosse (per il ripristino)."""
    presenti = pacchetti_installati(seriale)
    rimosse = _leggi_registro(seriale)
    lista = []
    for pkg, (nome, livello, desc) in ELENCO.items():
        if pkg in PROTETTE:
            continue
        if pkg in presenti:
            lista.append({"pkg": pkg, "nome": nome, "livello": livello, "desc": desc, "rimossa": False})
        elif pkg in rimosse:
            lista.append({"pkg": pkg, "nome": nome, "livello": livello, "desc": desc, "rimossa": True})
    lista.sort(key=lambda x: (x["rimossa"], x["livello"] != CONSIGLIATA, x["nome"]))
    return lista


def rimuovi(seriale, pacchetti, log=print):
    reg = _leggi_registro(seriale)
    ok = 0
    for pkg in pacchetti:
        if pkg in PROTETTE:
            log(f"  saltata {pkg}: app di sistema importante")
            continue
        out = android.shell(f"pm uninstall -k --user 0 {pkg}", seriale).strip()
        if "Success" in out:
            reg[pkg] = dt.datetime.now().isoformat(timespec="seconds")
            ok += 1
            log(f"  tolta {ELENCO.get(pkg, (pkg,))[0]}")
        else:
            log(f"  non tolta {pkg}: {out or 'nessuna risposta'}")
    _scrivi_registro(seriale, reg)
    log(f"Ottimizzazione completata: {ok} app tolte.")
    return ok


def ripristina(seriale, pacchetti=None, log=print):
    reg = _leggi_registro(seriale)
    pacchetti = list(pacchetti or reg.keys())
    ok = 0
    for pkg in pacchetti:
        out = android.shell(f"cmd package install-existing {pkg}", seriale).strip()
        if "installed" in out.lower() or "success" in out.lower():
            reg.pop(pkg, None)
            ok += 1
            log(f"  ripristinata {ELENCO.get(pkg, (pkg,))[0]}")
        else:
            log(f"  non ripristinata {pkg}: {out or 'nessuna risposta'}")
    _scrivi_registro(seriale, reg)
    log(f"Ripristino completato: {ok} app rimesse.")
    return ok
