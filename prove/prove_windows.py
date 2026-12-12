"""Prove automatiche su Windows (eseguite da GitHub Actions su un PC Windows vero).

Controllano le parti che dipendono da Windows: sensori, dischi, driver, avvio, volti, FFmpeg, scrcpy.
Uso: python prove/prove_windows.py cartella_risultati
"""

import json
import os
import sys
import tempfile
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
USCITA = sys.argv[1] if len(sys.argv) > 1 else "risultati"
os.makedirs(USCITA, exist_ok=True)
esiti = []


def _server_esterno_giu(exc):
    """Errori dovuti a un sito esterno momentaneamente giù (es. 503), non al programma."""
    import socket
    import urllib.error
    while exc is not None:
        if isinstance(exc, urllib.error.HTTPError) and exc.code >= 500:
            return True
        if isinstance(exc, (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError)) and \
                not isinstance(exc, urllib.error.HTTPError):
            return True
        exc = exc.__cause__ or exc.__context__
    return False


def prova(nome):
    def deco(fn):
        inizio = time.time()
        try:
            dettaglio = fn()
            esiti.append({"prova": nome, "esito": "OK", "dettaglio": dettaglio, "secondi": round(time.time() - inizio, 1)})
            print(f"OK      {nome}: {dettaglio}")
        except Exception as exc:
            if _server_esterno_giu(exc):   # non è colpa del programma: la prova si salta, non fallisce
                esiti.append({"prova": nome, "esito": "SALTATA", "dettaglio": f"server esterno non raggiungibile: {exc}"})
                print(f"SALTATA {nome}: server esterno non raggiungibile ({exc})")
                return fn
            esiti.append({"prova": nome, "esito": "ERRORE", "dettaglio": f"{type(exc).__name__}: {exc}",
                          "traccia": traceback.format_exc()})
            print(f"ERRORE  {nome}: {exc}\n{traceback.format_exc()}")
        return fn
    return deco


@prova("monitor: CPU, RAM, zone termiche")
def _():
    from core import monitor
    zone = monitor.ZoneTermiche()
    monitor.MONITOR.accendi()
    time.sleep(6)
    u = dict(monitor.MONITOR.ultimo)
    monitor.MONITOR.spegni()
    assert u.get("cpu") is not None and u.get("ram"), u
    return {"cpu": u.get("cpu"), "ram": u.get("ram"), "pdh_ok": zone.ok, "zone": zone.leggi(), "nvidia": monitor.leggi_nvidia()}


@prova("dischi: salute SMART")
def _():
    from core import dischi
    d = dischi.leggi_dischi()
    assert d and d[0].get("nome"), d
    return [dict(x, valutazione=dischi.valuta_disco(x)) for x in d]


@prova("dischi: mappa spazio")
def _():
    from core import dischi
    r = dischi.mappa_spazio(os.path.dirname(os.path.abspath(__file__)) + "\\..")
    assert r["file"] > 10 and r["voci"], r
    return {"totale": r["totale"], "file": r["file"], "prima": r["voci"][0][0]}


@prova("driver: video, problemi, vecchi")
def _():
    from core import driver
    d = driver.leggi()
    assert set(d) >= {"video", "driver", "problemi"}
    return {"video": [(v["nome"], v.get("versione"), v.get("mesi")) for v in d["video"]],
            "driver": len(d["driver"]), "problemi": [(p["nome"], p["codice"]) for p in d["problemi"]][:5]}


@prova("avvio: elenco e interruttore")
def _():
    import winreg
    from core import avvio
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, avvio.RUN) as k:
        winreg.SetValueEx(k, "DeviceDeskProva", 0, winreg.REG_SZ, r'"C:\Windows\notepad.exe" /prova')
    try:
        voce = next(v for v in avvio.elenco() if v["nome"] == "DeviceDeskProva")
        assert voce["attivo"] and voce["eseguibile"].lower().endswith("notepad.exe")
        avvio.imposta(voce, False)
        assert not next(v for v in avvio.elenco() if v["nome"] == "DeviceDeskProva")["attivo"]
        avvio.imposta(voce, True)
        assert next(v for v in avvio.elenco() if v["nome"] == "DeviceDeskProva")["attivo"]
        return {"voci": len(avvio.elenco())}
    finally:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, avvio.RUN, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, "DeviceDeskProva")
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, avvio.APPROVED + "\\Run", 0, winreg.KEY_SET_VALUE) as k:
                winreg.DeleteValue(k, "DeviceDeskProva")
        except OSError:
            pass


