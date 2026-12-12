"""Pagine per il laboratorio: schede di riparazione (accettazione, test prima/dopo, riparazione),
controllo dell'usato con certificato di cancellazione, diagnosi avanzata dei telefoni, stress test del PC."""

import datetime as dt
import logging
import os
import threading
import webbrowser
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image, ImageOps

from core import (android, backup, diagnosi, ifixit, impostazioni, ios, panic, report_rip, riparazioni, stress,
                  test_tel, usato)
from ui import tema
from ui.tema import (ACC, BAD, CARD, CARD2, CARD_SEL, DIM, LINE, LINE2, PRIM, TXT, WARN, Grafico, bottone, campo, card,
                     casella, etichetta, font, intestazione, pillola, riga_esito, schede, sezione, vuoto)

APP = "DeviceDesk"
COL_ESITO = {diagnosi.OK: ACC, diagnosi.ATTENZIONE: WARN, diagnosi.PROBLEMA: BAD}
COL_TEST = {test_tel.OK: ACC, test_tel.KO: BAD, test_tel.NT: DIM}


def svuota(w):
    for c in w.winfo_children():
        c.destroy()


def apri(p):
    try:
        os.startfile(p)
    except Exception:
        logging.exception("apri %s", p)


def in_thread(widget, lavoro, fatto=None, errore=None):
    """Esegue lavoro() in sottofondo, poi fatto(risultato) nella finestra."""
    def corri():
        try:
            r = lavoro()
        except Exception as exc:
            logging.exception("lavoro in sottofondo")
            if errore:
                widget.after(0, lambda m=str(exc): errore(m))
            return
        if fatto:
            widget.after(0, lambda: fatto(r))
    threading.Thread(target=corri, daemon=True).start()


def trova_telefono(app):
    """Il telefono da usare: quello scelto nella pagina Telefoni, altrimenti il primo pronto collegato."""
    if "telefoni" in app.pagine:
        d = getattr(app.pagine["telefoni"], "dispositivo", None)
        if d and d.get("stato") == "device":
            return d
    trovati = []
    try:
        if not android.percorso_adb():
            android.scarica_adb(app.stato)
        for d in android.dispositivi():
            d["tipo"] = "android"
            trovati.append(d)
    except Exception:
        logging.exception("cerca android")
    if ios.disponibile():
        for d in ios.dispositivi():
            d["tipo"] = "ios"
            trovati.append(d)
    pronti = sorted((d for d in trovati if d["stato"] == "device"),
                    key=lambda d: d["tipo"] == "android" and android.e_wifi(d["seriale"]))   # prima il cavo
    if pronti:
        return pronti[0]
    if trovati:
        raise RuntimeError("Telefono collegato ma non autorizzato: sbloccalo e accetta la richiesta sul telefono.")
    raise RuntimeError("Nessun telefono collegato. Per Android serve il Debug USB attivo (vedi pagina Telefoni).")


def nome_tel(d):
    if not d:
        return "nessun telefono"
    return f"{d.get('modello') or ('Android' if d['tipo'] == 'android' else 'iPhone')} " \
           f"({'Android' if d['tipo'] == 'android' else 'iPhone'})"


def leggi_tutto(d, log):
    """Diagnostica + identità del telefono in un unico dizionario."""
    mod = android if d["tipo"] == "android" else ios
    dati = mod.diagnostica(d["seriale"], log=log)
    try:
        ide = test_tel.identita_android(d["seriale"]) if d["tipo"] == "android" else test_tel.identita_ios(d["seriale"])
        for k, v in ide.items():
            if v:
                dati[k] = v
    except Exception:
        logging.exception("identità")
    return dati


# =========================================================================== finestre di supporto
class FinestraTouch(ctk.CTkToplevel):
    """Griglia che si colora dove il dito tocca lo schermo del telefono (letto in tempo reale)."""

    COLONNE, RIGHE = 9, 18

    def __init__(self, master, seriale, fatto):
        super().__init__(master)
        self.title("Test del touch")
        self.geometry("420x860")
        self.configure(fg_color=tema.BG)
        self.fatto = fatto
        self.toccate = set()
        etichetta(self, "Passa il dito su tutto lo schermo del telefono", TXT, 14, True).pack(pady=(14, 2))
        self.l = etichetta(self, "0% coperto", DIM, 12)
        self.l.pack()
        self.tela = ctk.CTkCanvas(self, width=360, height=640, highlightthickness=0, bg=tema.colore(CARD2))
        self.tela.pack(pady=10)
        self.celle = {}
        w, h = 360 / self.COLONNE, 640 / self.RIGHE
        for r in range(self.RIGHE):
            for c in range(self.COLONNE):
                self.celle[(c, r)] = self.tela.create_rectangle(c * w + 1, r * h + 1, (c + 1) * w - 1, (r + 1) * h - 1,
                                                                fill=tema.colore(LINE), outline="")
        riga = ctk.CTkFrame(self, fg_color="transparent")
        riga.pack(fill="x", padx=20, pady=(0, 14))
        bottone(riga, "Ricomincia", self.ricomincia, primario=False, width=110).pack(side="left")
        bottone(riga, "Difetto", lambda: self.chiudi(test_tel.KO), stile="pericolo", width=90).pack(side="right")
        bottone(riga, "Funziona", lambda: self.chiudi(test_tel.OK), width=100).pack(side="right", padx=6)
        self.asc = test_tel.Ascoltatore(seriale, su_tocco=lambda x, y: self.after(0, lambda: self.tocco(x, y)))
        self.protocol("WM_DELETE_WINDOW", lambda: self.chiudi(None))
        self.after(200, self.lift)
        try:
            self.asc.avvia()
        except Exception as exc:
            self.l.configure(text=f"Non riesco a leggere il touch: {exc}", text_color=BAD)

    def tocco(self, x, y):
        cella = (min(self.COLONNE - 1, int(x * self.COLONNE)), min(self.RIGHE - 1, int(y * self.RIGHE)))
        if cella in self.toccate or not self.winfo_exists():
            return
        self.toccate.add(cella)
        self.tela.itemconfigure(self.celle[cella], fill=tema.colore(ACC))
        pct = len(self.toccate) * 100 // len(self.celle)
        self.l.configure(text=f"{pct}% coperto" + ("  ·  tutto lo schermo risponde ✓" if pct == 100 else ""))

    def ricomincia(self):
        self.toccate.clear()
        for i in self.celle.values():
            self.tela.itemconfigure(i, fill=tema.colore(LINE))
        self.l.configure(text="0% coperto")

    def chiudi(self, esito):
        self.asc.ferma()
        pct = len(self.toccate) * 100 // len(self.celle)
        if esito:
            mancanti = len(self.celle) - len(self.toccate)
            self.fatto(esito, f"{pct}% dello schermo provato" + (f", {mancanti} zone non toccate" if mancanti else ""))
        self.destroy()


class FinestraWebcam(ctk.CTkToplevel):
    """Anteprima della webcam per fotografare i danni all'ingresso."""

    def __init__(self, master, scatta):
        super().__init__(master)
        self.title("Foto con la webcam")
        self.geometry("700x600")
        self.configure(fg_color=tema.BG)
        self.scatta_cb, self.ultimo, self.cam = scatta, None, None
        self.vista = ctk.CTkLabel(self, text="Accendo la webcam…", width=640, height=480, fg_color=CARD2,
                                  corner_radius=10, text_color=DIM)
        self.vista.pack(padx=20, pady=(20, 10))
        riga = ctk.CTkFrame(self, fg_color="transparent")
        riga.pack(fill="x", padx=20)
        self.l = etichetta(riga, "", DIM, 12)
        self.l.pack(side="left")
        bottone(riga, "Chiudi", self.chiudi, primario=False, width=90).pack(side="right")
        bottone(riga, "📷  Scatta", self.scatta, width=120).pack(side="right", padx=6)
        self.protocol("WM_DELETE_WINDOW", self.chiudi)
        self.after(200, self.lift)
        self.after(100, self.apri)

    def apri(self):
        try:
            import cv2
            self.cam = cv2.VideoCapture(0, getattr(cv2, "CAP_DSHOW", 0))
            if not self.cam.isOpened():
                raise RuntimeError("nessuna webcam trovata")
        except Exception as exc:
            self.vista.configure(text=f"Webcam non disponibile: {exc}")
            self.cam = None
            return
        self.aggiorna()

    def aggiorna(self):
        if not self.cam or not self.winfo_exists():
            return
        ok, frame = self.cam.read()
        if ok:
            im = Image.fromarray(frame[:, :, ::-1])
            self.ultimo = im
            vis = ImageOps.contain(im, (640, 480))
            ci = ctk.CTkImage(light_image=vis, dark_image=vis, size=vis.size)
            self.vista.configure(image=ci, text="")
            self.vista._ci = ci
        self.after(60, self.aggiorna)

    def scatta(self):
        if self.ultimo is not None:
            self.scatta_cb(self.ultimo.copy())
            self.l.configure(text="Foto salvata ✓  (puoi scattarne altre)")

    def chiudi(self):
        if self.cam:
            self.cam.release()
            self.cam = None
        self.destroy()


