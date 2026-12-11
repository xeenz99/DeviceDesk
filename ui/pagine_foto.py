"""Pagine «Cerca e persone» (ricerca per contenuto con l'IA, raggruppamento per volti) e «Converti»."""

import logging
import os
import shutil
import threading
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image

from core import converti, diagnosi, revisione, ricerca, soggetti, strumenti, volti
from ui import tema
from ui.miniature import Miniature
from ui.tema import (ACC, BAD, CARD2, DIM, PRIM, TXT, WARN, barra, bottone, campo, card, casella, etichetta, font,
                     menu, pillola, schede, sezione, vuoto)

APP = "DeviceDesk"


def svuota(w):
    for c in w.winfo_children():
        c.destroy()


def apri(p):
    try:
        os.startfile(p)
    except Exception:
        logging.exception("apri file")


def copia_in(percorsi, titolo):
    dest = filedialog.askdirectory(title=titolo)
    if not dest:
        return None
    n = 0
    for p in percorsi:
        nome = os.path.basename(p)
        d = os.path.join(dest, nome)
        i = 1
        while os.path.exists(d):
            base, est = os.path.splitext(nome)
            d = os.path.join(dest, f"{base} ({i}){est}")
            i += 1
        try:
            shutil.copy2(p, d)
            n += 1
        except OSError:
            pass
    return dest, n