@prova("sottofondo: avvio con Windows")
def _():
    from core import sfondo
    sfondo.imposta_avvio(True)
    assert sfondo.avvio_attivo()
    sfondo.imposta_avvio(False)
    assert not sfondo.avvio_attivo()
    return sfondo.comando_avvio()


@prova("sottofondo: icona vicino all'orologio")
def _():
    from core import sfondo
    ic = sfondo.Icona(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "devicedesk.ico"),
                      lambda f: None, None, None, None)
    attiva = ic.attiva
    time.sleep(1)
    notificata = ic.notifica("Prova", "Notifica di prova")
    ic.chiudi()
    assert attiva
    return {"icona": attiva, "notifica": notificata}


@prova("volti: modelli, rilevamento e raggruppamento")
def _():
    import numpy as np
    from PIL import Image
    from skimage import data
    from core import volti
    cartella = tempfile.mkdtemp()
    a = os.path.join(cartella, "astronauta.jpg")
    Image.fromarray(data.astronaut()).save(a)
    b = os.path.join(cartella, "astronauta_specchio.jpg")
    Image.fromarray(np.ascontiguousarray(data.astronaut()[:, ::-1])).save(b)
    c = os.path.join(cartella, "caffe.jpg")
    Image.fromarray(data.coffee()).save(c)
    cache = volti.analizza([a, b, c], print)
    n = {os.path.basename(p): len(cache[p]["volti"]) for p in (a, b, c)}
    assert n["astronauta.jpg"] >= 1 and n["caffe.jpg"] == 0, n
    gruppi = [g for g in volti.raggruppa(cache, [a, b, c]) if len(g["foto"]) >= 2]
    assert gruppi and {a, b} <= gruppi[0]["foto"], [g["foto"] for g in gruppi]
    return {"volti": n, "gruppi": len(gruppi)}


@prova("converti: HEIC → JPG")
def _():
    import pillow_heif
    from PIL import Image
    from core import converti
    pillow_heif.register_heif_opener()
    d = tempfile.mkdtemp()
    h = os.path.join(d, "IMG_0001.HEIC")
    Image.new("RGB", (640, 480), "orange").save(h, format="HEIF")
    out = converti.nome_uscita(h, None, ".jpg", d)
    converti.heic_in_jpg(h, out)
    assert Image.open(out).size == (640, 480)
    return os.path.basename(out)


@prova("converti: FFmpeg, compressione video")
def _():
    import subprocess
    from core import converti, strumenti
    if not strumenti.percorso_ffmpeg():
        strumenti.scarica_ffmpeg(print)
    d = tempfile.mkdtemp()
    v = os.path.join(d, "video.mp4")
    subprocess.run([strumenti.percorso_ffmpeg(), "-y", "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=30:duration=8",
                    "-c:v", "libx264", "-crf", "8", "-pix_fmt", "yuv420p", v], check=True, capture_output=True)
    out = converti.nome_uscita(v, None, ".mp4", d)
    nuovo = converti.comprimi_video(v, out, "h265", converti.ha_nvenc())
    assert nuovo and nuovo < os.path.getsize(v), (nuovo, os.path.getsize(v))
    return {"prima": os.path.getsize(v), "dopo": nuovo, "durata": converti.durata(out)}


@prova("strumenti: scrcpy disponibile")
def _():
    from core import strumenti
    url, ver = strumenti.url_scrcpy()
    p = strumenti.scarica_scrcpy(print)
    assert os.path.exists(p)
    return {"versione": ver, "exe": p}


@prova("foto: stessa cartella con Foto/anno/mese")
def _():
    from PIL import Image
    from core import organizer
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "Foto", "2024", "01 Gennaio"))
    Image.new("RGB", (80, 80), "red").save(os.path.join(d, "Foto", "2024", "01 Gennaio", "a.jpg"))
    ops = organizer.analizza(d, d, log=lambda *a: None)
    assert len(ops) == 1, len(ops)
    return len(ops)


@prova("riparazioni: scheda, report PDF con Edge")
def _():
    os.environ["DEVICEDESK_RIPARAZIONI"] = tempfile.mkdtemp()
    from core import report_rip, riparazioni, test_tel
    s = riparazioni.nuova()
    s["cliente"]["nome"] = "Prova"
    s["test_prima"] = test_tel.risultati_vuoti()
    s["test_prima"]["touch"]["esito"] = test_tel.OK
    riparazioni.salva(s)
    assert riparazioni.carica(s["numero"])["cliente"]["nome"] == "Prova"
    assert len(riparazioni.elenco("prova")) == 1
    p = report_rip.salva(report_rip.scheda_html(s, riparazioni.cartella(s["numero"])), USCITA, "prova_scheda")
    assert p.endswith(".pdf"), f"niente PDF: {p} (Edge: {report_rip.percorso_edge()})"
    return {"pdf": os.path.getsize(p), "edge": report_rip.percorso_edge()}