# =========================================================================== test guidati
class VistaTest(ctk.CTkFrame):
    """Lista dei test con esito OK / Difetto / Non provato e i comandi automatici su Android."""

    def __init__(self, master, pagina, fase):
        super().__init__(master, fg_color="transparent")
        self.pagina, self.app, self.fase = pagina, pagina.app, fase   # fase: "test_prima" o "test_dopo"
        self.asc = None
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        testa = card(self, corner_radius=12)
        testa.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        self.l_tel = etichetta(testa, "", DIM, 12, anchor="w")
        self.l_tel.pack(side="left", padx=14, pady=8)
        self.l_ries = etichetta(testa, "", TXT, 12, True)
        self.l_ries.pack(side="left", padx=10)
        bottone(testa, "Collega telefono", self.pagina.cerca_telefono, primario=False, width=140, height=30
                ).pack(side="right", padx=(4, 10), pady=6)
        bottone(testa, "Gli altri tutti OK", self.altri_ok, primario=False, width=140, height=30
                ).pack(side="right", padx=4)
        if fase == "test_dopo":
            bottone(testa, "Ripeti quelli fatti all'arrivo", self.come_prima, stile="fantasma", width=200, height=30
                    ).pack(side="right", padx=4)
        self.lista = ctk.CTkScrollableFrame(self, fg_color="transparent", scrollbar_button_color=LINE2)
        self.lista.grid(row=1, column=0, sticky="nsew")
        self.lista.grid_columnconfigure(0, weight=1)
        self.righe = {}
        for i, (k, nome, come, azione) in enumerate(test_tel.TEST):
            f = card(self.lista, corner_radius=10)
            f.grid(row=i, column=0, sticky="ew", pady=2)
            f.grid_columnconfigure(1, weight=1)
            pallino = ctk.CTkFrame(f, width=10, height=10, corner_radius=5, fg_color=DIM)
            pallino.grid(row=0, column=0, rowspan=2, padx=(12, 10))
            etichetta(f, nome, TXT, 13, True, anchor="w").grid(row=0, column=1, sticky="w", pady=(6, 0))
            etichetta(f, come, DIM, 11, anchor="w", justify="left", wraplength=520).grid(row=1, column=1, sticky="w",
                                                                                         pady=(0, 6))
            b_az = bottone(f, "▶  Prova", lambda k=k, a=azione: self.esegui(k, a), primario=False, width=96, height=28)
            b_az.grid(row=0, column=2, rowspan=2, padx=4)
            esito = schede(f, list(test_tel.NOMI_ESITO.values()), lambda v, k=k: self.imposta(k, v), height=28)
            esito.grid(row=0, column=3, rowspan=2, padx=4)
            nota = ctk.StringVar()
            e = campo(f, textvariable=nota, width=200, height=28, placeholder_text="nota")
            e.grid(row=0, column=4, rowspan=2, padx=(4, 12))
            nota.trace_add("write", lambda *_, k=k, v=nota: self._nota(k, v.get()))
            self.righe[k] = {"pallino": pallino, "esito": esito, "nota": nota, "azione": azione, "b": b_az}

    # ---------------------------------------------------------------- dati
    def _ris(self):
        s = self.pagina.scheda
        if not s.get(self.fase):
            s[self.fase] = test_tel.risultati_vuoti()
        for k in self.righe:
            s[self.fase].setdefault(k, {"esito": test_tel.NT, "nota": ""})
        return s[self.fase]

    def carica(self):
        r = self._ris()
        self._caricando = True
        for k, w in self.righe.items():
            w["esito"].set(test_tel.NOMI_ESITO[r[k]["esito"]])
            w["nota"].set(r[k].get("nota", ""))
            w["pallino"].configure(fg_color=COL_TEST[r[k]["esito"]])
        self._caricando = False
        self.aggiorna_tel()
        self._riassunto()

    def aggiorna_tel(self):
        d = self.pagina.telefono
        self.l_tel.configure(text=f"Telefono: {nome_tel(d)}")
        for k, w in self.righe.items():
            ok = bool(d) and bool(w["azione"]) and (d["tipo"] == "android" or w["azione"] == "ricarica")
            w["b"].grid() if ok else w["b"].grid_remove()

    def _riassunto(self):
        ok, ko, nt = test_tel.riassunto(self._ris())
        self.l_ries.configure(text=f"OK {ok}  ·  Difetti {ko}  ·  Non provati {nt}",
                              text_color=BAD if ko else ACC if not nt else TXT)

    def imposta(self, k, valore_o_codice, nota=None):
        if getattr(self, "_caricando", False):
            return
        codice = next((c for c, n in test_tel.NOMI_ESITO.items() if n == valore_o_codice), valore_o_codice)
        r = self._ris()
        r[k]["esito"] = codice
        w = self.righe[k]
        w["esito"].set(test_tel.NOMI_ESITO[codice])
        w["pallino"].configure(fg_color=COL_TEST[codice])
        if nota is not None:
            w["nota"].set(nota)
        self._riassunto()
        self.pagina.salva_dopo()

    def _nota(self, k, testo):
        if getattr(self, "_caricando", False):
            return
        self._ris()[k]["nota"] = testo
        self.pagina.salva_dopo()

    def altri_ok(self):
        for k, r in self._ris().items():
            if r["esito"] == test_tel.NT:
                self.imposta(k, test_tel.OK)

    def come_prima(self):
        prima = self.pagina.scheda.get("test_prima") or {}
        fatti = [k for k, r in prima.items() if r.get("esito") != test_tel.NT]
        if not fatti:
            return messagebox.showinfo(APP, "All'arrivo non è stato fatto nessun test.")
        self.app.stato("Da ripetere: " + ", ".join(n for k, n, *_ in test_tel.TEST if k in fatti))

    # ---------------------------------------------------------------- comandi automatici
    def esegui(self, k, azione):
        d = self.pagina.telefono
        if not d:
            return messagebox.showinfo(APP, "Collega prima il telefono e premi «Collega telefono».")
        s = d["seriale"]
        st = self.app.stato
        if azione == "touch":
            FinestraTouch(self, s, lambda es, nota: self.imposta(k, es, nota))
        elif azione == "tasti":
            self._tasti(k, s)
        elif azione == "colori":
            st("Copio i colori sul telefono…")
            in_thread(self, lambda: test_tel.mostra_colori(s),
                      lambda _: st("Colori aperti sul telefono: scorri per cambiarli. Tocca lo schermo per nascondere i "
                                   "pulsanti della Galleria."), lambda m: st(f"Colori non riusciti: {m}"))
        elif azione == "tono":
            in_thread(self, lambda: test_tel.suona_tono(s), lambda _: st("Tono di prova avviato sul telefono."),
                      lambda m: st(f"Tono non riuscito: {m}"))
        elif azione == "chiamata":
            in_thread(self, lambda: test_tel.apri_telefono(s), lambda _: st("Telefono aperto: chiama la segreteria."))
        elif azione == "registratore":
            in_thread(self, lambda: test_tel.apri_registratore(s), lambda _: st("Registratore aperto sul telefono."))
        elif azione == "vibra":
            in_thread(self, lambda: test_tel.vibra(s),
                      lambda ok: st("Vibrazione inviata: l'hai sentita?" if ok else
                                    "Questo telefono non accetta il comando: prova dalle impostazioni dei suoni."))
        elif azione == "fotocamera":
            def lavoro():
                n = test_tel.fotocamere(s)
                test_tel.apri_fotocamera(s)
                return n
            in_thread(self, lavoro, lambda n: self.imposta(k, self._ris()[k]["esito"],
                                                            f"{n} fotocamere viste dal telefono" if n else None))
        elif azione == "sensori":
            def fatto(r):
                presenti, mancanti, tot = r
                if mancanti:
                    self.imposta(k, test_tel.KO, "Non trovati: " + ", ".join(mancanti))
                else:
                    self.imposta(k, self._ris()[k]["esito"], f"Tutti presenti ({tot} sensori)")
            in_thread(self, lambda: test_tel.sensori(s), fatto, lambda m: st(f"Sensori non letti: {m}"))
        elif azione == "radio":
            def fatto(r):
                for chiave in ("wifi", "bluetooth", "nfc"):
                    es = self._ris()[chiave]["esito"]
                    if chiave == "nfc" and r[chiave] == "non presente":
                        es = test_tel.NT
                    self.imposta(chiave, es, r[chiave])
                st("Stato di Wi-Fi, Bluetooth e NFC letto dal telefono.")
            in_thread(self, lambda: test_tel.radio(s), fatto, lambda m: st(f"Lettura non riuscita: {m}"))
        elif azione == "ricarica":
            if d["tipo"] == "android":
                def fatto(a):
                    if a["fonti"]:
                        self.imposta(k, test_tel.OK, f"{a['stato'] or 'collegato'} da {', '.join(a['fonti'])}")
                    else:
                        self.imposta(k, self._ris()[k]["esito"], "nessun caricatore rilevato")
                in_thread(self, lambda: test_tel.alimentazione(s), fatto)
            else:
                def fatto(a):
                    if a["in_carica"] or a["collegato"]:
                        self.imposta(k, test_tel.OK, f"in carica, livello {a.get('livello')}%")
                    else:
                        self.imposta(k, self._ris()[k]["esito"], "nessun caricatore rilevato")
                in_thread(self, lambda: test_tel.ricarica_ios(s), fatto)

    def _tasti(self, k, seriale):
        w = self.righe[k]
        if self.asc:
            self.asc.ferma()
            self.asc = None
            w["b"].configure(text="▶  Prova")
            return
        premuti = set()

        def su_tasto(nome):
            if nome in test_tel.TASTI_ATTESI:
                premuti.add(nome)
                self.after(0, aggiorna)

        def aggiorna():
            nota = "premuti: " + ", ".join(test_tel.TASTI_ATTESI[t] for t in test_tel.TASTI_ATTESI if t in premuti)
            if premuti >= set(test_tel.TASTI_ATTESI):
                self.imposta(k, test_tel.OK, "tutti i tasti funzionano")
                if self.asc:
                    self.asc.ferma()
                    self.asc = None
                w["b"].configure(text="▶  Prova")
            else:
                self.imposta(k, self._ris()[k]["esito"], nota)
        self.asc = test_tel.Ascoltatore(seriale, su_tasto=su_tasto)
        try:
            self.asc.avvia()
        except Exception as exc:
            self.asc = None
            return self.app.stato(f"Non riesco a leggere i tasti: {exc}")
        w["b"].configure(text="■  Ferma")
        self.app.stato("Premi volume su, volume giù e accensione sul telefono.")