class Griglia(ctk.CTkScrollableFrame):
    """Griglia di anteprime cliccabili (apre il file)."""

    def __init__(self, master, mini, lato=132, colonne=6):
        super().__init__(master, fg_color="transparent")
        self.mini, self.lato, self.colonne = mini, lato, colonne
        self.elementi, self.mostrati = [], 0

    def imposta(self, percorsi, vuoto_testo="Nessuna foto"):
        svuota(self)
        self.elementi, self.mostrati = list(percorsi), 0
        if not self.elementi:
            etichetta(self, vuoto_testo, DIM).grid(row=0, column=0, pady=40, padx=20)
            return
        self._altri()

    def _altri(self, n=120):
        fine = min(len(self.elementi), self.mostrati + n)
        for i in range(self.mostrati, fine):
            p = self.elementi[i]
            box = ctk.CTkLabel(self, text="…", width=self.lato, height=self.lato, fg_color=CARD2, corner_radius=10,
                               text_color=DIM, cursor="hand2")
            box.grid(row=i // self.colonne, column=i % self.colonne, padx=4, pady=4)
            box.bind("<Button-1>", lambda e, p=p: apri(p))
            self.mini.carica(p, self.lato, lambda ci, w=box: w.winfo_exists() and w.configure(image=ci, text=""))
        self.mostrati = fine
        for w in self.grid_slaves(row=10_000):
            w.destroy()
        if self.mostrati < len(self.elementi):
            bottone(self, f"Mostra altre ({len(self.elementi) - self.mostrati})", self._altri, primario=False,
                    width=200).grid(row=10_000, column=0, columnspan=self.colonne, pady=10)


# =========================================================================== cerca e persone
class PaginaCerca(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.mini = Miniature(self)
        self.stop = threading.Event()
        self.lavoro = False
        self.gruppi, self.risultati = [], []
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)
        tema.intestazione(self, "Cerca e persone", "Trova le foto scrivendo cosa c'è dentro, oppure raggruppate per "
                          "persona. Tutto avviene sul tuo PC.", "🔎").grid(row=0, column=0, sticky="ew", pady=(0, 14))
        box = card(self)
        box.grid(row=1, column=0, sticky="ew")
        box.grid_columnconfigure(1, weight=1)
        etichetta(box, "Cartella delle foto", DIM).grid(row=0, column=0, sticky="w", padx=16, pady=14)
        self.cartella = ctk.StringVar(value=app.ultima_cartella_foto())
        campo(box, textvariable=self.cartella).grid(row=0, column=1, sticky="ew", pady=14)
        bottone(box, "Scegli…", lambda: self.cartella.set(filedialog.askdirectory() or self.cartella.get()),
                primario=False, width=90).grid(row=0, column=2, padx=16)
        self.tab = schede(self, ["🔎  Cerca per contenuto", "👤  Persone"], self._cambia)
        self.tab.set("🔎  Cerca per contenuto")
        self.tab.grid(row=2, column=0, sticky="w", pady=(14, 10))

        self.v_cerca = ctk.CTkFrame(self, fg_color="transparent")
        self.v_cerca.grid_columnconfigure(0, weight=1)
        self.v_cerca.grid_rowconfigure(2, weight=1)
        r = ctk.CTkFrame(self.v_cerca, fg_color="transparent")
        r.grid(row=0, column=0, sticky="ew")
        self.q = ctk.StringVar()
        e = campo(r, textvariable=self.q, placeholder_text="es. cane in spiaggia, scontrino, torta di compleanno",
                  height=40, font=font(14))
        e.pack(side="left", fill="x", expand=True)
        e.bind("<Return>", lambda _: self.cerca())
        bottone(r, "Cerca", self.cerca, width=100, height=40).pack(side="left", padx=8)
        self.b_prep = bottone(r, "🤖  Prepara la ricerca", self.prepara, primario=False, width=190, height=40)
        self.b_prep.pack(side="left")
        r2 = ctk.CTkFrame(self.v_cerca, fg_color="transparent")
        r2.grid(row=1, column=0, sticky="ew", pady=8)
        self.l_cerca = etichetta(r2, "La prima volta premi «Prepara la ricerca»: l'IA guarda le foto una volta sola "
                                     "(circa 1 secondo a foto) e poi le ricerche sono istantanee.", DIM, 12, anchor="w")
        self.l_cerca.pack(side="left", fill="x", expand=True)
        self.b_copia_ris = bottone(r2, "Copia risultati in…", lambda: self._copia(self.risultati), primario=False,
                                   width=160, state="disabled")
        self.b_copia_ris.pack(side="right")
        self.p_cerca = barra(self.v_cerca, 0)
        self.g_cerca = Griglia(self.v_cerca, self.mini)
        self.g_cerca.grid(row=2, column=0, sticky="nsew")

        self.v_volti = ctk.CTkFrame(self, fg_color="transparent")
        self.v_volti.grid_columnconfigure(0, weight=1)
        self.v_volti.grid_rowconfigure(3, weight=1)
        r = ctk.CTkFrame(self.v_volti, fg_color="transparent")
        r.grid(row=0, column=0, sticky="ew")
        self.b_volti = bottone(r, "👤  Trova le persone", self.trova_volti, width=180)
        self.b_volti.pack(side="left")
        self.l_volti = etichetta(r, "Riconosco i volti e raggruppo le foto della stessa persona. "
                                    "La prima volta scarico due piccoli modelli (40 MB).", DIM, 12, anchor="w")
        self.l_volti.pack(side="left", padx=12)
        self.p_volti = barra(self.v_volti, 0)
        self.persone = ctk.CTkScrollableFrame(self.v_volti, fg_color="transparent", orientation="horizontal", height=168)
        self.persone.grid(row=2, column=0, sticky="ew", pady=(10, 6))
        self.dett = ctk.CTkFrame(self.v_volti, fg_color="transparent")
        self.dett.grid(row=3, column=0, sticky="nsew")
        self.dett.grid_columnconfigure(0, weight=1)
        self.dett.grid_rowconfigure(1, weight=1)
        self.dett_testa = ctk.CTkFrame(self.dett, fg_color="transparent")
        self.dett_testa.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        self.g_volti = Griglia(self.dett, self.mini)
        self.g_volti.grid(row=1, column=0, sticky="nsew")
        self._cambia(self.tab.get())

    def _cambia(self, v):
        self.v_cerca.grid_forget()
        self.v_volti.grid_forget()
        (self.v_volti if "Persone" in v else self.v_cerca).grid(row=3, column=0, sticky="nsew")
        if "Persone" in v and not self.gruppi and os.path.isdir(self.cartella.get()):
            self._mostra_gruppi(solo_cache=True)

    def _foto(self):
        c = self.cartella.get()
        if not c or not os.path.isdir(c):
            messagebox.showinfo(APP, "Scegli prima la cartella delle foto.")
            return None
        self.app.ricorda_cartella_foto(c)
        return ricerca.foto_in(c)

    def _copia(self, percorsi):
        if not percorsi:
            return
        ris = copia_in(percorsi, "In quale cartella copio le foto?")
        if ris:
            self.app.stato(f"Copiate {ris[1]} foto in {ris[0]}")

    # ------------------------------------------------------------ ricerca
    def prepara(self):
        if self.lavoro:
            self.stop.set()
            return
        foto = self._foto()
        if foto is None:
            return
        st = soggetti.stato()
        if st == "spento":
            return messagebox.showinfo(APP, "Per la ricerca serve Ollama (gratuito): scaricalo da ollama.com, "
                                            "installalo e premi di nuovo «Prepara la ricerca».")
        mancanti = ricerca.da_descrivere(foto, ricerca.carica_cache())
        if not mancanti:
            self.l_cerca.configure(text=f"Tutte le {len(foto)} foto sono già pronte per la ricerca.")
            return
        testo = f"L'IA guarderà {len(mancanti)} foto sul tuo PC (circa {max(1, len(mancanti) // 60)} minuti)."
        if st == "manca_modello":
            testo += f"\nPrima scarico il modello «{soggetti.MODELLO}» (circa 3 GB, una volta sola)."
        if not messagebox.askyesno(APP, testo + "\nPuoi interrompere quando vuoi: il lavoro fatto resta salvato.\n\nInizio?"):
            return
        self.lavoro = True
        self.stop.clear()
        self.b_prep.configure(text="■  Interrompi")
        self.p_cerca.grid(row=3, column=0, sticky="ew", pady=(6, 0))

        def avanz(i, n):
            self.after(0, lambda: (self.p_cerca.set(i / n), self.l_cerca.configure(text=f"Guardo le foto: {i} di {n}…")))

        def lavora():
            try:
                if st == "manca_modello":
                    self.app.stato("Scarico il modello IA (circa 3 GB)…")
                    soggetti.scarica_modello()
                ricerca.descrivi_tutte(mancanti, self.app.stato, self.stop, avanz)
                self.after(0, lambda: self.l_cerca.configure(text="Pronto: scrivi cosa cerchi e premi Invio."))
                self.app.notifica("Ricerca foto pronta", f"{len(mancanti)} foto analizzate.")
            except Exception as exc:
                logging.exception("prepara ricerca")
                self.app.stato(f"Errore IA: {exc}")
            finally:
                self.lavoro = False
                self.after(0, lambda: (self.b_prep.configure(text="🤖  Prepara la ricerca"), self.p_cerca.grid_remove()))
        threading.Thread(target=lavora, daemon=True).start()

    def cerca(self):
        if not self.q.get().strip():
            return
        cache = ricerca.carica_cache()
        ris = ricerca.cerca(self.q.get(), cache, self.cartella.get() or None)
        self.risultati = [p for _, p in ris]
        complete = sum(1 for s, _ in ris if s >= 1)
        self.l_cerca.configure(text=f"{len(ris)} foto trovate" + (f" ({complete} con tutte le parole)" if ris else "")
                               + ("" if cache else " · prima premi «Prepara la ricerca»"))
        self.b_copia_ris.configure(state="normal" if ris else "disabled")
        self.g_cerca.imposta(self.risultati, "Nessuna foto corrisponde. Prova con un'altra parola.")

    # ------------------------------------------------------------ persone
    def trova_volti(self):
        if self.lavoro:
            self.stop.set()
            return
        if not volti.disponibile():
            return messagebox.showerror(APP, "Componente per i volti non disponibile in questa installazione.")
        foto = self._foto()
        if foto is None:
            return
        self.lavoro = True
        self.stop.clear()
        self.b_volti.configure(text="■  Interrompi")
        self.p_volti.grid(row=1, column=0, sticky="ew", pady=(8, 0))

        def avanz(i, n):
            self.after(0, lambda: (self.p_volti.set(i / n), self.l_volti.configure(text=f"Cerco i volti: {i} di {n} foto…")))

        def lavora():
            try:
                volti.analizza(foto, self.app.stato, self.stop, avanz)
                self.after(0, self._mostra_gruppi)
                self.app.notifica("Persone trovate", "Le foto sono raggruppate per persona.")
            except Exception as exc:
                logging.exception("volti")
                self.app.stato(f"Errore: {exc}")
            finally:
                self.lavoro = False
                self.after(0, lambda: (self.b_volti.configure(text="👤  Trova le persone"), self.p_volti.grid_remove()))
        threading.Thread(target=lavora, daemon=True).start()

    def _mostra_gruppi(self, solo_cache=False):
        if not volti.disponibile():
            return
        try:
            foto = ricerca.foto_in(self.cartella.get())
            cache = volti.carica_cache()
            if solo_cache and not any(p in cache for p in foto[:200]):
                return
            self.gruppi = [g for g in volti.raggruppa(cache, foto) if len(g["foto"]) >= 2]
        except Exception:
            logging.exception("gruppi volti")
            return
        svuota(self.persone)
        nomi = volti.carica_nomi()
        self.l_volti.configure(text=f"{len(self.gruppi)} persone che compaiono in almeno 2 foto. "
                                    "Clicca una persona per vedere le sue foto.")
        cartella_mini = os.path.join(volti.cartella(), "miniature")
        for i, g in enumerate(self.gruppi[:80]):
            nome = volti.nome_di(g, nomi) or f"Persona {i + 1}"
            g["nome"] = nome
            f = card(self.persone, width=118, height=150)
            f.pack(side="left", padx=4)
            f.pack_propagate(False)
            img = ctk.CTkLabel(f, text="👤", width=84, height=84, corner_radius=42, fg_color=CARD2, font=font(30),
                               cursor="hand2")
            img.pack(pady=(10, 4))
            mini = os.path.join(cartella_mini, g["volti"][0][1])
            if os.path.exists(mini):
                try:
                    im = Image.open(mini)
                    ci = ctk.CTkImage(light_image=im, dark_image=im, size=(84, 84))
                    img.configure(image=ci, text="")
                    img._ci = ci
                except Exception:
                    pass
            etichetta(f, nome, TXT, 12, True).pack()
            etichetta(f, f"{len(g['foto'])} foto", DIM, 11).pack()
            for w in (f, img):
                w.bind("<Button-1>", lambda e, g=g: self._persona(g))
        if self.gruppi:
            self._persona(self.gruppi[0])

    def _persona(self, g):
        svuota(self.dett_testa)
        etichetta(self.dett_testa, g.get("nome", "Persona"), TXT, 16, True).pack(side="left")
        pillola(self.dett_testa, f"{len(g['foto'])} foto").pack(side="left", padx=10)
        bottone(self.dett_testa, "Copia le sue foto in…", lambda: self._copia(sorted(g["foto"])), primario=False,
                width=180).pack(side="right")
        bottone(self.dett_testa, "✎  Dai un nome", lambda: self._rinomina(g), primario=False, width=140).pack(side="right", padx=6)
        self.g_volti.imposta(sorted(g["foto"]))

    def _rinomina(self, g):
        d = ctk.CTkInputDialog(title="Nome", text="Come si chiama questa persona?")
        nome = (d.get_input() or "").strip()
        if nome:
            volti.dai_nome(g, nome)
            self._mostra_gruppi()


# =========================================================================== converti
class PaginaConverti(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.stop = threading.Event()
        self.lavoro = False
        self.heic, self.video = [], []
        self.grid_columnconfigure((0, 1), weight=1, uniform="c")
        self.grid_rowconfigure(3, weight=1)
        tema.intestazione(self, "Converti e comprimi", "Foto HEIC in JPG leggibili ovunque e video compressi "
                          "per liberare spazio, con qualità quasi identica.", "🔁").grid(row=0, column=0, columnspan=2, sticky="ew",
                                                                             pady=(0, 14))
        box = card(self)
        box.grid(row=1, column=0, columnspan=2, sticky="ew")
        box.grid_columnconfigure(1, weight=1)
        etichetta(box, "Cartella", DIM).grid(row=0, column=0, sticky="w", padx=16, pady=(14, 6))
        self.cartella = ctk.StringVar(value=app.ultima_cartella_foto())
        campo(box, textvariable=self.cartella).grid(row=0, column=1, sticky="ew", pady=(14, 6))
        bottone(box, "Scegli…", self._scegli, primario=False, width=90).grid(row=0, column=2, padx=(10, 6), pady=(14, 6))
        bottone(box, "⟳  Conta file", self.conta, width=120).grid(row=0, column=3, padx=(0, 16), pady=(14, 6))
        opz = ctk.CTkFrame(box, fg_color="transparent")
        opz.grid(row=1, column=0, columnspan=4, sticky="w", padx=16, pady=(4, 14))
        etichetta(opz, "I nuovi file:", DIM, 12).pack(side="left")
        self.dove = schede(opz, ["Accanto agli originali", "In un'altra cartella…"], self._dove, height=30)
        self.dove.set("Accanto agli originali")
        self.dove.pack(side="left", padx=8)
        self.uscita = None
        self.cestino = ctk.BooleanVar(value=False)
        casella(opz, "Sposta gli originali nel Cestino dopo la conversione", self.cestino).pack(side="left", padx=16)

        # foto
        self.c_foto = card(self)
        self.c_foto.grid(row=2, column=0, sticky="nsew", padx=(0, 8), pady=(12, 0))
        etichetta(self.c_foto, "📷  Foto HEIC → JPG", TXT, 15, True).pack(anchor="w", padx=16, pady=(14, 2))
        etichetta(self.c_foto, "Le foto dell'iPhone in formato HEIC diventano JPG, leggibili ovunque. "
                               "Data di scatto e dati EXIF restano.", DIM, 12, justify="left", wraplength=420
                  ).pack(anchor="w", padx=16)
        self.l_foto = etichetta(self.c_foto, "Premi «Conta file».", TXT, 13, True)
        self.l_foto.pack(anchor="w", padx=16, pady=(10, 6))
        self.b_foto = bottone(self.c_foto, "Converti in JPG", self.converti_foto, width=170, state="disabled")
        self.b_foto.pack(anchor="w", padx=16, pady=(0, 16))

        # video
        self.c_video = card(self)
        self.c_video.grid(row=2, column=1, sticky="nsew", padx=(8, 0), pady=(12, 0))
        etichetta(self.c_video, "🎬  Comprimi i video", TXT, 15, True).pack(anchor="w", padx=16, pady=(14, 2))
        etichetta(self.c_video, "Riduce i video anche del 50-70%. Tengo il nuovo file solo se è davvero più piccolo; "
                                "data e informazioni restano.", DIM, 12, justify="left", wraplength=420).pack(anchor="w", padx=16)
        r = ctk.CTkFrame(self.c_video, fg_color="transparent")
        r.pack(anchor="w", padx=16, pady=(10, 0))
        self.formato = schede(r, ["Più piccolo (H.265)", "Più compatibile (H.264)"], None, height=30)
        self.formato.set("Più piccolo (H.265)")
        self.formato.pack(side="left")
        self.minimo = ctk.StringVar(value="oltre 50 MB")
        menu(r, ["tutti", "oltre 50 MB", "oltre 200 MB", "oltre 1 GB"], self.minimo, lambda _: self._riassunto(),
             width=130, height=30).pack(side="left", padx=8)
        self.l_video = etichetta(self.c_video, "Premi «Conta file».", TXT, 13, True)
        self.l_video.pack(anchor="w", padx=16, pady=(10, 6))
        self.b_video = bottone(self.c_video, "Comprimi video", self.comprimi, width=170, state="disabled")
        self.b_video.pack(anchor="w", padx=16, pady=(0, 16))

        # avanzamento
        st = card(self)
        st.grid(row=3, column=0, columnspan=2, sticky="nsew", pady=(12, 0))
        st.grid_columnconfigure(0, weight=1)
        st.grid_rowconfigure(3, weight=1)
        self.l_stato = etichetta(st, "Pronto.", TXT, 13, True, anchor="w")
        self.l_stato.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 4))
        self.p_file = barra(st, 0, ACC, altezza=6)
        self.p_file.grid(row=1, column=0, sticky="ew", padx=16)
        self.p_tot = barra(st, 0)
        self.p_tot.grid(row=2, column=0, sticky="ew", padx=16, pady=(6, 0))
        self.b_stop = bottone(st, "■  Ferma", self.stop.set, primario=False, width=90, state="disabled")
        self.b_stop.grid(row=0, column=1, padx=16, pady=(14, 4))
        self.log = ctk.CTkTextbox(st, fg_color=CARD2, corner_radius=10, font=("Consolas", 12), text_color=TXT)
        self.log.grid(row=3, column=0, columnspan=2, sticky="nsew", padx=16, pady=(10, 16))

    def _scegli(self):
        c = filedialog.askdirectory()
        if c:
            self.cartella.set(c)
            self.conta()

    def _dove(self, v):
        if "altra" in v:
            c = filedialog.askdirectory(title="Dove salvo i file convertiti?")
            if c:
                self.uscita = c
                self.dove.configure(values=["Accanto agli originali", f"In: {os.path.basename(c) or c}"])
                self.dove.set(f"In: {os.path.basename(c) or c}")
            else:
                self.dove.set("Accanto agli originali")
                self.uscita = None
        elif v.startswith("Accanto"):
            self.uscita = None

    def scrivi(self, msg):
        def f():
            self.log.insert("end", msg + "\n")
            self.log.see("end")
        self.after(0, f)

    def conta(self):
        c = self.cartella.get()
        if not os.path.isdir(c):
            return messagebox.showinfo(APP, "Scegli una cartella.")
        self.app.ricorda_cartella_foto(c)

        def lavora():
            heic = converti.trova(c, converti.HEIC)
            video = converti.trova(c, converti.VIDEO)
            dim = {}
            for p in video:
                try:
                    dim[p] = os.path.getsize(p)
                except OSError:
                    pass
            self.after(0, lambda: self._contati(heic, video, dim))
        threading.Thread(target=lavora, daemon=True).start()

    def _contati(self, heic, video, dim):
        self.heic, self.tutti_video, self.dim_video = heic, video, dim
        peso = sum(os.path.getsize(p) for p in heic if os.path.exists(p))
        self.l_foto.configure(text=f"{len(heic)} foto HEIC ({diagnosi.gb(peso)})" if heic else "Nessuna foto HEIC qui.")
        self.b_foto.configure(state="normal" if heic and not self.lavoro else "disabled")
        self._riassunto()

    def _riassunto(self):
        if not hasattr(self, "tutti_video"):
            return
        soglia = {"tutti": 0, "oltre 50 MB": 50, "oltre 200 MB": 200, "oltre 1 GB": 1024}[self.minimo.get()] * 1024 * 1024
        self.video = [p for p in self.tutti_video if self.dim_video.get(p, 0) > soglia and "(compresso)" not in p]
        peso = sum(self.dim_video.get(p, 0) for p in self.video)
        self.l_video.configure(text=f"{len(self.video)} video ({diagnosi.gb(peso)})" if self.video else "Nessun video da comprimere.")
        self.b_video.configure(state="normal" if self.video and not self.lavoro else "disabled")

    def _inizio(self, testo):
        self.lavoro = True
        self.stop.clear()
        self.b_foto.configure(state="disabled")
        self.b_video.configure(state="disabled")
        self.b_stop.configure(state="normal")
        self.l_stato.configure(text=testo, text_color=TXT)
        self.p_file.set(0)
        self.p_tot.set(0)

    def _fine(self, testo):
        self.lavoro = False
        self.l_stato.configure(text=testo)
        self.b_stop.configure(state="disabled")
        self.app.notifica("Conversione finita", testo)
        self.conta()

    def converti_foto(self):
        file = list(self.heic)
        if not file:
            return
        sorg, uscita, cestino = self.cartella.get(), self.uscita, self.cestino.get()
        self._inizio(f"Converto {len(file)} foto…")

        def lavora():
            fatti, risparmio, originali = 0, 0, []
            for i, p in enumerate(file, 1):
                if self.stop.is_set():
                    break
                try:
                    out = converti.nome_uscita(p, uscita, ".jpg", sorg)
                    nuovo = converti.heic_in_jpg(p, out)
                    risparmio += os.path.getsize(p) - nuovo
                    fatti += 1
                    originali.append(p)
                except Exception as exc:
                    self.scrivi(f"Saltata {os.path.basename(p)}: {exc}")
                self.after(0, lambda i=i: (self.p_tot.set(i / len(file)),
                                           self.l_stato.configure(text=f"Converto le foto: {i} di {len(file)}")))
            if cestino and originali:
                revisione.nel_cestino(originali)
            testo = f"{fatti} foto convertite in JPG" + (", originali nel Cestino." if cestino and originali else ".")
            self.scrivi(testo)
            self.after(0, lambda: self._fine(testo))
        threading.Thread(target=lavora, daemon=True).start()

    def comprimi(self):
        file = list(self.video)
        if not file:
            return
        if not messagebox.askyesno(APP, f"Comprimo {len(file)} video. Con video lunghi può volerci parecchio "
                                        "(con una scheda NVIDIA va molto più veloce).\n\nInizio?"):
            return
        sorg, uscita, cestino = self.cartella.get(), self.uscita, self.cestino.get()
        formato = "h265" if "265" in self.formato.get() else "h264"
        self._inizio("Preparo FFmpeg…")

        def lavora():
            fatti, risparmio, originali, saltati = 0, 0, [], 0
            try:
                if not strumenti.percorso_ffmpeg():
                    strumenti.scarica_ffmpeg(self.scrivi, lambda f: self.after(0, lambda: self.p_file.set(f)))
                nvenc = converti.ha_nvenc()
                self.scrivi("Uso la scheda NVIDIA per comprimere (veloce)." if nvenc else "Comprimo con il processore.")
                for i, p in enumerate(file, 1):
                    if self.stop.is_set():
                        break
                    self.after(0, lambda i=i, p=p: self.l_stato.configure(
                        text=f"Video {i} di {len(file)}: {os.path.basename(p)}"))
                    try:
                        out = converti.nome_uscita(p, uscita, ".mp4", sorg)
                        prima = os.path.getsize(p)
                        nuovo = converti.comprimi_video(p, out, formato, nvenc,
                                                        lambda f: self.after(0, lambda f=f: self.p_file.set(f)), self.stop)
                        if nuovo is None:
                            if not self.stop.is_set():
                                saltati += 1
                                self.scrivi(f"{os.path.basename(p)}: già compresso bene, lasciato così.")
                        else:
                            fatti += 1
                            risparmio += prima - nuovo
                            originali.append(p)
                            self.scrivi(f"{os.path.basename(p)}: {diagnosi.gb(prima)} → {diagnosi.gb(nuovo)}")
                    except Exception as exc:
                        self.scrivi(f"Saltato {os.path.basename(p)}: {exc}")
                    self.after(0, lambda i=i: self.p_tot.set(i / len(file)))
                if cestino and originali:
                    revisione.nel_cestino(originali)
                testo = (f"{fatti} video compressi, {diagnosi.gb(risparmio)} risparmiati"
                         + (f", {saltati} lasciati com'erano" if saltati else "")
                         + (" (originali nel Cestino)." if cestino and originali else "."))
            except Exception as exc:
                logging.exception("comprimi")
                testo = f"Errore: {exc}"
            self.scrivi(testo)
            self.after(0, lambda: self._fine(testo))
        threading.Thread(target=lavora, daemon=True).start()