@prova("stress: processore e scheda video per 8 secondi, RAM")
def _():
    from core import stress
    pr = stress.Prova(8)
    pr.avvia()
    while not pr.finita:
        time.sleep(1)
    ram = stress.prova_ram(quota=0.05, massimo=512 * 1024 ** 2)
    righe, controlli = stress.valuta(pr.campioni, pr.esito, ram)
    carico = max((c["cpu"] for c in pr.campioni), default=0)
    assert carico > 50, f"carico del processore troppo basso: {carico}"
    assert ram[1] == 0
    return {"righe": righe, "carico_max": carico, "gpu": pr.esito}


@prova("iFixit: ricerca guide")
def _():
    from core import ifixit
    g = ifixit.cerca_guide("iPhone 12")
    assert g, "nessuna guida"
    return [x["titolo"] for x in g[:3]]


@prova("sincronizza: serie TV riconosciute e riordino del PC")
def _():
    from core import catalogo
    d = tempfile.mkdtemp()
    for rel in ("Breaking.Bad.S01E01.720p.mkv", "Dark/Stagione 2/03 - Ritorno.mp4", "Inception.2010.1080p.mkv", "x.txt"):
        p = os.path.join(d, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "wb").close()
    from core import sincronizza
    m = catalogo.nuovi_nomi(list(sincronizza.elenco_locale(d)))
    assert m["Dark/Stagione 2/03 - Ritorno.mp4"] == "Serie TV/Dark/Stagione 02/Dark - S02E03 - Ritorno.mp4", m
    catalogo.riordina_pc(d, m, lambda *a: None)
    assert os.path.exists(os.path.join(d, "Serie TV", "Breaking Bad", "Stagione 01", "Breaking Bad - S01E01.mkv"))
    catalogo.annulla_riordino(d, lambda *a: None)
    assert os.path.exists(os.path.join(d, "Breaking.Bad.S01E01.720p.mkv"))
    return m


@prova("sincronizza: serie dalla cartella e controllo online (TVmaze)")
def _():
    from core import catalogo
    m = catalogo.nuovi_nomi(["Serie/The Last of Us/S01/Abbandonata S01E07 [720p].mkv",
                             "Anime/Sakamoto Days (2025)/S01/Episode 1 S01E01 [1080p].mp4"], online=True)
    assert m["Serie/The Last of Us/S01/Abbandonata S01E07 [720p].mkv"] == \
        "Serie TV/The Last of Us/Stagione 01/The Last of Us - S01E07 - Abbandonata.mkv", m
    assert m["Anime/Sakamoto Days (2025)/S01/Episode 1 S01E01 [1080p].mp4"].startswith("Anime/Sakamoto Days/"), m
    online = catalogo.controlla_online(["The Last of Us", "Sakamoto Days", "Abbandonata xyz"])
    assert online["The Last of Us"] == "The Last of Us", online
    assert online["Abbandonata xyz"] == "", online
    return online


@prova("film e serie: libreria, episodi mancanti, uscite e consigli (TVmaze)")
def _():
    from core import media
    d = tempfile.mkdtemp()
    for rel in ("Breaking.Bad.S01E01.mkv", "Breaking.Bad.S01E02.mkv", "Breaking.Bad.S01E04.mkv",
                "The Last of Us/S02/The.Last.of.Us.S02E01.mkv", "Inception.2010.1080p.mkv"):
        p = os.path.join(d, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "wb").close()
    analisi, film = media.analizza_libreria(d)
    bb = next(s for s in analisi if s["nome"] == "Breaking Bad")
    assert bb["trovata"], bb
    mancano_s1 = [m[0] for m in bb["stagioni"][1]["mancano"]]
    assert mancano_s1 == [3, 5, 6, 7], mancano_s1
    assert film and film[0][0] == "Inception", film
    recenti, arrivo = media.uscite(analisi)
    consigli = media.consigliati(analisi)
    return {"serie": [(s["nome"], s["mancanti"], s["info"].get("stato")) for s in analisi],
            "consigli": [c["info"]["nome"] for c in consigli[:8]], "arrivo": len(arrivo)}