# =========================================================================== pagina schede di riparazione
class PaginaRiparazioni(ctk.CTkFrame):
    SCHEDE = ["Accettazione", "Test all'arrivo", "Test alla consegna", "Riparazione"]

    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.scheda = None
        self.telefono = None
        self._timer = None
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)
        testa = intestazione(self, "Schede riparazione", "Accettazione del dispositivo, test all'arrivo e alla consegna, "
                             "report PDF per il cliente.")
        testa.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        bottone(testa.azioni, "+  Nuova scheda", self.nuova, width=150).pack(side="right")
        bottone(testa.azioni, "Intestazione del laboratorio…", self.intestazione_lab, primario=False, width=220
                ).pack(side="right", padx=8)

        sx = card(self, width=290, corner_radius=14)
        sx.grid(row=1, column=0, sticky="nsw", padx=(0, 12))
        sx.pack_propagate(False)
        # senza textvariable: altrimenti il suggerimento grigio non compare
        self.e_cerca = campo(sx, placeholder_text="Cerca cliente, modello, IMEI…", height=32)
        self.e_cerca.pack(fill="x", padx=10, pady=(10, 6))
        self.e_cerca.bind("<KeyRelease>", lambda _e: self.after(250, self.aggiorna_elenco))
        self.elenco = ctk.CTkScrollableFrame(sx, fg_color="transparent", scrollbar_button_color=LINE2)
        self.elenco.pack(fill="both", expand=True, padx=4, pady=(0, 8))

        self.dx = ctk.CTkFrame(self, fg_color="transparent")
        self.dx.grid(row=1, column=1, sticky="nsew")
        self.dx.grid_columnconfigure(0, weight=1)
        self.dx.grid_rowconfigure(2, weight=1)
        self.aggiorna_elenco()
        self._vuota()

    # ---------------------------------------------------------------- elenco
    def aggiorna_elenco(self):
        svuota(self.elenco)
        testo = self.e_cerca.get().strip() if hasattr(self, "e_cerca") else ""
        voci = riparazioni.elenco(testo)
        if not voci:
            etichetta(self.elenco, "Nessuna scheda.\nPremi «Nuova scheda» per iniziare."
                      if not testo else "Nessuna scheda trovata.", DIM, 12, justify="left").pack(anchor="w", padx=8, pady=8)
        colori = {"Accettato": PRIM, "In lavorazione": WARN, "Pronto": ACC, "Consegnato": DIM}
        for s in voci[:300]:
            scelta = self.scheda is not None and s["numero"] == self.scheda["numero"]
            f = ctk.CTkFrame(self.elenco, fg_color=CARD_SEL if scelta else "transparent", corner_radius=10, cursor="hand2")
            f.pack(fill="x", pady=1)
            r1 = ctk.CTkFrame(f, fg_color="transparent")
            r1.pack(fill="x", padx=10, pady=(6, 0))
            l1 = etichetta(r1, s["cliente"]["nome"] or "(senza nome)", TXT, 13, True, anchor="w")
            l1.pack(side="left")
            p = pillola(r1, s.get("stato", ""), colori.get(s.get("stato"), DIM))
            p.pack(side="right")
            modello = f"{s['dispositivo'].get('marca', '')} {s['dispositivo'].get('modello', '')}".strip() or "dispositivo"
            l2 = etichetta(f, f"{s['numero']}  ·  {modello}", DIM, 11, anchor="w")
            l2.pack(fill="x", padx=10, pady=(0, 6))
            for w in (f, r1, l1, l2, p):
                w.bind("<Button-1>", lambda e, n=s["numero"]: self.apri(n))

    def _vuota(self):
        svuota(self.dx)
        vuoto(self.dx, "🛠", "Nessuna scheda aperta",
              "Premi «Nuova scheda» quando arriva un dispositivo: colleghi il telefono e i dati si compilano da soli.\n"
              "Poi fai i test all'arrivo, ripari, rifai i test alla consegna e stampi il report per il cliente."
              ).grid(row=0, column=0, pady=80)

    def nuova(self):
        self.salva_ora()
        self.scheda = riparazioni.nuova()
        self.aggiorna_elenco()
        self._mostra()
        self.app.stato(f"Scheda {self.scheda['numero']} creata: collega il telefono e premi «Leggi dal telefono».")

    def apri(self, numero):
        self.salva_ora()
        try:
            self.scheda = riparazioni.carica(numero)
        except (OSError, ValueError) as exc:
            return messagebox.showerror(APP, f"Non riesco ad aprire la scheda: {exc}")
        self.aggiorna_elenco()
        self._mostra()

    # ---------------------------------------------------------------- salvataggio
    def salva_dopo(self):
        if self._timer:
            self.after_cancel(self._timer)
        self._timer = self.after(700, self.salva_ora)

    def salva_ora(self):
        if self._timer:
            self.after_cancel(self._timer)
            self._timer = None
        if self.scheda:
            try:
                riparazioni.salva(self.scheda)
            except OSError as exc:
                self.app.stato(f"Salvataggio non riuscito: {exc}")

    # ---------------------------------------------------------------- dettaglio
    def _mostra(self):
        svuota(self.dx)
        s = self.scheda
        top = ctk.CTkFrame(self.dx, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        etichetta(top, f"Scheda {s['numero']}", TXT, 18, True).pack(side="left")
        self.stato = schede(top, riparazioni.STATI, self._cambia_stato, height=30)
        self.stato.pack(side="left", padx=14)
        self.stato.set(s.get("stato", riparazioni.STATI[0]))
        bottone(top, "🗑", self.elimina, stile="fantasma", width=36, height=30).pack(side="right")
        bottone(top, "Cartella", lambda: apri(riparazioni.cartella(s["numero"])), primario=False, width=90,
                height=30).pack(side="right", padx=4)
        bottone(top, "📄  Report PDF", self.report, width=140, height=30).pack(side="right", padx=4)
        self.tab = schede(self.dx, self.SCHEDE, self._scheda, height=32)
        self.tab.grid(row=1, column=0, sticky="w", pady=(0, 8))
        self.contenuto = ctk.CTkFrame(self.dx, fg_color="transparent")
        self.contenuto.grid(row=2, column=0, sticky="nsew")
        self.contenuto.grid_columnconfigure(0, weight=1)
        self.contenuto.grid_rowconfigure(0, weight=1)
        self.viste = {}
        self.tab.set(self.SCHEDE[0])
        self._scheda(self.SCHEDE[0])

    def mostra_scheda(self, nome):
        if self.scheda:
            self.tab.set(nome)
            self._scheda(nome)

    def _scheda(self, nome):
        self.salva_ora()
        if nome not in self.viste:
            self.viste[nome] = {"Accettazione": self._vista_accettazione,
                                "Test all'arrivo": lambda: VistaTest(self.contenuto, self, "test_prima"),
                                "Test alla consegna": lambda: VistaTest(self.contenuto, self, "test_dopo"),
                                "Riparazione": self._vista_riparazione}[nome]()
        for v in self.viste.values():
            v.grid_forget()
        v = self.viste[nome]
        v.grid(row=0, column=0, sticky="nsew")
        if hasattr(v, "carica"):
            v.carica()

    def _cambia_stato(self, valore):
        self.scheda["stato"] = valore
        if valore == "Consegnato" and not self.scheda.get("consegna"):
            self.scheda["consegna"] = dt.datetime.now().isoformat(timespec="minutes")
        self.salva_ora()
        self.aggiorna_elenco()

    def elimina(self):
        if not messagebox.askyesno(APP, f"Eliminare la scheda {self.scheda['numero']} con foto e report?\n"
                                        "Non si può annullare."):
            return
        riparazioni.elimina(self.scheda["numero"])
        self.scheda = None
        self.aggiorna_elenco()
        self._vuota()

    def report(self):
        self.salva_ora()
        s = self.scheda
        cart = riparazioni.cartella(s["numero"])
        self.app.stato("Creo il report…")

        def lavoro():
            return report_rip.salva(report_rip.scheda_html(s, cart), cart, f"Scheda_{s['numero']}")
        in_thread(self, lavoro, lambda p: (apri(p), self.app.stato(f"Report salvato: {p}")),
                  lambda m: self.app.stato(f"Report non riuscito: {m}"))

    def intestazione_lab(self):
        fin = ctk.CTkToplevel(self)
        fin.title("Intestazione del laboratorio")
        fin.geometry("460x300")
        fin.configure(fg_color=tema.BG)
        etichetta(fin, "Nome, indirizzo, telefono, P.IVA: compare in alto a destra nei report.", DIM, 12,
                  wraplength=420, justify="left").pack(anchor="w", padx=16, pady=(14, 6))
        t = ctk.CTkTextbox(fin, height=150, fg_color=CARD2, text_color=TXT, border_width=1, border_color=LINE,
                           font=font(13))
        t.pack(fill="x", padx=16)
        t.insert("1.0", impostazioni.carica().get("laboratorio", ""))

        def ok():
            impostazioni.imposta("laboratorio", t.get("1.0", "end-1c").strip())
            fin.destroy()
        bottone(fin, "Salva", ok, width=110).pack(anchor="e", padx=16, pady=12)
        fin.after(200, fin.lift)

    # ---------------------------------------------------------------- telefono
    def cerca_telefono(self, poi=None):
        self.app.stato("Cerco il telefono collegato…")

        def fatto(d):
            self.telefono = d
            for v in self.viste.values():
                if hasattr(v, "aggiorna_tel"):
                    v.aggiorna_tel()
            self.app.stato(f"Telefono collegato: {nome_tel(d)}")
            if poi:
                poi(d)
        in_thread(self, lambda: trova_telefono(self.app), fatto, lambda m: (self.app.stato(m),
                                                                             messagebox.showinfo(APP, m)))

    # ---------------------------------------------------------------- accettazione
    def _campo(self, master, r, c, testo, percorso, larghezza=None):
        etichetta(master, testo, DIM, 12, anchor="w").grid(row=r, column=c, sticky="w", padx=(0, 8), pady=3)
        cont = self.scheda
        for p in percorso[:-1]:
            cont = cont[p]
        v = ctk.StringVar(value="" if cont.get(percorso[-1]) is None else str(cont.get(percorso[-1])))

        def scrivi(*_):
            cont[percorso[-1]] = v.get()
            self.salva_dopo()
            if percorso[0] == "cliente" or percorso[-1] == "modello":
                self.after(800, self.aggiorna_elenco)
        v.trace_add("write", scrivi)
        e = campo(master, textvariable=v, height=30, **({"width": larghezza} if larghezza else {}))
        e.grid(row=r, column=c + 1, sticky="ew", pady=3, padx=(0, 18))
        return v

    def _testo(self, master, chiave, altezza=64):
        t = ctk.CTkTextbox(master, height=altezza, fg_color=CARD2, text_color=TXT, border_width=1, border_color=LINE,
                           font=font(12), wrap="word")
        t.insert("1.0", self.scheda.get(chiave, ""))

        def scrivi(_e=None):
            self.scheda[chiave] = t.get("1.0", "end-1c")
            self.salva_dopo()
        t.bind("<KeyRelease>", scrivi)
        return t

    def _vista_accettazione(self):
        v = ctk.CTkScrollableFrame(self.contenuto, fg_color="transparent", scrollbar_button_color=LINE2)
        v.grid_columnconfigure(0, weight=1)
        self.vars = {}
        # dispositivo
        f = card(v, corner_radius=12)
        f.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        f.grid_columnconfigure((1, 3), weight=1)
        riga = ctk.CTkFrame(f, fg_color="transparent")
        riga.grid(row=0, column=0, columnspan=4, sticky="ew", padx=14, pady=(10, 4))
        sezione(riga, "Dispositivo").pack(side="left")
        self.b_leggi = bottone(riga, "📲  Leggi dal telefono collegato", self.leggi_telefono, width=240, height=30)
        self.b_leggi.pack(side="right")
        self.b_imei = bottone(riga, "Mostra IMEI sul telefono (*#06#)", self.mostra_imei, primario=False, width=240,
                              height=30)
        self.b_imei.pack(side="right", padx=6)
        g = ctk.CTkFrame(f, fg_color="transparent")
        g.grid(row=1, column=0, columnspan=4, sticky="ew", padx=14, pady=(0, 10))
        g.grid_columnconfigure((1, 3), weight=1)
        for i, (t, k) in enumerate((("Marca", "marca"), ("Modello", "modello"), ("IMEI", "imei"), ("Seriale", "seriale"),
                                    ("Sistema", "sistema"), ("Colore", "colore"), ("Batteria %", "batteria_pct"),
                                    ("Cicli batteria", "cicli"))):
            self.vars[k] = self._campo(g, i // 2, (i % 2) * 2, t, ("dispositivo", k))
        # cliente
        f = card(v, corner_radius=12)
        f.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        sezione(f, "Cliente").pack(anchor="w", padx=14, pady=(10, 4))
        g = ctk.CTkFrame(f, fg_color="transparent")
        g.pack(fill="x", padx=14, pady=(0, 10))
        g.grid_columnconfigure((1, 3, 5), weight=1)
        for i, (t, k) in enumerate((("Nome", "nome"), ("Telefono", "telefono"), ("Email", "email"))):
            self._campo(g, 0, i * 2, t, ("cliente", k))
        # ingresso
        f = card(v, corner_radius=12)
        f.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        f.grid_columnconfigure((0, 1), weight=1)
        sezione(f, "Ingresso").grid(row=0, column=0, sticky="w", padx=14, pady=(10, 4))
        etichetta(f, "Difetto dichiarato dal cliente", DIM, 12).grid(row=1, column=0, sticky="w", padx=14)
        etichetta(f, "Stato estetico (graffi, ammaccature, vetro…)", DIM, 12).grid(row=1, column=1, sticky="w", padx=14)
        self._testo(f, "difetto").grid(row=2, column=0, sticky="ew", padx=14, pady=(2, 6))
        self._testo(f, "estetica").grid(row=2, column=1, sticky="ew", padx=14, pady=(2, 6))
        g = ctk.CTkFrame(f, fg_color="transparent")
        g.grid(row=3, column=0, columnspan=2, sticky="ew", padx=14, pady=(0, 6))
        g.grid_columnconfigure((1, 3), weight=1)
        self._campo(g, 0, 0, "Codice di sblocco", ("sblocco",))
        self._campo(g, 0, 2, "Accessori consegnati", ("accessori",))
        self._campo(g, 1, 0, "Preventivo €", ("preventivo",))
        self._campo(g, 1, 2, "Acconto €", ("acconto",))
        # foto
        fr = ctk.CTkFrame(f, fg_color="transparent")
        fr.grid(row=4, column=0, columnspan=2, sticky="ew", padx=14, pady=(4, 12))
        riga = ctk.CTkFrame(fr, fg_color="transparent")
        riga.pack(fill="x")
        etichetta(riga, "Foto dei danni all'arrivo", DIM, 12).pack(side="left")
        bottone(riga, "Webcam", self.webcam, primario=False, width=90, height=28).pack(side="right")
        bottone(riga, "Aggiungi foto…", self.aggiungi_foto, primario=False, width=130, height=28).pack(side="right", padx=6)
        self.foto_f = ctk.CTkScrollableFrame(fr, fg_color="transparent", orientation="horizontal", height=118)
        self.foto_f.pack(fill="x", pady=(6, 0))
        self._mostra_foto()
        return v

    def _mostra_foto(self):
        svuota(self.foto_f)
        if not self.scheda["foto"]:
            etichetta(self.foto_f, "Nessuna foto: aggiungile dal PC o scattale con la webcam.", DIM, 12).pack(side="left")
        for n in self.scheda["foto"]:
            p = riparazioni.percorso_foto(self.scheda, n)
            try:
                with Image.open(p) as im:
                    im = ImageOps.exif_transpose(im).convert("RGB")
                    im.thumbnail((200, 104))
                ci = ctk.CTkImage(light_image=im, dark_image=im, size=im.size)
            except Exception:
                continue
            l = ctk.CTkLabel(self.foto_f, image=ci, text="", cursor="hand2")
            l._ci = ci
            l.pack(side="left", padx=3)
            l.bind("<Button-1>", lambda e, p=p: apri(p))

    def aggiungi_foto(self):
        percorsi = filedialog.askopenfilenames(title="Foto dei danni", filetypes=[
            ("Immagini", "*.jpg *.jpeg *.png *.heic *.webp *.bmp"), ("Tutti i file", "*.*")])
        for p in percorsi:
            riparazioni.aggiungi_foto(self.scheda, p)
        if percorsi:
            self.salva_ora()
            self._mostra_foto()

    def webcam(self):
        def scatta(im):
            riparazioni.salva_foto_pil(self.scheda, im)
            self.salva_ora()
            self._mostra_foto()
        FinestraWebcam(self, scatta)

    def leggi_telefono(self):
        def con(d):
            self.b_leggi.configure(state="disabled", text="Leggo…")

            def fatto(dati):
                riparazioni.riempi_da_diagnosi(self.scheda, dati)
                for k, var in self.vars.items():
                    val = self.scheda["dispositivo"].get(k)
                    var.set("" if val is None else str(val))
                self.salva_ora()
                self.aggiorna_elenco()
                self.b_leggi.configure(state="normal", text="📲  Leggi dal telefono collegato")
                manca = "" if self.scheda["dispositivo"].get("imei") else \
                    "  ·  IMEI non leggibile via cavo: premi «Mostra IMEI sul telefono» e copialo."
                self.app.stato("Dati letti dal telefono." + manca)

            def errore(m):
                self.b_leggi.configure(state="normal", text="📲  Leggi dal telefono collegato")
                self.app.stato(f"Lettura non riuscita: {m}")
            in_thread(self, lambda: leggi_tutto(d, self.app.stato), fatto, errore)
        if self.telefono:
            con(self.telefono)
        else:
            self.cerca_telefono(poi=con)

    def mostra_imei(self):
        d = self.telefono
        if not d:
            return self.cerca_telefono(poi=lambda _: self.mostra_imei())
        if d["tipo"] != "android":
            return messagebox.showinfo(APP, "Sull'iPhone l'IMEI si legge in automatico con «Leggi dal telefono».")
        in_thread(self, lambda: test_tel.mostra_imei(d["seriale"]),
                  lambda _: self.app.stato("IMEI mostrato sullo schermo del telefono: copialo nel campo IMEI."))

    # ---------------------------------------------------------------- riparazione
    def _vista_riparazione(self):
        v = ctk.CTkScrollableFrame(self.contenuto, fg_color="transparent", scrollbar_button_color=LINE2)
        v.grid_columnconfigure((0, 1), weight=1)
        f = card(v, corner_radius=12)
        f.grid(row=0, column=0, sticky="nsew", padx=(0, 6), pady=(0, 8))
        sezione(f, "Lavori eseguiti (vanno nel report)").pack(anchor="w", padx=14, pady=(10, 4))
        self._testo(f, "lavori", 120).pack(fill="x", padx=14)
        sezione(f, "Note interne (non vanno nel report)").pack(anchor="w", padx=14, pady=(10, 4))
        self._testo(f, "note", 80).pack(fill="x", padx=14, pady=(0, 12))

        f = card(v, corner_radius=12)
        f.grid(row=0, column=1, sticky="nsew", padx=(6, 0), pady=(0, 8))
        sezione(f, "Backup dei dati del cliente").pack(anchor="w", padx=14, pady=(10, 4))
        etichetta(f, "Prima di mettere le mani sul telefono salva foto, video, documenti, WhatsApp e contatti "
                     "nella cartella della scheda. Dopo la riparazione li rimetti sul telefono.", DIM, 12,
                  wraplength=420, justify="left").pack(anchor="w", padx=14)
        r = ctk.CTkFrame(f, fg_color="transparent")
        r.pack(fill="x", padx=14, pady=8)
        self.b_bak = bottone(r, "⬇  Backup prima della riparazione", self.backup_prima, width=250)
        self.b_bak.pack(side="left")
        self.b_rip = bottone(r, "⬆  Rimetti sul telefono", self.ripristina, primario=False, width=180)
        self.b_rip.pack(side="left", padx=6)
        self.l_bak = etichetta(f, "", DIM, 12, wraplength=420, justify="left")
        self.l_bak.pack(anchor="w", padx=14, pady=(0, 12))
        self._stato_backup()

        f = card(v, corner_radius=12)
        f.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(0, 8))
        riga = ctk.CTkFrame(f, fg_color="transparent")
        riga.pack(fill="x", padx=14, pady=(10, 4))
        sezione(riga, "Guide di riparazione iFixit").pack(side="left")
        d = self.scheda["dispositivo"]
        self.q_ifixit = ctk.StringVar(value=f"{d.get('marca', '')} {d.get('modello', '')}".strip())
        bottone(riga, "Apri su iFixit", lambda: webbrowser.open(ifixit.url_ricerca(self.q_ifixit.get())),
                primario=False, width=120, height=30).pack(side="right")
        bottone(riga, "Cerca guide", self.cerca_guide, width=110, height=30).pack(side="right", padx=6)
        campo(riga, textvariable=self.q_ifixit, width=260, height=30).pack(side="right")
        self.guide = ctk.CTkFrame(f, fg_color="transparent")
        self.guide.pack(fill="x", padx=14, pady=(0, 12))
        etichetta(self.guide, "Premi «Cerca guide»: trovo le guide passo passo per questo modello (cambio schermo, "
                              "batteria, connettore…).", DIM, 12).pack(anchor="w")
        return v

    def _cartella_backup(self):
        return os.path.join(riparazioni.cartella(self.scheda["numero"]), "Backup")

    def _stato_backup(self):
        c = self._cartella_backup()
        if os.path.isdir(c) and any(os.scandir(c)):
            self.l_bak.configure(text=f"Backup presente in: {c}")
        else:
            self.l_bak.configure(text="Nessun backup per questa scheda.")

    def backup_prima(self):
        def con(d):
            self.b_bak.configure(state="disabled", text="Backup in corso…")
            base = self._cartella_backup()
            modello = self.scheda["dispositivo"].get("modello") or d.get("modello") or "Telefono"

            def avanz(nome, i, n):
                self.after(0, lambda: self.l_bak.configure(text=f"{nome}: {i:.0f} di {n:.0f}"))

            def lavoro():
                if d["tipo"] == "android":
                    return backup.backup_android(d["seriale"], base, modello,
                                                 ["foto", "video", "documenti", "whatsapp", "rubrica"],
                                                 log=self.app.stato, avanzamento=avanz)
                return backup.backup_iphone(d["seriale"], base, modello, log=self.app.stato, avanzamento=avanz)

            def fine(_=None):
                self.b_bak.configure(state="normal", text="⬇  Backup prima della riparazione")
                self._stato_backup()
            in_thread(self, lavoro, lambda r: (fine(), self.app.notifica("Backup completato", r.get("cartella", ""))),
                      lambda m: (fine(), self.app.stato(f"Backup non riuscito: {m}")))
        self._con_telefono(con)

    def ripristina(self):
        base = self._cartella_backup()
        sotto = [os.path.join(base, n) for n in os.listdir(base)] if os.path.isdir(base) else []
        sotto = [p for p in sotto if os.path.isdir(p)]
        if not sotto:
            return messagebox.showinfo(APP, "Per questa scheda non c'è ancora un backup.")
        cartella = max(sotto, key=os.path.getmtime)

        def con(d):
            if not messagebox.askyesno(APP, f"Rimetto sul telefono i dati salvati in:\n{cartella}\n\n"
                                            + ("Copio solo i file che mancano, non cancello niente." if d["tipo"] == "android"
                                               else "L'iPhone verrà ripristinato dal backup e si riavvierà.")
                                            + "\n\nProcedo?"):
                return
            self.b_rip.configure(state="disabled", text="Ripristino…")

            def lavoro():
                if d["tipo"] == "android":
                    return backup.ripristina_android(d["seriale"], cartella, log=self.app.stato)
                return backup.ripristina_iphone(d["seriale"], cartella, log=self.app.stato)
            fine = lambda: self.b_rip.configure(state="normal", text="⬆  Rimetti sul telefono")  # noqa: E731
            in_thread(self, lavoro, lambda _: fine(), lambda m: (fine(), self.app.stato(f"Ripristino non riuscito: {m}")))
        self._con_telefono(con)

    def _con_telefono(self, fn):
        if self.telefono:
            fn(self.telefono)
        else:
            self.cerca_telefono(poi=fn)

    def cerca_guide(self):
        q = self.q_ifixit.get().strip()
        if not q:
            return
        svuota(self.guide)
        etichetta(self.guide, "Cerco…", DIM, 12).pack(anchor="w")

        def fatto(guide):
            svuota(self.guide)
            if not guide:
                etichetta(self.guide, "Nessuna guida trovata: prova a scrivere il modello in modo più semplice "
                                      "(es. «Galaxy S21» o «iPhone 12»).", DIM, 12).pack(anchor="w")
                return
            for g in guide[:20]:
                r = ctk.CTkFrame(self.guide, fg_color="transparent")
                r.pack(fill="x", pady=1)
                b = ctk.CTkButton(r, text=g["titolo"], anchor="w", height=28, fg_color="transparent", hover_color=CARD2,
                                  text_color=PRIM, font=font(12), command=lambda u=g["url"]: webbrowser.open(u))
                b.pack(side="left", fill="x", expand=True)
                info = "  ·  ".join(x for x in (g.get("difficolta"), g.get("tempo")) if x)
                if info:
                    etichetta(r, info, DIM, 11).pack(side="right")

        def errore(m):
            svuota(self.guide)
            etichetta(self.guide, f"iFixit non risponde ({m}). Usa «Apri su iFixit».", DIM, 12).pack(anchor="w")
        in_thread(self, lambda: ifixit.cerca_guide(q), fatto, errore)


# =========================================================================== controllo dell'usato
class PaginaUsato(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.telefono, self.dati, self.controlli = None, None, []
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)
        testa = intestazione(self, "Controllo usato", "Prima di comprare o vendere un telefono: blocchi account, "
                             "sistema originale, batteria, ricambi. Poi cancellazione dati con certificato.")
        testa.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        barra = card(self, corner_radius=12)
        barra.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        self.l_tel = etichetta(barra, "Collega il telefono e premi «Controlla».", DIM, 12, anchor="w")
        self.l_tel.pack(side="left", padx=14, pady=8)
        self.b_ok = bottone(barra, "🔍  Controlla", self.controlla, width=140, height=32)
        self.b_ok.pack(side="right", padx=10, pady=8)
        self.b_rep = bottone(barra, "📄  Report per l'annuncio", self.report, primario=False, width=200, height=32,
                             state="disabled")
        self.b_rep.pack(side="right", padx=4)
        self.area = ctk.CTkScrollableFrame(self, fg_color="transparent", scrollbar_button_color=LINE2)
        self.area.grid(row=2, column=0, sticky="nsew")
        self.area.grid_columnconfigure(0, weight=1)
        vuoto(self.area, "🔍", "Controlla un telefono usato",
              "Funziona con Android (Debug USB attivo) e iPhone (app Apple Devices installata).").grid(row=0, column=0,
                                                                                                       pady=60)

    def controlla(self):
        self.b_ok.configure(state="disabled", text="Controllo…")
        svuota(self.area)
        vuoto(self.area, "🔍", "Controllo in corso…", "Pochi secondi.").grid(row=0, column=0, pady=60)

        def lavoro():
            d = trova_telefono(self.app)
            dati = leggi_tutto(d, self.app.stato)
            c = usato.controlli_android(d["seriale"]) if d["tipo"] == "android" else usato.controlli_ios(d["seriale"])
            return d, dati, c

        def fatto(r):
            self.telefono, self.dati, self.controlli = r
            self.b_ok.configure(state="normal", text="🔍  Controlla")
            self.b_rep.configure(state="normal")
            self._mostra()

        def errore(m):
            self.b_ok.configure(state="normal", text="🔍  Controlla")
            svuota(self.area)
            vuoto(self.area, "⚠", "Controllo non riuscito", m).grid(row=0, column=0, pady=60)
        in_thread(self, lavoro, fatto, errore)

    def _mostra(self):
        svuota(self.area)
        d, dati = self.telefono, self.dati
        self.l_tel.configure(text=f"Telefono: {nome_tel(d)}", text_color=TXT)
        f = card(self.area, corner_radius=12)
        f.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        etichetta(f, f"{dati.get('marca', '')} {dati.get('modello', '')}", TXT, 18, True).pack(anchor="w", padx=14,
                                                                                                pady=(10, 0))
        b = dati.get("batteria") or {}
        info = [dati.get("sistema"), f"IMEI {dati['imei']}" if dati.get("imei") else "IMEI: usa *#06# sul telefono",
                f"seriale {dati['seriale']}" if dati.get("seriale") else None,
                f"batteria {b['capacita_pct']}%" if b.get("capacita_pct") else None,
                f"{b['cicli']} cicli" if b.get("cicli") is not None else None]
        etichetta(f, "   ·   ".join(x for x in info if x), DIM, 12).pack(anchor="w", padx=14, pady=(0, 10))
        r = 1
        controlli = list(self.controlli)
        voto, c_diag = diagnosi.valuta(dati)
        controlli += [x for x in c_diag if x[0].lower().startswith("batteria")]
        for titolo, valore, esito, cons in controlli:
            w, _ = riga_esito(self.area, COL_ESITO.get(esito, DIM), f"{titolo}:  {valore}", cons, wrap=900)
            w.grid(row=r, column=0, sticky="ew", pady=2)
            r += 1
        for nota in usato.indizi_batteria(b):
            w, _ = riga_esito(self.area, WARN, "Batteria", nota, wrap=900)
            w.grid(row=r, column=0, sticky="ew", pady=2)
            r += 1
        self.controlli_tutti = controlli
        self._cancellazione(r)

    def _cancellazione(self, r):
        tipo = "Android" if self.telefono["tipo"] == "android" else "iPhone"
        f = card(self.area, corner_radius=12)
        f.grid(row=r, column=0, sticky="ew", pady=(12, 8))
        sezione(f, "Cancellazione sicura dei dati con certificato").pack(anchor="w", padx=14, pady=(10, 2))
        etichetta(f, "Fai questi passi sul telefono e spuntali. Il ripristino si avvia dal telefono stesso: "
                     "dal PC non si può fare senza rischi.", DIM, 12, wraplength=900, justify="left"
                  ).pack(anchor="w", padx=14, pady=(0, 6))
        self.passi = []
        for p in usato.PASSI_CANCELLAZIONE[tipo]:
            v = ctk.BooleanVar()
            casella(f, p, v, command=self._aggiorna_cert).pack(anchor="w", padx=14, pady=2)
            self.passi.append((p, v))
        riga = ctk.CTkFrame(f, fg_color="transparent")
        riga.pack(fill="x", padx=14, pady=(8, 12))
        etichetta(riga, "Tecnico", DIM, 12).pack(side="left")
        self.tecnico = ctk.StringVar(value=impostazioni.carica().get("tecnico", ""))
        campo(riga, textvariable=self.tecnico, width=220, height=30).pack(side="left", padx=8)
        self.b_cert = bottone(riga, "📄  Crea certificato", self.certificato, width=170, height=30, state="disabled")
        self.b_cert.pack(side="right")

    def _aggiorna_cert(self):
        self.b_cert.configure(state="normal" if all(v.get() for _, v in self.passi) else "disabled")

    def report(self):
        if not self.dati:
            return
        cart = os.path.join(os.path.expanduser("~"), "Documents", "DeviceDesk", "Usato")
        dati = dict(self.dati)
        sp = dati.get("spazio")
        if sp:
            dati["spazio_testo"] = f"{diagnosi.gb(sp[0])} totali"
        nome = f"Controllo_{dati.get('modello', 'telefono')}_{dt.datetime.now():%Y%m%d_%H%M}"
        in_thread(self, lambda: report_rip.salva(report_rip.usato_html(dati, self.controlli_tutti, dati,
                                                                       usato.indizi_batteria(dati.get("batteria") or {})),
                                                 cart, nome),
                  lambda p: (apri(p), self.app.stato(f"Report salvato: {p}")),
                  lambda m: self.app.stato(f"Report non riuscito: {m}"))

    def certificato(self):
        blocchi = [c for c in self.controlli if c[2] == diagnosi.PROBLEMA]
        if blocchi and not messagebox.askyesno(APP, "Al controllo risultava ancora un blocco:\n"
                                                    + "\n".join(f"• {t}: {v}" for t, v, *_ in blocchi)
                                                    + "\n\nL'hai rimosso prima del ripristino?"):
            return
        impostazioni.imposta("tecnico", self.tecnico.get().strip())
        tipo = "Android" if self.telefono["tipo"] == "android" else "iPhone"
        metodo = "ripristino dati di fabbrica dal telefono (cancellazione crittografica)" if tipo == "Android" else \
            "«Inizializza contenuto e impostazioni» (cancellazione crittografica)"
        cart = os.path.join(os.path.expanduser("~"), "Documents", "DeviceDesk", "Usato")
        nome = f"Certificato_cancellazione_{self.dati.get('modello', 'telefono')}_{dt.datetime.now():%Y%m%d_%H%M}"
        pagina = report_rip.certificato_html(self.dati, self.controlli, self.tecnico.get().strip(), metodo,
                                             [p for p, _ in self.passi])
        in_thread(self, lambda: report_rip.salva(pagina, cart, nome),
                  lambda p: (apri(p), self.app.stato(f"Certificato salvato: {p}")),
                  lambda m: self.app.stato(f"Certificato non riuscito: {m}"))


# =========================================================================== diagnosi avanzata (pagina Telefoni)
class VistaAvanzata(ctk.CTkFrame):
    def __init__(self, master, pagina):
        super().__init__(master, fg_color="transparent")
        self.pagina, self.app = pagina, pagina.app
        self.misura = False
        self.serie = []
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        etichetta(self, "Diagnosi avanzata", TXT, 18, True, anchor="w").grid(row=0, column=0, sticky="ew", pady=(0, 8))
        self.area = ctk.CTkScrollableFrame(self, fg_color="transparent", scrollbar_button_color=LINE2)
        self.area.grid(row=1, column=0, sticky="nsew")
        self.area.grid_columnconfigure(0, weight=1)

    def mostra(self):
        self.misura = False
        svuota(self.area)
        d = self.pagina.dispositivo
        if not d:
            return vuoto(self.area, "🔬", "Scegli un telefono", "Collegalo e premi «Cerca telefoni».").grid(pady=60)
        self._batteria(d)
        self._corrente(d)
        if d["tipo"] == "ios":
            self._panic(d)

    def _batteria(self, d):
        f = card(self.area, corner_radius=12)
        f.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        sezione(f, "Batteria").pack(anchor="w", padx=14, pady=(10, 2))
        l = etichetta(f, "Leggo…", DIM, 12, wraplength=900, justify="left")
        l.pack(anchor="w", padx=14, pady=(0, 10))

        def fatto(dati):
            b = dati.get("batteria") or {}
            parti = []
            if b.get("capacita_pct"):
                parti.append(f"capacità {b['capacita_pct']}% dell'originale")
            if b.get("cicli") is not None:
                parti.append(f"{b['cicli']} cicli")
            if b.get("temperatura"):
                parti.append(f"{b['temperatura']:.1f} °C")
            if b.get("tensione"):
                parti.append(f"{b['tensione']:.2f} V")
            if b.get("stato_salute"):
                parti.append(f"salute: {b['stato_salute']}")
            testo = "   ·   ".join(parti) or "Il telefono non mostra i dati della batteria."
            note = usato.indizi_batteria(b)
            if b.get("capacita_pct") and b["capacita_pct"] < 80:
                note.insert(0, "Sotto l'80%: batteria da sostituire (si spegne prima, rallenta).")
            l.configure(text=testo + ("\n" + "\n".join("• " + n for n in note) if note else ""),
                        text_color=TXT)
        mod = android if d["tipo"] == "android" else ios

        def lavoro():
            dati = mod.diagnostica(d["seriale"], log=lambda *_: None)
            if d["tipo"] == "android":
                try:
                    test_tel.salva_dati_batteria(d["seriale"])   # per migliorare la lettura sui modelli nuovi
                except Exception:
                    logging.exception("dati batteria")
            return dati
        in_thread(self, lavoro, fatto,
                  lambda m: l.configure(text=f"Non leggibile: {m}"))

    # ---------------------------------------------------------------- Android: corrente di ricarica
    def _corrente(self, d):
        f = card(self.area, corner_radius=12)
        f.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        riga = ctk.CTkFrame(f, fg_color="transparent")
        riga.pack(fill="x", padx=14, pady=(10, 2))
        sezione(riga, "Corrente di ricarica in tempo reale").pack(side="left")
        self.b_mis = bottone(riga, "▶  Misura", lambda: self._misura(d), width=110, height=30)
        self.b_mis.pack(side="right")
        etichetta(f, "Collega il caricatore e guarda quanta corrente entra. Prova cavi e caricatori diversi: "
                     "se resta bassa con tutti, il problema è il connettore del telefono.", DIM, 12, wraplength=900,
                  justify="left").pack(anchor="w", padx=14)
        self.l_ma = etichetta(f, "– mA", TXT, 30, True)
        self.l_ma.pack(anchor="w", padx=14, pady=(8, 0))
        self.l_giud = etichetta(f, "", DIM, 13, wraplength=900, justify="left")
        self.l_giud.pack(anchor="w", padx=14)
        self.grafico = Grafico(f, altezza=170, massimo=3000, unita="mA")
        self.grafico.pack(fill="x", padx=14, pady=(8, 12))

    def _misura(self, d):
        self.misura = not self.misura
        self.b_mis.configure(text="■  Ferma" if self.misura else "▶  Misura")
        if not self.misura:
            return
        self.serie = []

        def ciclo():
            import time
            while self.misura and self.winfo_exists():
                try:
                    c = test_tel.corrente(d["seriale"]) if d["tipo"] == "android" else \
                        test_tel.corrente_ios(d["seriale"])
                except Exception as exc:
                    self.after(0, lambda m=str(exc): self.l_giud.configure(text=f"Lettura non riuscita: {m}"))
                    break
                self.after(0, lambda c=c: self._mostra_corrente(c))
                time.sleep(1)
        threading.Thread(target=ciclo, daemon=True).start()

    def _mostra_corrente(self, c):
        if not self.winfo_exists():
            return
        ma = c.get("ma")
        self.l_ma.configure(text="non disponibile" if ma is None else f"{ma:+.0f} mA",
                            text_color=DIM if ma is None else ACC if ma > 500 else WARN if ma > 0 else BAD)
        extra = []
        if c.get("volt"):
            extra.append(f"{c['volt']:.2f} V")
        if c.get("fonti"):
            extra.append("da " + ", ".join(c["fonti"]))
        if c.get("corrente_max_ma"):
            extra.append(f"il caricatore offre fino a {c['corrente_max_ma']:.0f} mA")
        if c.get("watt"):
            extra.append(f"caricatore da {c['watt']} W")
        self.l_giud.configure(text=test_tel.giudizio_corrente(ma, c.get("fonti")) +
                              ("   ·   " + "   ·   ".join(extra) if extra else ""))
        if ma is not None:
            self.serie.append(max(0, ma))
            self.grafico.imposta({"Corrente": (PRIM, self.serie[-150:])},
                                 massimo=max(1000, (max(self.serie) // 500 + 1) * 500))

    # ---------------------------------------------------------------- iPhone: riavvii improvvisi
    def _panic(self, d):
        f = card(self.area, corner_radius=12)
        f.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        riga = ctk.CTkFrame(f, fg_color="transparent")
        riga.pack(fill="x", padx=14, pady=(10, 2))
        sezione(riga, "Riavvii improvvisi (panic log)").pack(side="left")
        self.b_panic = bottone(riga, "Leggi i log", lambda: self._leggi_panic(d), width=120, height=30)
        self.b_panic.pack(side="right")
        etichetta(f, "Se l'iPhone si riavvia da solo, ogni riavvio lascia un log con il motivo. Spesso indica il "
                     "sensore che non risponde, e quindi la flat o il componente da controllare.", DIM, 12,
                  wraplength=900, justify="left").pack(anchor="w", padx=14, pady=(0, 10))
        self.panic_f = ctk.CTkFrame(self.area, fg_color="transparent")
        self.panic_f.grid(row=3, column=0, sticky="ew")
        self.panic_f.grid_columnconfigure(0, weight=1)

    def _leggi_panic(self, d):
        self.b_panic.configure(state="disabled", text="Leggo…")
        cart = os.path.join(os.path.expanduser("~"), "Documents", "DeviceDesk", "Log iPhone",
                            dt.datetime.now().strftime("%Y%m%d_%H%M"))

        def fatto(voci):
            self.b_panic.configure(state="normal", text="Leggi i log")
            svuota(self.panic_f)
            if not voci:
                w, _ = riga_esito(self.panic_f, ACC, "Nessun riavvio improvviso registrato",
                                  "L'iPhone non ha salvato log di panic: i riavvii, se ci sono, non sono causati "
                                  "da un componente che non risponde.", wrap=900)
                w.grid(row=0, column=0, sticky="ew")
                return
            r = 0
            for comp, volte in panic.riepilogo(voci):
                w, _ = riga_esito(self.panic_f, BAD, f"Probabile causa: {comp}",
                                  f"Indicato in {volte} log su {len(voci)}.", wrap=900)
                w.grid(row=r, column=0, sticky="ew", pady=2)
                r += 1
            sezione(self.panic_f, f"{len(voci)} log").grid(row=r, column=0, sticky="w", pady=(10, 2))
            r += 1
            for v in voci[:15]:
                quando = v["data"].strftime("%d/%m/%Y %H:%M") if v["data"] else v["nome"]
                if v["indizi"]:
                    i = v["indizi"][0]
                    w, _ = riga_esito(self.panic_f, WARN, f"{quando}  ·  {i['componente']}",
                                      f"{i['spiegazione']}\n{i['riga']}", wrap=900)
                else:
                    w, _ = riga_esito(self.panic_f, DIM, f"{quando}  ·  causa non riconosciuta",
                                      v["testo"].strip().splitlines()[0][:160] if v["testo"].strip() else "",
                                      wrap=900)
                w.grid(row=r, column=0, sticky="ew", pady=2)
                r += 1
            bottone(self.panic_f, "Apri la cartella dei log", lambda: apri(cart), primario=False, width=200
                    ).grid(row=r, column=0, sticky="w", pady=8)

        def errore(m):
            self.b_panic.configure(state="normal", text="Leggi i log")
            self.app.stato(f"Log non letti: {m}")
        in_thread(self, lambda: panic.leggi_panic(d["seriale"], self.app.stato, cart), fatto, errore)


# =========================================================================== stress test del PC
class VistaStress(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.prova = None
        self.ram = None
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)
        f = card(self, corner_radius=12)
        f.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        etichetta(f, "Mette il PC sotto sforzo e guarda come reagisce: temperature, cali di prestazioni, errori della "
                     "RAM. Utile dopo una pulizia o per trovare spegnimenti improvvisi.", DIM, 12, wraplength=900,
                  justify="left").pack(anchor="w", padx=14, pady=(10, 6))
        riga = ctk.CTkFrame(f, fg_color="transparent")
        riga.pack(fill="x", padx=14, pady=(0, 10))
        etichetta(riga, "Durata", DIM, 12).pack(side="left")
        self.durata = schede(riga, ["1 min", "3 min", "5 min", "10 min"], None, height=28)
        self.durata.pack(side="left", padx=(6, 16))
        self.durata.set("3 min")
        self.v_cpu, self.v_gpu, self.v_ram = ctk.BooleanVar(value=True), ctk.BooleanVar(value=True), ctk.BooleanVar(value=True)
        for t, v in (("Processore", self.v_cpu), ("Scheda video", self.v_gpu), ("RAM", self.v_ram)):
            casella(riga, t, v).pack(side="left", padx=6)
        self.b_vai = bottone(riga, "▶  Avvia", self.avvia, width=110, height=30)
        self.b_vai.pack(side="right")
        bottone(riga, "Diagnostica memoria Windows (al riavvio)", stress.apri_diagnostica_memoria, primario=False,
                width=290, height=30).pack(side="right", padx=6)
        self.l = etichetta(self, "", DIM, 12, anchor="w")
        self.l.grid(row=1, column=0, sticky="ew")
        self.grafico = Grafico(self, altezza=190, massimo=100, unita="°C")
        self.grafico.grid(row=2, column=0, sticky="ew", pady=6)
        self.esiti = ctk.CTkScrollableFrame(self, fg_color="transparent", scrollbar_button_color=LINE2)
        self.esiti.grid(row=3, column=0, sticky="nsew")
        self.esiti.grid_columnconfigure(0, weight=1)

    def avvia(self, secondi=None):
        if self.prova and not self.prova.finita:
            self.prova.ferma()
            return
        secondi = secondi or int(self.durata.get().split()[0]) * 60
        svuota(self.esiti)
        self.ram = None
        self.prova = stress.Prova(secondi, cpu=self.v_cpu.get(), gpu=self.v_gpu.get())
        self.prova.avvia()
        self.b_vai.configure(text="■  Ferma")
        self._aggiorna()

    def _aggiorna(self):
        p = self.prova
        if not self.winfo_exists() or p is None:
            return
        c = p.campioni
        if c:
            u = c[-1]
            parti = [f"{u['t']:.0f} s di {p.secondi}", f"processore {u['cpu']:.0f}%"]
            if u.get("sistema_temp") is not None:
                parti.append(f"sistema {u['sistema_temp']:.0f} °C")
            if u.get("gpu_temp") is not None:
                parti.append(f"scheda video {u['gpu_temp']:.0f} °C")
            if u.get("cpu_mhz"):
                parti.append(f"{u['cpu_mhz']:.0f} MHz")
            self.l.configure(text="   ·   ".join(parti))
            serie = {"Processore %": (PRIM, [x["cpu"] for x in c])}
            if any(x.get("sistema_temp") is not None for x in c):
                serie["Sistema °C"] = (WARN, [x.get("sistema_temp") for x in c])
            if any(x.get("gpu_temp") is not None for x in c):
                serie["Scheda video °C"] = (BAD, [x.get("gpu_temp") for x in c])
            self.grafico.imposta(serie, massimo=100)
        if p.finita:
            if self.v_ram.get() and self.ram is None:
                self.l.configure(text="Provo la RAM…")
                self.ram = "in corso"

                def avanz(i, n):
                    self.after(0, lambda: self.l.configure(text=f"Provo la RAM: passaggio {i} di {n}…"))
                in_thread(self, lambda: stress.prova_ram(avanzamento=avanz), self._fine,
                          lambda m: self._fine(None))
            elif not self.v_ram.get():
                self._fine(None)
            return
        self.after(1000, self._aggiorna)

    def _fine(self, ram):
        self.ram = ram
        self.b_vai.configure(text="▶  Avvia")
        righe, controlli = stress.valuta(self.prova.campioni, self.prova.esito, ram)
        self.risultati = (righe, controlli)
        svuota(self.esiti)
        r = 0
        for titolo, valore, esito, cons in controlli:
            w, _ = riga_esito(self.esiti, COL_ESITO.get(esito, DIM), f"{titolo}:  {valore}", cons, wrap=900)
            w.grid(row=r, column=0, sticky="ew", pady=2)
            r += 1
        f = card(self.esiti, corner_radius=12)
        f.grid(row=r, column=0, sticky="ew", pady=(8, 0))
        for k, v in righe:
            riga = ctk.CTkFrame(f, fg_color="transparent")
            riga.pack(fill="x", padx=14, pady=2)
            etichetta(riga, k, DIM, 12).pack(side="left")
            etichetta(riga, v, TXT, 12, True).pack(side="right")
        bottone(self.esiti, "📄  Report PDF", self.report, width=150).grid(row=r + 1, column=0, sticky="w", pady=8)
        self.l.configure(text="Prova finita.")
        self.app.notifica("Stress test finito", f"{sum(1 for c in controlli if c[2] != diagnosi.OK)} cose da controllare")

    def report(self):
        import platform

        import psutil
        info = [("Nome", platform.node()), ("Sistema", f"{platform.system()} {platform.release()}"),
                ("Processore", platform.processor()), ("Core", psutil.cpu_count()),
                ("RAM", diagnosi.gb(psutil.virtual_memory().total))]
        righe, controlli = self.risultati
        cart = os.path.join(os.path.expanduser("~"), "Documents", "DeviceDesk", "Report PC")
        nome = f"Stress_test_{platform.node()}_{dt.datetime.now():%Y%m%d_%H%M}"
        in_thread(self, lambda: report_rip.salva(report_rip.pc_html(info, righe, controlli), cart, nome),
                  lambda p: (apri(p), self.app.stato(f"Report salvato: {p}")),
                  lambda m: self.app.stato(f"Report non riuscito: {m}"))