@prova("nomi verificati: si rinomina solo ciò che esiste davvero online")
def _():
    from core import media
    d = tempfile.mkdtemp()
    rels = ["Serie/The Last of Us/S01/Abbandonata S01E07 [720p].mkv", "Serie/The Last of Us/S01/Pippo S01E15.mkv",
            "Nome Inventato Xyzq S01E01.mkv"]
    for rel in rels:
        p = os.path.join(d, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "wb").close()
    stati = {v["originale"]: (v["stato"], v["motivo"]) for v in media.verifica_nomi(d)}
    assert stati[rels[0]][0] == media.SICURO, stati
    assert stati[rels[1]][0] == media.CONTROLLARE, stati
    assert stati[rels[2]][0] == media.CONTROLLARE, stati
    m = media.mappa_sicura(d, rels)
    assert m[rels[1]] == rels[1] and m[rels[2]] == rels[2], m
    return stati


@prova("visti: un episodio visto e cancellato non risulta mancante")
def _():
    from core import media, visti
    os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
    oggi = media.dt.date(2026, 12, 12)
    scheda = {"_embedded": {"episodes": [{"season": 1, "number": n, "name": f"E{n}", "airdate": "2023-01-0" + str(n)}
                                         for n in range(1, 6)]}}
    conf = media.confronta({1: {3: "a", 5: "b"}}, scheda, oggi)
    analisi = [{"nome": "The Last of Us", "info": {}, "stagioni": conf, "locale": {1: {3: "a", 5: "b"}}}]
    media.applica_visti(analisi)
    assert analisi[0]["mancanti"] == 3, analisi[0]["mancanti"]
    visti.segna("The Last of Us", 1, 4, True)
    visti.segna("the.last.of.us", 1, 1, True)   # stessa serie scritta in un altro modo
    media.applica_visti(analisi)
    v = analisi[0]["stagioni"][1]
    assert analisi[0]["mancanti"] == 1 and [m[0] for m in v["mancano"]] == [2], v
    assert v["visti"] == [1, 4] and analisi[0]["n_visti"] == 2, v
    visti.segna("The Last of Us", 1, 4, False)   # tolto a mano: Jellyfin non lo rimette
    n = visti.unisci_jellyfin({"visti": [{"tipo": "episodio", "serie": "TLOU", "stagione": 1, "episodio": 4,
                                          "percorso": r"E:\FILM\Serie TV\The Last of Us\Stagione 01\x.mkv",
                                          "data": "2026-12-12"},
                                         {"tipo": "episodio", "serie": "TLOU", "stagione": 1, "episodio": 2,
                                          "percorso": r"E:\FILM\Serie TV\The Last of Us\Stagione 01\y.mkv",
                                          "data": "2026-12-12"}]})
    media.applica_visti(analisi)
    assert n == 1 and analisi[0]["mancanti"] == 1 and v["visti"] == [1, 2], (n, v)
    return v


@prova("raccolta: riconosce, controlla la durata, sposta in Serie TV, annulla")
def _():
    import cv2
    import numpy as np
    from core import catalogo, raccolta
    os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
    src, dst = tempfile.mkdtemp(), tempfile.mkdtemp()
    video = os.path.join(src, "The.Last.of.Us.S01E03.1080p.WEB.mp4")
    w = cv2.VideoWriter(video, cv2.VideoWriter_fourcc(*"mp4v"), 10, (320, 240))
    for i in range(40):
        w.write(np.full((240, 320, 3), i * 5, np.uint8))
    w.release()
    for nome in ("Film.In.Scaricamento.2020.mkv.!qB",):
        open(os.path.join(src, nome), "wb").write(b"x" * 10)
    vecchio = time.time() - 3600
    for n in os.listdir(src):
        os.utime(os.path.join(src, n), (vecchio, vecchio))
    raccolta.aggiungi_cartella(src, "sposta")
    fatti, dubbi = raccolta.raccogli(dst)
    # 4 secondi di video contro un episodio da più di un'ora: deve fermarsi a chiedere
    assert not fatti and len(dubbi) == 1 and "dura" in dubbi[0]["motivo"], (fatti, dubbi)
    assert dubbi[0]["nuovo"].startswith("Serie TV/The Last of Us/Stagione 01/"), dubbi[0]["nuovo"]
    riusciti = raccolta.conferma(dubbi[0])
    arrivo = os.path.join(dst, *dubbi[0]["nuovo"].split("/"))
    assert riusciti and os.path.exists(arrivo) and not os.path.exists(video), (riusciti, arrivo)
    raccolta.annulla(raccolta.stato()["storico"][-1])
    assert os.path.exists(video) and not os.path.exists(arrivo)
    assert raccolta.nuovi(dst) == {}, "annullato: non deve riprenderlo"
    return {"motivo": dubbi[0]["motivo"], "nuovo": dubbi[0]["nuovo"]}


@prova("analisi video: durata e animazione")
def _():
    import cv2
    import numpy as np
    from core import analisi_video
    d = tempfile.mkdtemp()
    p = os.path.join(d, "cartone.mp4")
    w = cv2.VideoWriter(p, cv2.VideoWriter_fourcc(*"mp4v"), 25, (640, 360))
    for i in range(300):
        f = np.full((360, 640, 3), (200, 150, 90), np.uint8)
        cv2.circle(f, (100 + i, 180), 60, (30, 200, 250), -1)
        w.write(f)
    w.release()
    r = analisi_video.descrivi(p)
    assert r["durata"] and abs(r["durata"] - 0.2) < 0.05 and r["animazione"] > 0.7, r
    return r


@prova("TV e streaming: installa e configura Jellyfin, librerie, scheda di rete")
def _():
    from core import impostazioni, streaming
    os.environ.setdefault("LOCALAPPDATA", tempfile.mkdtemp())
    installer = None if streaming.percorso_jellyfin() else streaming.scarica_installer(print)
    cart = tempfile.mkdtemp()
    esito = streaming.esegui_come_amministratore(streaming.script_preparazione(installer, None, cart))
    assert streaming.percorso_jellyfin(), f"Jellyfin non installato: {esito}"
    assert streaming.avvia_server(), "Jellyfin non parte"
    cred = streaming.configura(cart, print)
    nomi = [v["Name"] for v in streaming._richiesta("GET", "/Library/VirtualFolders", token=cred["token"])]
    assert {"Serie TV", "Anime", "Film"} <= set(nomi), nomi
    assert streaming.sta_guardando() is False
    # visti: un piccolo video di prova, lo segno come visto su Jellyfin e DeviceDesk deve accorgersene
    from core import visti
    import cv2
    import numpy as np
    cartella_ep = os.path.join(cart, "Serie TV", "Prova Visti", "Stagione 01")
    os.makedirs(cartella_ep, exist_ok=True)
    video = os.path.join(cartella_ep, "Prova Visti - S01E01.mp4")
    w = cv2.VideoWriter(video, cv2.VideoWriter_fourcc(*"mp4v"), 10, (320, 240))
    for i in range(30):
        w.write(np.full((240, 320, 3), i * 8, np.uint8))
    w.release()
    streaming.aggiorna_librerie()
    uid = streaming._id_utente(cred["token"])
    trovato = None
    for _ in range(40):
        time.sleep(3)
        el = streaming._elementi([f"/Users/{uid}/Items?IncludeItemTypes=Episode&Recursive=true&Fields=Path",
                                  f"/Items?userId={uid}&IncludeItemTypes=Episode&Recursive=true&Fields=Path"],
                                 cred["token"])
        trovato = next((e for e in el if "Prova Visti" in (e.get("Path") or "")), None)
        if trovato:
            break
    assert trovato, "Jellyfin non ha trovato l'episodio di prova"
    for p in (f"/Users/{uid}/PlayedItems/{trovato['Id']}", f"/UserPlayedItems/{trovato['Id']}?userId={uid}"):
        try:
            streaming._richiesta("POST", p, token=cred["token"])
            break
        except RuntimeError:
            continue
    att = streaming.attivita_jellyfin()
    assert any(v["stagione"] == 1 and v["episodio"] == 1 and "Prova Visti" in v["percorso"] for v in att["visti"]), att
    visti.unisci_jellyfin(att)
    assert (1, 1) in visti.episodi_visti(visti.carica(), "Prova Visti"), visti.carica()
    return {"esito": esito, "librerie": nomi, "attivita": att, "scheda": streaming.scheda_di_rete(), "riposo": streaming.stati_riposo(),
            "versione": streaming.in_esecuzione().get("Version")}


with open(os.path.join(USCITA, "prove.json"), "w", encoding="utf-8") as f:
    json.dump(esiti, f, indent=2, ensure_ascii=False, default=str)
errori = [e for e in esiti if e["esito"] == "ERRORE"]
print(f"\n{len(esiti) - len(errori)} prove riuscite, {len(errori)} fallite")
sys.exit(1 if errori else 0)
