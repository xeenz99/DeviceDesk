"""Sezione «Film e serie»: libreria con episodi mancanti, uscite, consigli."""

import datetime as dt
import logging
import os
import threading
import time
import webbrowser
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image

from core import catalogo, impostazioni, media, sincronizza, tmdb
from ui import tema
from ui.tema import (ACC, BAD, CARD, CARD2, CINEMA, CINEMA_H, CINEMA_SEL, DIM, LINE2, TXT, WARN, bottone, campo, card,
                     etichetta, font, intestazione, pillola, sezione, vuoto)

APP = "DeviceDesk Cinema"


def bottone_c(master, testo, cmd, **kw):
    """Pulsante principale nel colore di Cinema."""
    if kw.get("stile") in (None, "primario") and kw.get("primario", True):
        kw["colori"] = dict(fg_color=CINEMA, hover_color=CINEMA_H)
    return bottone(master, testo, cmd, **kw)


def svuota(w):
    for c in w.winfo_children():
        c.destroy()


def cartella_media():
    c = impostazioni.carica().get("cartella_media") or sincronizza.carica_impostazioni().get("cartella_pc", "")
    return c


def data_it(d):
    return d.strftime("%d/%m/%Y") if d else "data da definire"


def fra_giorni(d):
    if not d:
        return ""
    n = (d - dt.date.today()).days
    return "oggi" if n == 0 else "domani" if n == 1 else f"tra {n} giorni" if n > 1 else \
        "ieri" if n == -1 else f"{-n} giorni fa"


class Archivio:
    """Dati della libreria condivisi dalle pagine (calcolati una volta, aggiornati a richiesta)."""

    def __init__(self, app):
        self.app = app
        self.analisi, self.film, self.quando = None, [], None
        self.in_corso = False
        self.ascoltatori = []
        self.attivita = None   # da Jellyfin: {"visti", "continua", "prossimi"}

    def carica(self, forza=False):
        cartella = cartella_media()
        if self.in_corso or not cartella or not os.path.isdir(cartella):
            for fn in list(self.ascoltatori):
                fn()
            return
        self.in_corso = True
        self.app.stato("Leggo la libreria e controllo le serie online…")

        def avanz(nome, i, n):
            self.app.stato(f"Controllo le serie online: {nome} ({i} di {n})…")

        def lavora():
            self._leggi_jellyfin()
            try:
                self.analisi, self.film = media.analizza_libreria(cartella, avanz, forza)
                self.quando = dt.datetime.now()
                from core import da_vedere
                arrivate = da_vedere.arrivati(self.analisi, self.film)
                if arrivate:
                    nomi = [f"{v['nome']} S{v['stagione']:02d}E{v['episodio']:02d}" if v["tipo"] == "episodio"
                            else v["nome"] for v in arrivate]
                    self.app.after(0, lambda: self.app.notifica(
                        "Arrivati dalla tua lista", ", ".join(nomi[:3]) + (f" e altri {len(nomi) - 3}"
                                                                          if len(nomi) > 3 else "")))
                mancano = sum(s["mancanti"] for s in self.analisi)
                self.app.stato(f"Libreria: {len(self.analisi)} serie, {len(self.film)} film"
                               + (f", {mancano} episodi mancanti." if mancano else "."))
            except Exception as exc:
                logging.exception("libreria")
                self.app.stato(f"Libreria non letta: {exc}")
            finally:
                self.in_corso = False
                for fn in list(self.ascoltatori):
                    self.app.after(0, fn)
            controlla_pulizia(self.app)
        threading.Thread(target=lavora, daemon=True).start()


    def _leggi_jellyfin(self):
        """Quello che hai guardato su Jellyfin: lo aggiungo ai visti. Restituisce quanti sono nuovi."""
        from core import streaming, visti
        try:
            self.attivita = streaming.attivita_jellyfin()
            return visti.unisci_jellyfin(self.attivita)
        except Exception:
            logging.exception("jellyfin visti")
            return 0

    def aggiorna_visti(self, sempre=False):
        """Solo i visti (veloce, senza ricontrollare online). Avvisa le pagine se è cambiato qualcosa."""
        if self.in_corso or self.analisi is None:
            return

        def lavora():
            prima = (self.attivita or {}).get("continua")
            nuovi = self._leggi_jellyfin()
            if nuovi or sempre or prima != (self.attivita or {}).get("continua"):
                media.applica_visti(self.analisi)
                for fn in list(self.ascoltatori):
                    self.app.after(0, fn)
            controlla_pulizia(self.app)
        threading.Thread(target=lavora, daemon=True).start()

    def segna(self, serie, st, ep, visto):
        """Segna a mano un episodio come visto / non visto e aggiorna subito le pagine."""
        from core import visti
        visti.segna(serie, st, ep, visto)
        if self.analisi is not None:
            media.applica_visti(self.analisi)
        for fn in list(self.ascoltatori):
            fn()


def archivio(app):
    if not hasattr(app, "archivio_media"):
        app.archivio_media = Archivio(app)
    return app.archivio_media


def mostra_locandina(widget, url, lato=(120, 170)):
    """Scarica la locandina in sottofondo e la mette nell'etichetta."""
    def lavora():
        p = media.locandina(url)
        if not p:
            return
        try:
            im = Image.open(p).convert("RGB")
            im.thumbnail(lato)
        except Exception:
            return

        def metti():
            if widget.winfo_exists():
                ci = ctk.CTkImage(light_image=im, dark_image=im, size=im.size)
                widget.configure(image=ci, text="")
                widget._ci = ci
        widget.after(0, metti)
    threading.Thread(target=lavora, daemon=True).start()


def cartella_vuota(master, app, poi):
    f = vuoto(master, "🎬", "Scegli la cartella dei tuoi film e serie",
              "La stessa che passi al telefono va benissimo. DeviceDesk riconosce serie, stagioni ed episodi "
              "anche se i nomi sono disordinati.")
    b = bottone_c(f, "Scegli la cartella…", lambda: scegli_cartella(app, poi), width=200)
    b.pack(pady=12)
    return f


def scegli_cartella(app, poi=None):
    c = filedialog.askdirectory(title="Cartella dei film e delle serie")
    if c:
        impostazioni.imposta("cartella_media", c)
        archivio(app).carica()
        if poi:
            poi()


def finestra_chiave(app, poi=None):
    """Chiede la chiave gratuita di TMDB (per avere tutto in italiano, i film e i consigli veri)."""
    fin = ctk.CTkToplevel(app)
    fin.title("Tutto in italiano con TMDB")
    fin.geometry("620x380")
    fin.configure(fg_color=tema.BG)
    etichetta(fin, "Chiave TMDB (gratuita)", TXT, 16, True).pack(anchor="w", padx=20, pady=(16, 4))
    etichetta(fin, "1. Registrati su themoviedb.org (gratis)\n"
                   "2. Vai su Impostazioni › API e chiedi una chiave «Developer» (uso personale)\n"
                   "3. Copia la «Chiave API» (32 caratteri) oppure il «Token di accesso in lettura» e incollala qui",
              DIM, 12, justify="left").pack(anchor="w", padx=20)
    bottone_c(fin, "Apri themoviedb.org", lambda: webbrowser.open("https://www.themoviedb.org/settings/api"),
              stile="fantasma", width=180, height=28).pack(anchor="w", padx=14, pady=6)
    e = campo(fin, placeholder_text="incolla qui la chiave", height=36)
    e.pack(fill="x", padx=20, pady=(4, 6))
    if tmdb.chiave():
        e.insert(0, tmdb.chiave())
    esito = etichetta(fin, "", DIM, 12)
    esito.pack(anchor="w", padx=20)
    italiano = ctk.BooleanVar(value=impostazioni.carica().get("nomi_italiani", True))
    ctk.CTkCheckBox(fin, text="Usa i nomi italiani anche per rinominare i file (serie, episodi e film)", variable=italiano,
                    fg_color=CINEMA, hover_color=CINEMA_H, border_color=LINE2, text_color=TXT, font=font(12)
                    ).pack(anchor="w", padx=20, pady=8)

    def salva():
        k = e.get().strip()
        esito.configure(text="Provo la chiave…", text_color=DIM)

        def lavora():
            ok = tmdb.prova_chiave(k) if k else True
            def fatto():
                if not ok:
                    return esito.configure(text="La chiave non funziona: controlla di averla copiata tutta.",
                                           text_color=BAD)
                impostazioni.imposta("tmdb_chiave", k)
                impostazioni.imposta("nomi_italiani", italiano.get())
                esito.configure(text="✓ Chiave salvata: ora tutto in italiano." if k else "Chiave tolta.", text_color=ACC)
                a = archivio(app)
                a.analisi = None
                a.carica(forza=True)
                if poi:
                    poi()
                fin.after(900, fin.destroy)
            fin.after(0, fatto)
        threading.Thread(target=lavora, daemon=True).start()
    bottone_c(fin, "Salva", salva, width=120).pack(anchor="e", padx=20, pady=10)
    fin.after(200, fin.lift)


def etichetta_lingua(master, app):
    """«Testi in italiano ✓» oppure il pulsante per attivarli."""
    if tmdb.attivo():
        return bottone_c(master, "🇮🇹  Italiano attivo", lambda: finestra_chiave(app), stile="fantasma", width=150)
    return bottone_c(master, "Metti tutto in italiano…", lambda: finestra_chiave(app), primario=False, width=200)


# =========================================================================== libreria
class PaginaLibreria(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.arch = archivio(app)
        self.arch.ascoltatori.append(self.mostra)
        self.scelta = None
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)
        testa = intestazione(self, "Libreria", "Serie TV, anime e film: episodi che hai, quelli che mancano e "
                                              "quelli in arrivo.")
        testa.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        self.b_agg = bottone_c(testa.azioni, "⟳  Aggiorna", lambda: self.arch.carica(forza=True), width=130)
        self.b_agg.pack(side="right")
        bottone_c(testa.azioni, "Cartella…", lambda: scegli_cartella(app), primario=False, width=110).pack(side="right",
                                                                                                         padx=8)
        etichetta_lingua(testa.azioni, app).pack(side="right")
        self.l_cart = etichetta(testa.azioni, "", DIM, 12)
        self.l_cart.pack(side="right", padx=8)

        self.continua = ctk.CTkFrame(self, fg_color="transparent")
        self.continua.grid(row=1, column=0, columnspan=2, sticky="ew")
        self.grid_rowconfigure(1, weight=0)
        self.grid_rowconfigure(2, weight=1)
        self.sx = card(self, width=320, corner_radius=14)
        self.sx.grid(row=2, column=0, sticky="nsw", padx=(0, 12))
        self.sx.pack_propagate(False)
        self.e_cerca = campo(self.sx, placeholder_text="Cerca una serie o un film…", height=32)
        self.e_cerca.pack(fill="x", padx=10, pady=(10, 6))
        self.e_cerca.bind("<KeyRelease>", lambda _e: self._elenco())
        self.elenco = ctk.CTkScrollableFrame(self.sx, fg_color="transparent", scrollbar_button_color=LINE2)
        self.elenco.pack(fill="both", expand=True, padx=4, pady=(0, 8))
        self.dx = ctk.CTkScrollableFrame(self, fg_color="transparent", scrollbar_button_color=LINE2)
        self.dx.grid(row=2, column=1, sticky="nsew")
        self.dx.grid_columnconfigure(0, weight=1)
        self.mostra()
        if self.arch.analisi is None:
            self.arch.carica()
        else:
            self.arch.aggiorna_visti()

    def _banner_pulizia(self):
        """«Hai già visto N episodi ancora sul disco»: un clic e scegli cosa cancellare."""
        from core import pulizia_visti

        def lavora():
            c = pulizia_visti.candidati(cartella_media())

            def metti():
                if not self.winfo_exists() or not c:
                    return
                sicuri = [x for x in c if x["sicuro"]]
                n, peso = len(sicuri) or len(c), pulizia_visti.gb(sum(x["dimensione"] for x in (sicuri or c)))
                f = ctk.CTkFrame(self.continua, fg_color=tema.tinta(CINEMA, .12), corner_radius=12)
                f.pack(fill="x", pady=(0, 8))
                testo = (f"🧹  Hai già visto {n} file ancora sul disco ({peso})" if sicuri else
                         f"🧹  {n} file aperti di recente col lettore del PC: forse li hai finiti ({peso})")
                etichetta(f, testo, TXT, 13, True).pack(side="left", padx=14, pady=8)
                bottone_c(f, "Scegli cosa cancellare…", lambda: FinestraPulizia(self.app, c), width=200,
                          height=28).pack(side="right", padx=10)
            self.after(0, metti)
        threading.Thread(target=lavora, daemon=True).start()

    def _continua(self):
        """In cima: gli episodi lasciati a metà e i prossimi da guardare (da Jellyfin)."""
        svuota(self.continua)
        self._banner_pulizia()
        att = self.arch.attivita or {}
        voci, visti_k = [], set()
        for v in att.get("continua", []) + att.get("prossimi", []):
            k = (v["serie"], v["stagione"], v["episodio"], v["titolo"])
            if k in visti_k:
                continue
            visti_k.add(k)
            voci.append(v)
        if not voci:
            return
        f = card(self.continua, corner_radius=14)
        f.pack(fill="x", pady=(0, 10))
        etichetta(f, "▶  Continua a guardare", TXT, 14, True).pack(anchor="w", padx=14, pady=(10, 4))
        riga = ctk.CTkFrame(f, fg_color="transparent")
        riga.pack(fill="x", padx=10, pady=(0, 10))
        from core import visti
        for v in voci[:5]:
            serie = visti.nome_serie(v) if v["tipo"] == "episodio" else v["titolo"]
            b = ctk.CTkFrame(riga, fg_color=CARD2, corner_radius=10, cursor="hand2")
            b.pack(side="left", padx=4)
            etichetta(b, serie, TXT, 12, True, anchor="w").pack(anchor="w", padx=10, pady=(6, 0))
            if v["tipo"] == "episodio":
                sotto = f"S{v['stagione']:02d}E{v['episodio']:02d} · {v['titolo']}"[:40]
            else:
                sotto = "Film"
            etichetta(b, sotto, DIM, 11, anchor="w").pack(anchor="w", padx=10)
            if v.get("percentuale"):
                barra = ctk.CTkProgressBar(b, width=180, height=5, progress_color=CINEMA, fg_color=LINE2)
                barra.set(min(v["percentuale"], 100) / 100)
                barra.pack(anchor="w", padx=10, pady=(4, 0))
                resto = f"mancano {v['minuti_restanti']} min" if v.get("minuti_restanti") else f"{v['percentuale']}%"
                etichetta(b, resto, CINEMA, 10).pack(anchor="w", padx=10, pady=(0, 6))
            else:
                etichetta(b, "da iniziare", CINEMA, 10).pack(anchor="w", padx=10, pady=(2, 6))
            s = next((x for x in (self.arch.analisi or []) if catalogo.chiave(x["nome"]) == catalogo.chiave(serie)),
                     None)
            if s:
                for w in [b] + list(b.winfo_children()):
                    w.bind("<Button-1>", lambda e, s=s: self.scegli(s))

    def mostra(self):
        if not self.winfo_exists():
            return
        self._continua()
        cart = cartella_media()
        self.l_cart.configure(text=cart)
        if not cart or not os.path.isdir(cart):
            svuota(self.dx)
            cartella_vuota(self.dx, self.app, None).grid(row=0, column=0, pady=60)
            return
        if self.arch.analisi is None:
            svuota(self.dx)
            vuoto(self.dx, "⏳", "Leggo la libreria…", "Riconosco le serie e controllo online gli episodi.").grid(
                row=0, column=0, pady=60)
            return
        self._elenco()
        if self.scelta is None:
            self.griglia()
        elif self.scelta.get("film"):
            f = next((f for f in self.arch.film if f[2] == self.scelta["film"][2]), None)
            self.scegli_film(f) if f else self.griglia()
        else:
            nuova = next((s for s in self.arch.analisi if s["nome"] == self.scelta.get("nome")), None)
            self.scegli(nuova) if nuova else self.griglia()
        if not self.arch.analisi and not self.arch.film:
            svuota(self.dx)
            vuoto(self.dx, "🎬", "Nessuna serie o film riconosciuto", "Controlla la cartella scelta.").grid(
                row=0, column=0, pady=60)

    def _elenco(self):
        svuota(self.elenco)
        testo = self.e_cerca.get().strip().lower()
        analisi = self.arch.analisi or []
        tutte = [s for s in analisi if testo in s["nome"].lower()]
        film = [f for f in self.arch.film if testo in f[0].lower()]
        gruppi = [("Serie TV", [s for s in tutte if not s.get("anime")]), ("Anime", [s for s in tutte if s.get("anime")])]
        for titolo, serie in gruppi:
            if not serie and titolo == "Anime":
                continue
            sezione(self.elenco, f"{titolo} ({len(serie)})").pack(anchor="w", padx=8, pady=(4 if titolo == "Serie TV"
                                                                                        else 12, 2))
            self._voci_serie(serie)
        if film:
            sezione(self.elenco, f"Film ({len(film)})").pack(anchor="w", padx=8, pady=(12, 2))
            from core import visti
            d = visti.carica()
            for f in film:
                titolo, anno, percorso = f
                scelto = self.scelta is not None and (self.scelta.get("film") or (None, None, None))[2] == percorso
                b = ctk.CTkButton(self.elenco, text=("✓ " if visti.film_visto(d, titolo) else "") + f"{titolo}  ({anno})",
                                  anchor="w", height=28, fg_color=CINEMA_SEL if scelto else "transparent",
                                  hover_color=CARD2, text_color=TXT, font=font(12),
                                  command=lambda f=f: self.scegli_film(f))
                b.pack(fill="x", padx=2)

    def _voci_serie(self, serie):
        for s in serie:
            scelta = self.scelta is not None and s["nome"] == self.scelta.get("nome")
            f = ctk.CTkFrame(self.elenco, fg_color=CINEMA_SEL if scelta else "transparent", corner_radius=10,
                             cursor="hand2")
            f.pack(fill="x", pady=1)
            l1 = etichetta(f, s["nome"], TXT, 13, True, anchor="w")
            l1.pack(fill="x", padx=10, pady=(6, 0))
            n_ep = sum(len(v) for v in s["locale"].values())
            stagioni = sorted(s["locale"])
            testo_st = f"S{stagioni[0]}" + (f"–S{stagioni[-1]}" if len(stagioni) > 1 else "")
            if not s["trovata"]:
                stato, col = "non trovata online", WARN
            elif s["mancanti"]:
                stato, col = f"mancano {s['mancanti']}", BAD
            else:
                stato, col = "completa", ACC
            r = ctk.CTkFrame(f, fg_color="transparent")
            r.pack(fill="x", padx=10, pady=(0, 6))
            vis = f"  ·  {s['n_visti']} visti" if s.get("n_visti") else ""
            l2 = etichetta(r, f"{testo_st}  ·  {n_ep} episodi{vis}", DIM, 11)
            l2.pack(side="left")
            l3 = etichetta(r, stato, col, 11, True)
            l3.pack(side="right")
            for w in (f, l1, r, l2, l3):
                w.bind("<Button-1>", lambda e, s=s: self.scegli(s))

    def _torna(self):
        bottone_c(self.dx, "◀  Tutte", self._home, stile="fantasma", width=90, height=26).grid(row=0, column=0,
                                                                                            sticky="w", pady=(0, 4))

    def _home(self):
        self.scelta = None
        self._elenco()
        self.griglia()

    def griglia(self):
        """La libreria a colpo d'occhio: locandine grandi di serie, anime e film."""
        svuota(self.dx)
        from core import visti
        d = visti.carica()
        voci = [("serie", s) for s in self.arch.analisi or [] if not s.get("anime")] + \
               [("anime", s) for s in self.arch.analisi or [] if s.get("anime")] + \
               [("film", f) for f in self.arch.film]
        if not voci:
            return
        info_film = getattr(media.analizza_libreria, "film_info", {})
        cont = ctk.CTkFrame(self.dx, fg_color="transparent")
        cont.grid(row=0, column=0, sticky="nw")
        colonne = 5
        riga_corrente, titolo_prec, r = 0, None, 0
        for k, (tipo, x) in enumerate(voci):
            titolo_gruppo = {"serie": "Serie TV", "anime": "Anime", "film": "Film"}[tipo]
            if titolo_gruppo != titolo_prec:
                if titolo_prec is not None:
                    r += 1
                sezione(cont, titolo_gruppo).grid(row=r, column=0, columnspan=colonne, sticky="w", padx=6,
                                                     pady=(10, 2))
                r += 1
                titolo_prec, riga_corrente = titolo_gruppo, 0
            col = riga_corrente % colonne
            if riga_corrente and col == 0:
                r += 1
            riga_corrente += 1
            f = ctk.CTkFrame(cont, fg_color=CARD, corner_radius=12, cursor="hand2")
            f.grid(row=r, column=col, padx=5, pady=5, sticky="n")
            img = ctk.CTkLabel(f, text="🎬", width=150, height=220, fg_color=CARD2, corner_radius=10, font=font(26))
            img.pack(padx=8, pady=(8, 4))
            if tipo == "film":
                titolo, anno, percorso = x
                fi = info_film.get(percorso) or {}
                if fi.get("immagine"):
                    mostra_locandina(img, fi["immagine"], (150, 220))
                nome, sotto = titolo, str(anno)
                stato, colore = ("✓ visto", DIM) if visti.film_visto(d, titolo) else ("da vedere", CINEMA)
                azione = lambda e, x=x: self.scegli_film(x)
            else:
                i = x["info"]
                if i.get("immagine"):
                    mostra_locandina(img, i["immagine"], (150, 220))
                nome = i.get("nome") or x["nome"]
                stagioni = sorted(x["locale"])
                sotto = f"{len(stagioni)} stagion{'e' if len(stagioni) == 1 else 'i'}"
                if x.get("n_visti"):
                    sotto += f" · {x['n_visti']} visti"
                if not x["trovata"]:
                    stato, colore = "non trovata", WARN
                elif x["mancanti"]:
                    stato, colore = f"mancano {x['mancanti']}", BAD
                else:
                    stato, colore = "completa", ACC
                azione = lambda e, x=x: self.scegli(x)
            l1 = etichetta(f, nome, TXT, 12, True, wraplength=150, justify="center")
            l1.pack(padx=8)
            l2 = etichetta(f, sotto, DIM, 11)
            l2.pack()
            l3 = etichetta(f, stato, colore, 11, True)
            l3.pack(pady=(0, 8))
            for w in (f, img, l1, l2, l3):
                w.bind("<Button-1>", azione)

    def scegli_film(self, film):
        """Scheda di un film: locandina, trama, durata, visto, e la sua saga (cosa hai e cosa ti manca)."""
        from core import da_vedere, visti
        titolo, anno, percorso = film
        self.scelta = {"film": film, "nome": None}
        self._elenco()
        svuota(self.dx)
        self._torna()
        fi = getattr(media.analizza_libreria, "film_info", {}).get(percorso) or {}
        testa = card(self.dx, corner_radius=14)
        testa.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        testa.grid_columnconfigure(1, weight=1)
        img = ctk.CTkLabel(testa, text="🎬", width=150, height=220, fg_color=CARD2, corner_radius=10, font=font(30))
        img.grid(row=0, column=0, rowspan=4, padx=14, pady=14, sticky="n")
        if fi.get("immagine"):
            mostra_locandina(img, fi["immagine"], (150, 220))
        etichetta(testa, titolo, TXT, 20, True, anchor="w").grid(row=0, column=1, sticky="w", pady=(14, 0))
        self.l_film_meta = etichetta(testa, "   ·   ".join(str(x) for x in (anno, f"★ {fi['voto']}" if fi.get("voto")
                                                                           else None) if x), DIM, 12, anchor="w")
        self.l_film_meta.grid(row=1, column=1, sticky="w")
        etichetta(testa, fi.get("trama") or ("Film non trovato online." if tmdb.attivo() else
                                             "Con la chiave TMDB vedi trama, durata e saga in italiano."),
                  TXT, 12, anchor="w", wraplength=760, justify="left").grid(row=2, column=1, sticky="nw", pady=(6, 0))
        basso = ctk.CTkFrame(testa, fg_color="transparent")
        basso.grid(row=3, column=1, sticky="sw", pady=(6, 14))
        bottone_c(basso, "▶  Apri", lambda: os.startfile(percorso) if hasattr(os, "startfile") else None, width=100,
                  height=28).pack(side="left")
        visto = visti.film_visto(visti.carica(), titolo)
        bottone_c(basso, "✓ Visto (togli)" if visto else "Segna come visto",
                  lambda: (visti.segna_film(titolo, not visto, anno), self.scegli_film(film)), primario=False,
                  width=150, height=28).pack(side="left", padx=8)
        if fi.get("url"):
            bottone_c(basso, "Scheda TMDB", lambda: webbrowser.open(fi["url"]), stile="fantasma", width=110,
                      height=28).pack(side="left")
        if not fi.get("id"):
            return
        area_saga = ctk.CTkFrame(self.dx, fg_color="transparent")
        area_saga.grid(row=2, column=0, sticky="ew")

        def lavora():
            try:
                det = tmdb.dettagli_film(fi["id"])
                parti = tmdb.saga(det["saga"]["id"]) if det.get("saga") else []
                tmdb.salva_cache()
            except Exception:
                logging.exception("saga")
                return

            def metti():
                if not area_saga.winfo_exists():
                    return
                meta = [str(anno)] + ([f"{det['durata'] // 60}h {det['durata'] % 60:02d}m"] if det.get("durata") else [])
                meta += [f"★ {fi['voto']}"] if fi.get("voto") else []
                meta += [", ".join(det.get("generi", [])[:3])] if det.get("generi") else []
                self.l_film_meta.configure(text="   ·   ".join(m for m in meta if m))
                if not parti:
                    return
                hai = {catalogo.chiave(t) for t, _, _ in self.arch.film}
                f = card(area_saga, corner_radius=12)
                f.pack(fill="x", pady=3)
                riga = ctk.CTkFrame(f, fg_color="transparent")
                riga.pack(fill="x", padx=14, pady=(10, 4))
                etichetta(riga, det["saga"]["nome"], TXT, 14, True).pack(side="left")
                manca = [p for p in parti if catalogo.chiave(p["titolo"]) not in hai and p["id"] != fi["id"]]
                pillola(riga, f"ne hai {len(parti) - len(manca)} di {len(parti)}", ACC if not manca else BAD).pack(
                    side="left", padx=8)
                if manca:
                    bottone_c(riga, "+ Mancanti in lista", lambda: (da_vedere.aggiungi(*[
                        {"tipo": "film", "nome": p["titolo"], "anno": p["anno"], "immagine": p["immagine"],
                         "trama": p["trama"], "url": p["url"]} for p in manca]), self.app.stato(
                        f"Aggiunti {len(manca)} film alla lista «Da recuperare»")), stile="fantasma", width=150,
                        height=24).pack(side="right")
                g = ctk.CTkFrame(f, fg_color="transparent")
                g.pack(fill="x", padx=10, pady=(0, 10))
                for k, p in enumerate(parti):
                    c = ctk.CTkFrame(g, fg_color=CARD2, corner_radius=10)
                    c.grid(row=0, column=k, padx=4, sticky="n")
                    im = ctk.CTkLabel(c, text="🎬", width=100, height=146, fg_color=CARD, corner_radius=8)
                    im.pack(padx=6, pady=(6, 2))
                    if p.get("immagine"):
                        mostra_locandina(im, p["immagine"], (100, 146))
                    ce = catalogo.chiave(p["titolo"]) in hai or p["id"] == fi["id"]
                    etichetta(c, p["titolo"], TXT, 11, True, wraplength=100, justify="center").pack(padx=4)
                    etichetta(c, f"{p['anno']}  ·  " + ("✓ ce l'hai" if ce else "manca"), ACC if ce else BAD,
                              10).pack(pady=(0, 6))
            self.after(0, metti)
        threading.Thread(target=lavora, daemon=True).start()

    def scegli(self, s):
        self.scelta = s
        self._elenco()
        svuota(self.dx)
        self._torna()
        i = s["info"]
        testa = card(self.dx, corner_radius=14)
        testa.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        testa.grid_columnconfigure(1, weight=1)
        img = ctk.CTkLabel(testa, text="🎬", width=150, height=220, fg_color=CARD2, corner_radius=10, font=font(30))
        img.grid(row=0, column=0, rowspan=4, padx=14, pady=14, sticky="n")
        if i.get("immagine"):
            mostra_locandina(img, i["immagine"], (150, 220))
        etichetta(testa, i.get("nome") or s["nome"], TXT, 20, True, anchor="w").grid(row=0, column=1, sticky="w",
                                                                                   pady=(14, 0))
        meta = [x for x in (i.get("anno"), i.get("rete"), i.get("stato"),
                            f"★ {i['voto']}" if i.get("voto") else None, ", ".join(i.get("generi", [])[:3])) if x]
        etichetta(testa, "   ·   ".join(meta) if meta else "Serie non trovata su TVmaze: controlla che il nome sia "
                                                         "giusto (la cartella col nome della serie aiuta).",
                  DIM if meta else WARN, 12, anchor="w", wraplength=760, justify="left").grid(row=1, column=1, sticky="w")
        if i.get("trama"):
            etichetta(testa, i["trama"], TXT, 12, anchor="w", wraplength=760, justify="left").grid(
                row=2, column=1, sticky="nw", pady=(6, 0))
        basso = ctk.CTkFrame(testa, fg_color="transparent")
        basso.grid(row=3, column=1, sticky="sw", pady=(6, 14))
        p = i.get("prossimo")
        if p:
            pillola(basso, f"Prossimo: S{p[0]:02d}E{p[1]:02d} · {data_it(p[3])} ({fra_giorni(p[3])})", CINEMA).pack(
                side="left")
        if i.get("url"):
            bottone_c(basso, "Apri su TVmaze", lambda: webbrowser.open(i["url"]), stile="fantasma", width=130,
                    height=26).pack(side="left", padx=8)

        r = 2
        for st, v in s["stagioni"].items():
            if not v["hai"] and not v["arrivo"] and not v["totale"]:
                continue
            f = card(self.dx, corner_radius=12)
            f.grid(row=r, column=0, sticky="ew", pady=3)
            r += 1
            riga = ctk.CTkFrame(f, fg_color="transparent")
            riga.pack(fill="x", padx=14, pady=(10, 4))
            etichetta(riga, f"Stagione {st}", TXT, 14, True).pack(side="left")
            if not v["hai"]:
                pillola(riga, "non ce l'hai", DIM).pack(side="left", padx=8)
            elif v["mancano"]:
                pillola(riga, f"{len(v['hai'])} di {v['totale']}  ·  mancano {len(v['mancano'])}", BAD).pack(
                    side="left", padx=8)
            else:
                pillola(riga, f"{len(v['hai'])} di {v['totale']}  ✓", ACC).pack(side="left", padx=8)
            if v["arrivo"]:
                pillola(riga, f"{len(v['arrivo'])} in arrivo", CINEMA).pack(side="left")
            da_prendere = v["mancano"] + v["arrivo"]
            if da_prendere:
                bottone_c(riga, "+ Lista", lambda s=s, st=st, dp=da_prendere: self._in_lista(s, st, dp),
                          stile="fantasma", width=70, height=24).pack(side="right", padx=(4, 0))
            visti_st = set(v.get("visti", []))
            usciti = set(v["hai"]) | {m[0] for m in v["mancano"]} | {m[0] for m in v.get("visti_senza_file", [])}
            if usciti and not usciti <= visti_st:
                bottone_c(riga, "Segna stagione vista", lambda s=s, st=st, u=sorted(usciti): self._segna_tutti(
                    s, st, u, True), stile="fantasma", width=150, height=24).pack(side="right")
            elif usciti:
                bottone_c(riga, "Togli «visto»", lambda s=s, st=st, u=sorted(usciti): self._segna_tutti(
                    s, st, u, False), stile="fantasma", width=120, height=24).pack(side="right")
            if visti_st:
                pillola(riga, f"{len(visti_st & usciti)} visti", DIM).pack(side="right", padx=8)
            griglia = ctk.CTkFrame(f, fg_color="transparent")
            griglia.pack(fill="x", padx=12, pady=(0, 6))
            numeri = sorted(usciti | {a[0] for a in v["arrivo"]})
            mancanti = {m[0] for m in v["mancano"]}
            arrivo = {a[0] for a in v["arrivo"]}
            for j, n in enumerate(numeri):
                col = BAD if n in mancanti else CINEMA if n in arrivo else ACC
                visto = n in visti_st
                if visto and n not in v["hai"]:
                    col = DIM   # visto e poi cancellato: va bene così
                pa = ctk.CTkLabel(griglia, text=f"✓{n}" if visto else f"{n}", width=38, height=26, corner_radius=7,
                                  font=font(11, True), fg_color=tema.tinta(col, .08 if visto else .2), text_color=col,
                                  cursor="hand2" if n not in arrivo else "")
                pa.grid(row=j // 20, column=j % 20, padx=2, pady=2)
                if n not in arrivo:
                    pa.bind("<Button-1>", lambda e, s=s, st=st, n=n, vi=visto: self.arch.segna(s["nome"], st, n, not vi))
                    tema.suggerimento(pa, lambda n=n, visto=visto: f"Episodio {n}: " + (
                        "visto — clic per togliere" if visto else "clic per segnarlo come visto"))
            dettagli = [f"✕ E{n:02d}  {t}  ·  {data_it(d)}" for n, t, d in v["mancano"]] + \
                       [f"⏳ E{n:02d}  {t}  ·  {data_it(d)} ({fra_giorni(d)})" for n, t, d in v["arrivo"]]
            if dettagli:
                etichetta(f, "\n".join(dettagli[:30]), DIM, 12, anchor="w", justify="left").pack(anchor="w", padx=14,
                                                                                                  pady=(0, 10))
            else:
                ctk.CTkFrame(f, height=6, fg_color="transparent").pack()


    def _in_lista(self, s, st, episodi):
        from core import da_vedere
        n = da_vedere.aggiungi(*[{"tipo": "episodio", "nome": s["nome"], "stagione": st, "episodio": e[0],
                                  "titolo": e[1], "uscita": e[2], "immagine": s["info"].get("immagine")}
                                 for e in episodi])
        self.app.stato(f"Aggiunti {n} episodi di {s['nome']} alla lista «Da recuperare»" if n else
                       "Erano già tutti nella lista «Da recuperare»")

    def _segna_tutti(self, s, st, episodi, visto):
        from core import visti
        d = visti.carica()
        for n in episodi:
            visti.segna(s["nome"], st, n, visto, d=d)
        visti.salva(d)
        self.arch.segna(s["nome"], st, episodi[0], visto)


# =========================================================================== da recuperare
class PaginaDaRecuperare(ctk.CTkFrame):
    """La tua lista: episodi, serie e film da procurarti o da guardare. Quando arrivano te lo dico."""

    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.arch = archivio(app)
        self.arch.ascoltatori.append(self.mostra)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        testa = intestazione(self, "Da recuperare", "La tua lista: aggiungi dalla Libreria (episodi mancanti, film di "
                                                    "una saga) o dai Consigliati. Quando arrivano li tolgo e ti avviso.")
        testa.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        self.area = ctk.CTkScrollableFrame(self, fg_color="transparent", scrollbar_button_color=LINE2)
        self.area.grid(row=1, column=0, sticky="nsew")
        self.area.grid_columnconfigure(0, weight=1)
        self.mostra()

    def mostra(self):
        from core import da_vedere
        if not self.winfo_exists():
            return
        svuota(self.area)
        voci = da_vedere.elenco()
        if not voci:
            return vuoto(self.area, "📝", "La lista è vuota", "Nella Libreria premi «+ Lista» accanto agli episodi che "
                                                             "mancano, oppure «+ Da vedere» nei Consigliati.").grid(
                row=0, column=0, pady=60)
        oggi = dt.date.today()
        gruppi = {}
        for v in voci:
            gruppi.setdefault((v["tipo"], v["nome"]), []).append(v)
        ordine = sorted(gruppi.items(), key=lambda kv: ({"episodio": 0, "serie": 1, "film": 2}[kv[0][0]],
                                                        kv[0][1].lower()))
        for r, ((tipo, nome), lista) in enumerate(ordine):
            f = card(self.area, corner_radius=12)
            f.grid(row=r, column=0, sticky="ew", pady=3)
            img = ctk.CTkLabel(f, text="🎬", width=60, height=88, fg_color=CARD2, corner_radius=8)
            img.pack(side="left", padx=10, pady=8)
            if lista[0].get("immagine"):
                mostra_locandina(img, lista[0]["immagine"], (60, 88))
            centro = ctk.CTkFrame(f, fg_color="transparent")
            centro.pack(side="left", fill="x", expand=True, pady=8)
            sotto = {"episodio": f"{len(lista)} episod{'io' if len(lista) == 1 else 'i'}", "serie": "Serie da iniziare",
                     "film": f"Film · {lista[0].get('anno') or ''}"}[tipo]
            etichetta(centro, nome, TXT, 14, True, anchor="w").pack(anchor="w")
            etichetta(centro, sotto, DIM, 11, anchor="w").pack(anchor="w")
            if tipo == "episodio":
                testi = []
                for v in sorted(lista, key=lambda x: (x["stagione"], x["episodio"])):
                    t = f"S{v['stagione']:02d}E{v['episodio']:02d}"
                    try:
                        u = dt.date.fromisoformat(v["uscita"]) if v.get("uscita") else None
                    except ValueError:
                        u = None
                    if u and u > oggi:
                        t += f" (esce {data_it(u)})"
                    testi.append(t)
                etichetta(centro, "  ·  ".join(testi), CINEMA, 12, anchor="w", wraplength=760, justify="left").pack(
                    anchor="w", pady=(2, 0))
            elif lista[0].get("trama"):
                etichetta(centro, lista[0]["trama"][:220], DIM, 11, anchor="w", wraplength=760, justify="left").pack(
                    anchor="w", pady=(2, 0))
            dx = ctk.CTkFrame(f, fg_color="transparent")
            dx.pack(side="right", padx=10)
            if lista[0].get("url"):
                bottone_c(dx, "Scheda", lambda u=lista[0]["url"]: webbrowser.open(u), stile="fantasma", width=80,
                          height=26).pack(pady=2)
            bottone_c(dx, "Togli", lambda ids=[v["id"] for v in lista]: (da_vedere.togli(*ids), self.mostra()),
                      primario=False, width=80, height=26).pack(pady=2)


# =========================================================================== uscite
class PaginaUscite(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.arch = archivio(app)
        self.arch.ascoltatori.append(self.mostra)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        testa = intestazione(self, "Uscite", "Episodi delle tue serie usciti da poco che non hai, e quelli in arrivo. "
                                             "Ti avviso con una notifica quando esce qualcosa.")
        testa.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        bottone_c(testa.azioni, "⟳  Aggiorna", lambda: self.arch.carica(forza=True), width=130).pack(side="right")
        self.area = ctk.CTkScrollableFrame(self, fg_color="transparent", scrollbar_button_color=LINE2)
        self.area.grid(row=1, column=0, sticky="nsew")
        self.area.grid_columnconfigure((0, 1), weight=1)
        self.mostra()
        if self.arch.analisi is None:
            self.arch.carica()

    def mostra(self):
        if not self.winfo_exists():
            return
        svuota(self.area)
        if not cartella_media() or not os.path.isdir(cartella_media()):
            return cartella_vuota(self.area, self.app, None).grid(row=0, column=0, columnspan=2, pady=60)
        if self.arch.analisi is None:
            return vuoto(self.area, "⏳", "Controllo le uscite…", "").grid(row=0, column=0, columnspan=2, pady=60)
        recenti, arrivo = media.uscite(self.arch.analisi, giorni_passati=30)
        for col, (titolo, voci, colore, vuoto_testo) in enumerate((
                ("Usciti e non li hai (ultimi 30 giorni)", recenti, BAD, "Niente: sei in pari con le tue serie 👍"),
                ("In arrivo", arrivo, CINEMA, "Nessun episodio annunciato per le tue serie."))):
            f = card(self.area, corner_radius=12)
            f.grid(row=0, column=col, sticky="new", padx=(0 if col == 0 else 6, 6 if col == 0 else 0))
            sezione(f, titolo).pack(anchor="w", padx=14, pady=(12, 6))
            if not voci:
                etichetta(f, vuoto_testo, DIM, 12).pack(anchor="w", padx=14, pady=(0, 12))
            for data, serie, st, n, nome in voci[:60]:
                r = ctk.CTkFrame(f, fg_color="transparent")
                r.pack(fill="x", padx=14, pady=3)
                pillola(r, f"{data_it(data)}", colore).pack(side="left")
                etichetta(r, f"{serie}  ·  S{st:02d}E{n:02d}", TXT, 12, True).pack(side="left", padx=8)
                etichetta(r, f"{nome}", DIM, 12).pack(side="left")
                etichetta(r, fra_giorni(data), DIM, 11).pack(side="right")
            ctk.CTkFrame(f, height=8, fg_color="transparent").pack()
        concluse = [s for s in self.arch.analisi if s["info"].get("stato") in ("Conclusa",)]
        attesa = [s for s in self.arch.analisi if s["info"].get("stato") in ("In attesa di rinnovo",)]
        if concluse or attesa:
            f = card(self.area, corner_radius=12)
            f.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(10, 0))
            sezione(f, "Stato delle tue serie").pack(anchor="w", padx=14, pady=(12, 4))
            if attesa:
                etichetta(f, "In attesa di rinnovo: " + ", ".join(s["nome"] for s in attesa), WARN, 12,
                          wraplength=1000, justify="left").pack(anchor="w", padx=14)
            if concluse:
                etichetta(f, "Concluse: " + ", ".join(s["nome"] for s in concluse), DIM, 12, wraplength=1000,
                          justify="left").pack(anchor="w", padx=14, pady=(2, 12))


# =========================================================================== consigliati
class PaginaConsigliati(ctk.CTkFrame):
    SCHEDE = {"Serie TV": "serie", "Anime": "anime", "Film": "film"}

    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.arch = archivio(app)
        self.arch.ascoltatori.append(self.mostra)
        self.consigli = None
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)
        testa = intestazione(self, "Consigliati", "Scelti in base a quello che hai nella libreria.")
        testa.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        bottone_c(testa.azioni, "⟳  Altri consigli", lambda: self.calcola(forza=True), width=150).pack(side="right")
        etichetta_lingua(testa.azioni, app).pack(side="right", padx=8)
        self.avviso = card(self, corner_radius=12)
        self.avviso.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        etichetta(self.avviso, "Senza la chiave TMDB i consigli sono solo serie TV e in inglese (TVmaze). Con la chiave "
                               "gratuita: film, serie e anime, consigli veri e tutto in italiano.", WARN, 12,
                  wraplength=900, justify="left").pack(side="left", padx=14, pady=10)
        bottone_c(self.avviso, "Metti tutto in italiano…", lambda: finestra_chiave(app, self.calcola), width=200
                  ).pack(side="right", padx=10)
        self.tab = ctk.CTkSegmentedButton(self, values=list(self.SCHEDE), command=lambda v: self._disegna(),
                                          height=32, font=font(12, True), selected_color=CINEMA,
                                          selected_hover_color=CINEMA_H, fg_color=CARD2, unselected_color=CARD2,
                                          text_color=TXT)
        self.tab.grid(row=2, column=0, sticky="w", pady=(0, 8))
        self.tab.set("Serie TV")
        self.area = ctk.CTkScrollableFrame(self, fg_color="transparent", scrollbar_button_color=LINE2)
        self.area.grid(row=3, column=0, sticky="nsew")
        for c in range(4):
            self.area.grid_columnconfigure(c, weight=1, uniform="c")
        self.mostra()
        if self.arch.analisi is None:
            self.arch.carica()

    def mostra(self):
        if not self.winfo_exists():
            return
        self.avviso.grid() if not tmdb.attivo() else self.avviso.grid_remove()
        if self.arch.analisi is None:
            svuota(self.area)
            if not cartella_media() or not os.path.isdir(cartella_media()):
                return cartella_vuota(self.area, self.app, None).grid(row=0, column=0, columnspan=4, pady=60)
            return vuoto(self.area, "⏳", "Leggo la libreria…", "").grid(row=0, column=0, columnspan=4, pady=60)
        self.calcola()

    def calcola(self, forza=False):
        if self.arch.analisi is None:
            return
        svuota(self.area)
        vuoto(self.area, "✨", "Cerco titoli adatti a te…", "").grid(row=0, column=0, columnspan=4, pady=60)

        def lavora():
            try:
                c = media.consigliati_divisi(self.arch.analisi, self.arch.film, forza=forza)
            except Exception as exc:
                logging.exception("consigliati")
                c = {"serie": [], "anime": [], "film": []}
                self.app.stato(f"Consigli non disponibili: {exc}")
            self.after(0, lambda: (setattr(self, "consigli", c), self._disegna()))
        threading.Thread(target=lavora, daemon=True).start()

    def _disegna(self):
        if not self.winfo_exists() or self.consigli is None:
            return
        self.tab.configure(values=[f"{k} ({len(self.consigli.get(v, []))})" for k, v in self.SCHEDE.items()])
        scelta = self.tab.get().split(" (")[0] or "Serie TV"
        self.tab.set(f"{scelta} ({len(self.consigli.get(self.SCHEDE[scelta], []))})")
        voci = self.consigli.get(self.SCHEDE[scelta], [])
        svuota(self.area)
        if not voci:
            testo = "Per i film serve la chiave TMDB." if scelta == "Film" and not tmdb.attivo() else \
                "Nessun consiglio per ora: servono titoli riconosciuti online nella libreria e la connessione a internet."
            return vuoto(self.area, "✨", f"Nessun consiglio in «{scelta}»", testo).grid(row=0, column=0, columnspan=4,
                                                                                         pady=60)
        for k, i in enumerate(voci):
            f = card(self.area, corner_radius=12)
            f.grid(row=k // 4, column=k % 4, sticky="nsew", padx=4, pady=4)
            img = ctk.CTkLabel(f, text="🎬", width=150, height=220, fg_color=CARD2, corner_radius=10, font=font(26))
            img.pack(pady=(12, 6))
            if i.get("immagine"):
                mostra_locandina(img, i["immagine"], (150, 220))
            etichetta(f, i.get("nome") or i.get("titolo", ""), TXT, 14, True, wraplength=230, justify="center").pack(
                padx=10)
            meta = "  ·  ".join(str(x) for x in (i.get("anno"), f"★ {i['voto']}" if i.get("voto") else "",
                                                 i.get("stato")) if x)
            etichetta(f, meta, DIM, 11).pack()
            if i.get("perche"):
                etichetta(f, "Come le tue: " + ", ".join(i["perche"][:3]), CINEMA, 11, wraplength=230).pack(pady=(2, 0))
            if i.get("trama"):
                etichetta(f, i["trama"][:200] + ("…" if len(i["trama"]) > 200 else ""), DIM, 11, wraplength=230,
                          justify="left").pack(padx=10, pady=(4, 4))
            az = ctk.CTkFrame(f, fg_color="transparent")
            az.pack(pady=(0, 10))
            voce = {"tipo": "film" if scelta == "Film" else "serie", "nome": i.get("nome") or i.get("titolo", ""),
                    "anno": i.get("anno"), "immagine": i.get("immagine"), "trama": i.get("trama", ""),
                    "url": i.get("url")}
            from core import da_vedere
            gia = da_vedere.contiene(voce)
            b = bottone_c(az, "✓ In lista" if gia else "+ Da vedere", None, primario=not gia, width=100, height=26)
            b.configure(command=lambda v=voce, b=b: (da_vedere.aggiungi(v), b.configure(text="✓ In lista")))
            b.pack(side="left", padx=3)
            if i.get("url"):
                bottone_c(az, "Scheda", lambda u=i["url"]: webbrowser.open(u), stile="fantasma", width=80, height=26
                          ).pack(side="left", padx=3)


# =========================================================================== avvisi in sottofondo
def avvia_controllo_uscite(app, primo=120_000, ogni=6 * 3600 * 1000):
    """Ogni 6 ore controlla se sono usciti episodi nuovi delle serie in libreria e manda una notifica."""
    def controlla():
        cartella = cartella_media()
        if cartella and os.path.isdir(cartella):
            def lavora():
                try:
                    analisi, film = media.analizza_libreria(cartella)
                    a = archivio(app)
                    if not a.in_corso:
                        a.analisi, a.film, a.quando = analisi, film, dt.datetime.now()
                    nuove = media.nuove_da_avvisare(analisi)
                    if nuove:
                        testo = "; ".join(f"{s} S{st:02d}E{n:02d}" for _, s, st, n, _ in nuove[:3]) + \
                                (f" e altri {len(nuove) - 3}" if len(nuove) > 3 else "")
                        app.notifica("Nuovi episodi usciti", testo)
                except Exception:
                    logging.exception("controllo uscite")
            threading.Thread(target=lavora, daemon=True).start()
        app.after(ogni, controlla)
    app.after(primo, controlla)


# =========================================================================== pulizia dopo la visione
class FinestraPulizia(ctk.CTkToplevel):
    """Episodi e film già visti: scegli cosa cancellare per recuperare spazio."""

    def __init__(self, app, voci):
        super().__init__(app)
        self.app = app
        self.title("Già visti: li cancello?")
        self.geometry(f"760x600+{app.winfo_rootx() + 200}+{app.winfo_rooty() + 80}")
        self.configure(fg_color=tema.BG)
        self.transient(app)
        self.voci = voci
        etichetta(self, "Hai già visto questi: li cancello per recuperare spazio?", TXT, 16, True).pack(
            anchor="w", padx=20, pady=(16, 2))
        etichetta(self, "Quelli con la spunta li hai finiti (su Jellyfin o segnati a mano). Quelli senza spunta li hai "
                        "aperti con un lettore del PC: controlla tu. Restano segnati come «visti» nella Libreria.",
                  DIM, 12, anchor="w", justify="left", wraplength=710).pack(anchor="w", padx=20)
        self.elenco = ctk.CTkScrollableFrame(self, fg_color=CARD, corner_radius=12, scrollbar_button_color=LINE2)
        self.elenco.pack(fill="both", expand=True, padx=20, pady=10)
        self.scelte = []
        gruppo = None
        for v in voci:
            if v["serie"] != gruppo:
                gruppo = v["serie"]
                sezione(self.elenco, gruppo).pack(anchor="w", padx=8, pady=(8, 2))
            var = ctk.BooleanVar(value=v["sicuro"])
            from core import pulizia_visti
            riga = ctk.CTkFrame(self.elenco, fg_color="transparent")
            riga.pack(fill="x", padx=6)
            ctk.CTkCheckBox(riga, text=v["titolo"], variable=var, fg_color=CINEMA, hover_color=CINEMA_H,
                            border_color=LINE2, text_color=TXT, font=font(12), command=self._totale).pack(side="left")
            etichetta(riga, pulizia_visti.gb(v["dimensione"]), DIM, 11).pack(side="right", padx=6)
            if not v["sicuro"]:
                etichetta(riga, v["fonte"], WARN, 11).pack(side="right", padx=6)
            self.scelte.append((v, var))
        sotto = ctk.CTkFrame(self, fg_color="transparent")
        sotto.pack(fill="x", padx=20, pady=(0, 14))
        self.cestino = ctk.BooleanVar(value=impostazioni.carica().get("pulizia_cestino", True))
        ctk.CTkCheckBox(sotto, text="Nel Cestino (si possono recuperare)", variable=self.cestino, fg_color=CINEMA,
                        hover_color=CINEMA_H, border_color=LINE2, text_color=TXT, font=font(12),
                        command=lambda: impostazioni.imposta("pulizia_cestino", self.cestino.get())).pack(side="left")
        self.b_canc = bottone_c(sotto, "Cancella", self.cancella, width=170)
        self.b_canc.pack(side="right")
        bottone_c(sotto, "Tienili, non chiedere più", self.tieni, primario=False, width=190).pack(side="right", padx=8)
        bottone_c(sotto, "Più tardi", self.destroy, stile="fantasma", width=90).pack(side="right")
        self._totale()
        self.after(200, self.lift)

    def _scelti(self):
        return [v for v, var in self.scelte if var.get()]

    def _totale(self):
        from core import pulizia_visti
        scelti = self._scelti()
        self.b_canc.configure(text=f"Cancella {len(scelti)} ({pulizia_visti.gb(sum(v['dimensione'] for v in scelti))})",
                              state="normal" if scelti else "disabled")

    def tieni(self):
        from core import pulizia_visti
        pulizia_visti.tieni([v["percorso"] for v in self._scelti()] or [v["percorso"] for v, _ in self.scelte])
        self.destroy()
        archivio(self.app).carica()

    def cancella(self):
        from core import pulizia_visti, streaming
        scelti = self._scelti()
        if not scelti:
            return
        if not self.cestino.get() and not messagebox.askyesno(
                APP, f"Cancello definitivamente {len(scelti)} file, senza passare dal Cestino?\nNon si potranno "
                     "recuperare.", parent=self):
            return
        self.b_canc.configure(state="disabled", text="Cancello…")
        cestino = self.cestino.get()

        def lavora():
            liberati, falliti = pulizia_visti.cancella(scelti, cestino, cartella_media(), logging.info)
            streaming.aggiorna_librerie()

            def fine():
                testo = f"Liberati {pulizia_visti.gb(liberati)}"
                if falliti:
                    testo += f" · {len(falliti)} non cancellati (forse aperti in un lettore)"
                if cestino and liberati:
                    testo += " · lo spazio torna libero quando svuoti il Cestino"
                self.app.stato(testo)
                if self.winfo_exists():
                    self.destroy()
                archivio(self.app).carica()
            self.app.after(0, fine)
        threading.Thread(target=lavora, daemon=True).start()


def controlla_pulizia(app):
    """Se ci sono file già visti, lo dico (al massimo ogni 6 ore) e apro la finestra per scegliere."""
    from core import pulizia_visti
    if not impostazioni.carica().get("pulizia_chiedi", True) or getattr(app, "_pulizia_aperta", False):
        return
    try:
        voci = pulizia_visti.da_avvisare(cartella_media())
    except Exception:
        logging.exception("pulizia visti")
        return
    if not voci:
        return
    peso = pulizia_visti.gb(sum(v["dimensione"] for v in voci))
    app.after(0, lambda: app.notifica("Già visti", f"{len(voci)} file che hai già visto occupano {peso}: "
                                                   "apri DeviceDesk per scegliere se cancellarli."))

    tutti = pulizia_visti.candidati(cartella_media()) or voci

    def apri():
        app._pulizia_aperta = True
        fin = FinestraPulizia(app, tutti)
        fin.bind("<Destroy>", lambda e: setattr(app, "_pulizia_aperta", False) if e.widget is fin else None)
    app.after(0, apri)


# =========================================================================== raccolta
class PaginaRaccolta(ctk.CTkFrame):
    """Prende episodi, film e anime da altre cartelle e li mette catalogati nella cartella dei film."""

    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.lavorando = False
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        testa = intestazione(self, "Raccolta", "Episodi, film e anime che arrivano da altre cartelle finiscono da soli "
                                               "nella tua cartella dei film, già catalogati.")
        testa.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        self.b_ora = bottone_c(testa.azioni, "📥  Raccogli ora", self.raccogli, width=150)
        self.b_ora.pack(side="right")
        self.auto = ctk.BooleanVar(value=impostazioni.carica().get("raccolta_auto", True))
        ctk.CTkCheckBox(testa.azioni, text="In automatico (ogni 10 min)", variable=self.auto, fg_color=CINEMA,
                        hover_color=CINEMA_H, border_color=LINE2, text_color=TXT, font=font(12),
                        command=lambda: impostazioni.imposta("raccolta_auto", self.auto.get())).pack(side="right",
                                                                                                    padx=14)
        self.area = ctk.CTkScrollableFrame(self, fg_color="transparent", scrollbar_button_color=LINE2)
        self.area.grid(row=1, column=0, sticky="nsew")
        self.area.grid_columnconfigure(0, weight=1)
        self.l_stato = etichetta(self, "", DIM, 12, anchor="w")
        self.l_stato.grid(row=2, column=0, sticky="ew", pady=(6, 0))
        self.mostra()

    # ------------------------------------------------------------------ disegno
    def mostra(self):
        from core import raccolta
        if not self.winfo_exists():
            return
        svuota(self.area)
        dest = cartella_media()
        r = 0
        # cartelle sorgente
        f = card(self.area, corner_radius=14)
        f.grid(row=r, column=0, sticky="ew", pady=(0, 10))
        r += 1
        etichetta(f, "Da dove prendo i file", TXT, 15, True).pack(anchor="w", padx=16, pady=(12, 0))
        etichetta(f, f"E li porto in {dest or '— scegli prima la cartella dei film (Libreria › Cartella…)'}, dentro "
                     "Serie TV, Anime e Film. «Sposta» li toglie da qui; «Copia» li lascia anche qui (meglio per i "
                     "torrent che continui a condividere).", DIM, 12, anchor="w", justify="left",
                  wraplength=900).pack(anchor="w", padx=16, pady=(2, 8))
        for c in raccolta.cartelle():
            riga = ctk.CTkFrame(f, fg_color=CARD2, corner_radius=10)
            riga.pack(fill="x", padx=12, pady=2)
            esiste = os.path.isdir(c["percorso"])
            etichetta(riga, ("📁  " if esiste else "⚠  ") + c["percorso"], TXT if esiste else WARN, 13,
                      anchor="w").pack(side="left", padx=10, pady=8)
            ctk.CTkButton(riga, text="✕", width=30, height=26, fg_color="transparent", hover_color=CARD,
                          text_color=DIM, command=lambda p=c["percorso"]: (raccolta.togli_cartella(p),
                                                                          self.mostra())).pack(side="right", padx=6)
            modo = ctk.CTkSegmentedButton(riga, values=["Sposta", "Copia"], height=26, font=font(12, True),
                                          selected_color=CINEMA, selected_hover_color=CINEMA_H, fg_color=CARD,
                                          unselected_color=CARD, text_color=TXT,
                                          command=lambda v, p=c["percorso"]: raccolta.aggiungi_cartella(
                                              p, "copia" if v == "Copia" else "sposta"))
            modo.set("Copia" if c.get("modo") == "copia" else "Sposta")
            modo.pack(side="right", padx=6)
        az = ctk.CTkFrame(f, fg_color="transparent")
        az.pack(fill="x", padx=12, pady=(6, 12))
        bottone_c(az, "+  Aggiungi cartella…", self.aggiungi, primario=False, width=180).pack(side="left")
        for p in raccolta.suggerite():
            bottone_c(az, f"+ {p}", lambda p=p: (raccolta.aggiungi_cartella(
                p, "copia" if "qbittorrent" in p.lower() or "torrent" in p.lower() else "sposta"), self.mostra()),
                stile="fantasma", width=60).pack(side="left", padx=6)

        # da controllare
        st = raccolta.stato()
        dubbi = [v for v in st["da_controllare"].values() if os.path.exists(v["sorgente"])]
        if dubbi:
            f = card(self.area, corner_radius=14)
            f.grid(row=r, column=0, sticky="ew", pady=(0, 10))
            r += 1
            t = ctk.CTkFrame(f, fg_color="transparent")
            t.pack(fill="x", padx=16, pady=(12, 4))
            etichetta(t, "Da controllare", TXT, 15, True).pack(side="left")
            pillola(t, str(len(dubbi)), WARN).pack(side="left", padx=8)
            etichetta(f, "Non sono sicuro di questi: non li sposto finché non me lo dici tu.", DIM, 12,
                      anchor="w").pack(anchor="w", padx=16, pady=(0, 6))
            for v in sorted(dubbi, key=lambda x: x["rel"].lower())[:60]:
                self._riga_dubbio(f, v)
            ctk.CTkFrame(f, height=8, fg_color="transparent").pack()

        # ultimi arrivi
        storico = list(reversed(st["storico"]))[:40]
        f = card(self.area, corner_radius=14)
        f.grid(row=r, column=0, sticky="ew", pady=(0, 10))
        etichetta(f, "Ultimi arrivi", TXT, 15, True).pack(anchor="w", padx=16, pady=(12, 6))
        if not storico:
            etichetta(f, "Ancora niente. Aggiungi una cartella e premi «Raccogli ora».", DIM, 12).pack(
                anchor="w", padx=16, pady=(0, 12))
        for o in storico:
            riga = ctk.CTkFrame(f, fg_color="transparent")
            riga.pack(fill="x", padx=12, pady=1)
            icona = "📋" if o["modo"] == "copia" else "➜"
            etichetta(riga, f"{icona}  {o['nuovo']}", TXT, 12, anchor="w").pack(side="left", padx=4)
            etichetta(riga, o["quando"], DIM, 11).pack(side="left", padx=8)
            bottone_c(riga, "Annulla", lambda o=o: self._annulla(o), stile="fantasma", width=80,
                      height=24).pack(side="right")
        ctk.CTkFrame(f, height=8, fg_color="transparent").pack()

    def _riga_dubbio(self, master, v):
        from core import raccolta
        riga = ctk.CTkFrame(master, fg_color=CARD2, corner_radius=10)
        riga.pack(fill="x", padx=12, pady=2)
        sx = ctk.CTkFrame(riga, fg_color="transparent")
        sx.pack(side="left", fill="x", expand=True, padx=10, pady=6)
        etichetta(sx, v["rel"], TXT, 12, True, anchor="w", wraplength=620, justify="left").pack(anchor="w")
        if v.get("nuovo"):
            etichetta(sx, f"→ {v['nuovo']}", ACC, 12, anchor="w", wraplength=620, justify="left").pack(anchor="w")
        etichetta(sx, v.get("motivo", ""), WARN, 11, anchor="w").pack(anchor="w")
        dx = ctk.CTkFrame(riga, fg_color="transparent")
        dx.pack(side="right", padx=8)
        if v.get("nuovo"):
            bottone_c(dx, "Va bene", lambda: self._lavora(lambda: raccolta.conferma(v), "Sposto…"), width=90,
                      height=26).pack(side="left", padx=2)
        if v.get("tipo") == "episodio":
            bottone_c(dx, "Nome serie…", lambda: self._correggi(v), primario=False, width=110,
                      height=26).pack(side="left", padx=2)
        bottone_c(dx, "Lascia stare", lambda: (raccolta.ignora(v), self.mostra()), stile="fantasma", width=100,
                  height=26).pack(side="left", padx=2)

    # ------------------------------------------------------------------ azioni
    def aggiungi(self):
        from core import raccolta
        c = filedialog.askdirectory(title="Cartella da cui prendere episodi, film e anime")
        if not c:
            return
        dest = cartella_media()
        if dest and os.path.normcase(os.path.abspath(c)).startswith(os.path.normcase(os.path.abspath(dest))):
            messagebox.showwarning(APP, "Questa è già (dentro) la cartella dei film: scegline un'altra.")
            return
        raccolta.aggiungi_cartella(c, "copia" if "torrent" in c.lower() else "sposta")
        self.mostra()

    def _correggi(self, v):
        from core import raccolta
        d = ctk.CTkInputDialog(text=f"Come si chiama la serie?\n{v['rel']}", title="Nome della serie")
        nome = (d.get_input() or "").strip()
        if nome:
            raccolta.rinomina_serie(v, nome)
            self.raccogli()

    def _annulla(self, o):
        from core import raccolta
        try:
            raccolta.annulla(o)
            self.app.stato("Annullato: " + o["nuovo"])
        except OSError as exc:
            messagebox.showerror(APP, f"Non riesco a rimetterlo a posto: {exc}")
        self.mostra()
        archivio(self.app).carica()

    def _lavora(self, fn, testo):
        if self.lavorando:
            return
        self.lavorando = True
        self.l_stato.configure(text=testo)

        def lavora():
            try:
                fatti = fn() or []
                self.after(0, lambda: self._finito(fatti, None))
            except Exception as exc:
                logging.exception("raccolta")
                self.after(0, lambda: self._finito([], exc))
        threading.Thread(target=lavora, daemon=True).start()

    def _finito(self, fatti, errore):
        self.lavorando = False
        if errore:
            self.l_stato.configure(text=f"Errore: {errore}")
        else:
            self.l_stato.configure(text=f"Fatto: {len(fatti)} file portati nella cartella dei film." if fatti else
                                   "Niente di nuovo da portare.")
        if fatti:
            dopo_raccolta(self.app, fatti, avvisa=False)
        self.mostra()

    def raccogli(self):
        from core import raccolta
        dest = cartella_media()
        if not dest or not os.path.isdir(dest):
            messagebox.showinfo(APP, "Scegli prima la cartella dei film (Libreria › Cartella…).")
            return

        def log(t):
            self.after(0, lambda: self.l_stato.configure(text=t) if self.winfo_exists() else None)

        def fn():
            return raccolta.raccogli(dest, log)[0]
        self._lavora(fn, "Cerco file nuovi nelle cartelle…")


def _riassunto(fatti):
    nomi = []
    for v in fatti:
        if v.get("tipo") == "episodio" and v.get("serie"):
            nomi.append(f"{v['serie']} S{v['stagione']:02d}E{v['episodio']:02d}")
        else:
            nomi.append(os.path.splitext(os.path.basename(v["nuovo"]))[0])
    return ", ".join(nomi[:3]) + (f" e altri {len(nomi) - 3}" if len(nomi) > 3 else "")


def dopo_raccolta(app, fatti, avvisa=True):
    """Dopo aver portato file nuovi: Jellyfin li vede subito, la libreria si aggiorna, arriva un avviso."""
    from core import streaming
    threading.Thread(target=streaming.aggiorna_librerie, daemon=True).start()
    archivio(app).carica()
    if avvisa:
        app.notifica("Nuovi arrivi nella libreria", _riassunto(fatti))


def avvia_raccolta_automatica(app, primo=90_000, ogni=10 * 60 * 1000):
    """Ogni 10 minuti guarda le cartelle e porta i file nuovi (solo quelli sicuri)."""
    def controlla():
        from core import raccolta
        dest = cartella_media()
        pg = app.pagine.get("raccolta") if hasattr(app.pagine, "get") else None
        if (impostazioni.carica().get("raccolta_auto", True) and raccolta.cartelle() and dest
                and os.path.isdir(dest) and not (pg and pg.lavorando)):
            def lavora():
                try:
                    prima = len(raccolta.stato()["da_controllare"])
                    fatti, dubbi = raccolta.raccogli(dest, logging.info)
                    if fatti:
                        app.after(0, lambda: dopo_raccolta(app, fatti))
                    if len(dubbi) > prima:
                        app.after(0, lambda: app.notifica("Raccolta: da controllare",
                                                          f"{len(dubbi) - prima} file nuovi aspettano una conferma"))
                    if pg and (fatti or len(dubbi) != prima):
                        app.after(0, pg.mostra)
                except Exception:
                    logging.exception("raccolta automatica")
            threading.Thread(target=lavora, daemon=True).start()
        app.after(ogni, controlla)
    app.after(primo, controlla)


# =========================================================================== TV e streaming
class PaginaStreaming(ctk.CTkFrame):
    """Jellyfin sul PC, app sulla TV, risveglio dal riposo e PC sveglio mentre si guarda."""

    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        testa = intestazione(self, "TV e streaming", "Guarda la tua libreria sulla TV. Il PC può stare a riposo: "
                                                    "quando apri Jellyfin sulla TV si sveglia da solo.")
        testa.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        bottone_c(testa.azioni, "⟳  Ricontrolla", self.controlla, primario=False, width=130).pack(side="right")
        self.area = ctk.CTkScrollableFrame(self, fg_color="transparent", scrollbar_button_color=LINE2)
        self.area.grid(row=1, column=0, sticky="nsew")
        self.area.grid_columnconfigure(0, weight=1)
        self.controlla()

    def _passo(self, r, numero, titolo, stato, colore, testo, pulsanti=()):
        f = card(self.area, corner_radius=12)
        f.grid(row=r, column=0, sticky="ew", pady=4)
        f.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(f, text=str(numero), width=34, height=34, corner_radius=17, fg_color=tema.tinta(colore, .2),
                     text_color=colore, font=font(15, True)).grid(row=0, column=0, rowspan=2, padx=14, pady=12, sticky="n")
        riga = ctk.CTkFrame(f, fg_color="transparent")
        riga.grid(row=0, column=1, sticky="ew", pady=(12, 0))
        etichetta(riga, titolo, TXT, 15, True).pack(side="left")
        pillola(riga, stato, colore).pack(side="left", padx=10)
        etichetta(f, testo, DIM, 12, anchor="w", justify="left", wraplength=880).grid(row=1, column=1, sticky="w",
                                                                                       pady=(2, 12))
        if pulsanti:
            az = ctk.CTkFrame(f, fg_color="transparent")
            az.grid(row=0, column=2, rowspan=2, padx=12)
            for testo_b, cmd, primario in pulsanti:
                bottone_c(az, testo_b, cmd, primario=primario, width=200).pack(pady=2)
        return f

    def rete_privata(self):
        from core import streaming
        self.app.stato("Segno la rete di casa come privata… conferma la richiesta di Windows")

        def lavora():
            esito = streaming.esegui_come_amministratore(streaming.script_rete_privata(), timeout=120)
            self.after(0, lambda: (self.app.stato("Rete di casa: privata" if "privata=" in (esito or "")
                                                  else "Non sono riuscito a cambiare il tipo di rete"),
                                   self.controlla()))
        threading.Thread(target=lavora, daemon=True).start()

    def controlla(self):
        svuota(self.area)
        vuoto(self.area, "📺", "Controllo PC, Jellyfin e scheda di rete…", "").grid(row=0, column=0, pady=60)
        from core import streaming

        def lavora():
            stato = {"installato": bool(streaming.percorso_jellyfin()), "info": streaming.in_esecuzione(),
                     "scheda": streaming.scheda_di_rete(), "riposo": streaming.stati_riposo(),
                     "ip": streaming.ip_locale(), "profilo": streaming.profilo_rete()}
            self.after(0, lambda: self._mostra(stato))
        threading.Thread(target=lavora, daemon=True).start()

    def _mostra(self, st):
        from core import streaming
        if not self.winfo_exists():
            return
        svuota(self.area)
        imp = impostazioni.carica()
        info = st["info"]
        indirizzo = f"http://{st['ip']}:{streaming.PORTA}"
        # 1. server
        if info and info.get("StartupWizardCompleted") and imp.get("jellyfin_token"):
            self._passo(0, 1, "Jellyfin sul PC", "pronto", ACC,
                        f"Server attivo all'indirizzo {indirizzo}  ·  utente «{imp.get('jellyfin_utente')}»  ·  password "
                        f"«{imp.get('jellyfin_password', '—')}»\nLibrerie: Serie TV, Anime e Film dalla cartella "
                        f"{cartella_media()}. Le aggiorno da solo quando aggiungi file.",
                        [("Apri Jellyfin", lambda: webbrowser.open(indirizzo), False),
                         ("Aggiorna librerie", streaming.aggiorna_librerie, False)])
        else:
            testo = ("Jellyfin è installato ma non configurato." if st["installato"] else
                     "Installo Jellyfin (gratuito) e lo configuro in italiano con le tue cartelle Serie TV, Anime e Film. "
                     "Windows chiederà una conferma come amministratore.")
            self._passo(0, 1, "Jellyfin sul PC", "da fare", WARN, testo,
                        [("Installa e configura", self.prepara, True)])
        # 2. TV
        testo_tv = ("Sulla TV: Home › App › cerca «Jellyfin» › Installa. Aprila: il server «PC di casa» compare da solo "
                    f"(se no scrivi {indirizzo}). Entra con l'utente e la password del passo 1.")
        if st.get("profilo") == "Public":
            self._passo(1, 2, "App sulla TV Samsung", "rete pubblica", BAD,
                        "Windows considera «pubblica» la rete di casa e blocca la TV (errore di connessione). "
                        "Va segnata come rete privata: Windows chiederà una conferma come amministratore.\n" + testo_tv,
                        [("Rendi privata la rete", self.rete_privata, True)])
        else:
            self._passo(1, 2, "App sulla TV Samsung", "sulla TV", CINEMA, testo_tv)
        # 3. risveglio
        sc = st["scheda"]
        if not sc:
            self._passo(2, 3, "Risveglio dal riposo", "nessun cavo", BAD,
                        "Non trovo una scheda di rete collegata col cavo: il risveglio dalla TV funziona solo via cavo.")
        else:
            attivo = sc.get("wol_magic") == "Enabled" and sc.get("sveglia_attiva")
            mac = (sc.get("mac") or "").replace("-", ":")
            testo = (f"Scheda: {sc.get('descrizione')} ({sc.get('velocita')})  ·  MAC {mac}\n"
                     + ("La TV da sola non sveglia il PC: lo svegli tu dal telefono con un'app «Wake On LAN» (meglio il "
                        f"widget sulla schermata home): MAC {mac}, indirizzo {st['ip'].rsplit('.', 1)[0]}.255, porta 9. "
                        "Poi apri Jellyfin "
                        "sulla TV. In automatico: SmartThings con il driver «Virtual WOL Switch» e la routine «quando la "
                        "TV si accende → sveglia il PC»." if attivo else "Va attivato il risveglio dalla rete su questa scheda. ")
                     + "\nSe non si sveglia: nel BIOS «Resume By PCI-E Device» su Enabled ed «ErP Ready» su Disabled "
                       "(nomi MSI; su altre schede «Power On by PCI-E» / «Wake on PCIe»)."
                     + ("\nAttenzione: è una scheda USB, il risveglio dipende dalla porta USB." if sc.get("usb") else ""))
            if "S0" in st["riposo"] and "S3" not in st["riposo"]:
                testo += "\nQuesto PC usa il «Modern Standby»: a riposo resta collegato alla rete e risponde da solo."
            self._passo(2, 3, "Risveglio dal riposo", "attivo" if attivo else "da attivare", ACC if attivo else WARN, testo,
                        [("Il PC non si sospende?", self.sblocca_sospensione, False)] if attivo else
                        [("Attiva il risveglio", self.prepara, True)])
        # 4. riposo e sveglio durante la visione
        f = self._passo(3, 4, "Riposo automatico", "consigliato", CINEMA,
                        "Il PC va a riposo da solo dopo un po' che non lo usi, e DeviceDesk lo tiene sveglio finché stai "
                        "guardando qualcosa sulla TV.")
        riga = ctk.CTkFrame(f, fg_color="transparent")
        riga.grid(row=2, column=1, sticky="w", pady=(0, 12))
        etichetta(riga, "Riposo dopo", DIM, 12).pack(side="left")
        scelta = ctk.CTkSegmentedButton(riga, values=["15 min", "30 min", "60 min", "Mai"], height=28, font=font(12, True),
                                        selected_color=CINEMA, selected_hover_color=CINEMA_H, fg_color=CARD2,
                                        unselected_color=CARD2, text_color=TXT,
                                        command=lambda v: (streaming.imposta_riposo(0 if v == "Mai" else int(v.split()[0])),
                                                           impostazioni.imposta("riposo_min", v),
                                                           self.app.stato(f"Riposo automatico: {v}")))
        scelta.pack(side="left", padx=8)
        scelta.set(imp.get("riposo_min", "30 min"))
        sveglio = ctk.BooleanVar(value=imp.get("sveglio_streaming", True))
        ctk.CTkCheckBox(riga, text="Tienilo sveglio mentre guardo", variable=sveglio, fg_color=CINEMA,
                        hover_color=CINEMA_H, border_color=LINE2, text_color=TXT, font=font(12),
                        command=lambda: impostazioni.imposta("sveglio_streaming", sveglio.get())).pack(side="left", padx=16)
        riga2 = ctk.CTkFrame(f, fg_color="transparent")
        riga2.grid(row=3, column=1, sticky="w", pady=(0, 12))
        dormi = ctk.BooleanVar(value=imp.get("torna_a_dormire", True))
        ctk.CTkCheckBox(riga2, text="Se si sveglia e nessuno lo usa, torna a dormire dopo", variable=dormi,
                        fg_color=CINEMA, hover_color=CINEMA_H, border_color=LINE2, text_color=TXT, font=font(12),
                        command=lambda: impostazioni.imposta("torna_a_dormire", dormi.get())).pack(side="left")
        attesa = ctk.CTkSegmentedButton(riga2, values=["3 min", "5 min", "10 min"], height=28, font=font(12, True),
                                        selected_color=CINEMA, selected_hover_color=CINEMA_H, fg_color=CARD2,
                                        unselected_color=CARD2, text_color=TXT,
                                        command=lambda v: impostazioni.imposta("torna_a_dormire_min", v))
        attesa.pack(side="left", padx=8)
        attesa.set(imp.get("torna_a_dormire_min", "5 min"))
        # 5. riserva
        mac = (sc or {}).get("mac", "")
        self._passo(4, 5, "Se il PC non si sveglia", "riserva", DIM,
                    "Le serie sono anche sul S24 Ultra (sezione «Al telefono» o con l'app Findroid): le guardi lì "
                    "e, se vuoi, le mandi sulla TV con Smart View.")

    def sblocca_sospensione(self):
        """Se «Sospendi» spegne solo lo schermo: trovo il programma che la blocca e dico a Windows di ignorarlo."""
        from core import streaming
        self.app.stato("Cerco chi blocca la sospensione… conferma la richiesta di Windows")

        def lavora():
            try:
                esito = streaming.esegui_come_amministratore(streaming.script_blocchi_sospensione(), timeout=120)
            except Exception as exc:
                esito = f"errore={exc}"
            ignorati = [r.split("=", 1)[1] for r in (esito or "").splitlines() if r.startswith("ignorato=")]
            testo = ("Sistemato: Windows ora ignora " + ", ".join(ignorati) + ". Prova a sospendere il PC." if ignorati
                     else "Nessun programma blocca la sospensione adesso. Se le ventole restano accese, riprova "
                          "mentre succede.")
            self.after(0, lambda: messagebox.showinfo(APP, testo))
        threading.Thread(target=lavora, daemon=True).start()

    def prepara(self):
        from core import streaming
        cart = cartella_media()
        if not cart or not os.path.isdir(cart):
            return messagebox.showinfo(APP, "Scegli prima la cartella dei film e delle serie (pagina Libreria).")
        self.app.stato("Preparo Jellyfin e il risveglio dalla rete…")

        def lavora():
            try:
                installer = None
                if not streaming.percorso_jellyfin():
                    installer = streaming.scarica_installer(self.app.stato)
                sc = streaming.scheda_di_rete()
                self.app.stato("Windows ti chiede la conferma come amministratore…")
                esito = streaming.esegui_come_amministratore(
                    streaming.script_preparazione(installer, sc.get("nome") if sc else None, cart))
                logging.info("preparazione streaming: %s", esito)
                self.app.stato("Avvio Jellyfin…")
                if not streaming.avvia_server():
                    raise RuntimeError("Jellyfin non parte: riavvia il PC e premi «Ricontrolla».")
                streaming.configura(cart, self.app.stato)
                self.app.notifica("TV e streaming pronto", "Ora installa l'app Jellyfin sulla TV.")
            except Exception as exc:
                logging.exception("prepara streaming")
                self.app.stato(f"Non completato: {exc}")
            finally:
                self.after(0, self.controlla)
        threading.Thread(target=lavora, daemon=True).start()


def avvia_guardiano_streaming(app):
    """Ogni minuto: se si sta guardando qualcosa da Jellyfin, il PC non va a riposo."""
    from core import streaming
    stato = {"sveglio": False}

    stato["ultimo"] = time.time()
    stato["risveglio"] = None

    def torna_a_dormire():
        """Se il PC si è svegliato (per esempio accendendo la TV) e per qualche minuto nessuno lo usa né apre Jellyfin,
        lo rimetto in sospensione senza aspettare il riposo normale."""
        adesso = time.time()
        if adesso - stato["ultimo"] > 150:   # il controllo ogni minuto è saltato: il PC dormiva
            stato["risveglio"] = adesso
            stato["usato"] = False
        stato["ultimo"] = adesso
        r = stato.get("risveglio")
        if not r or stato.get("usato"):
            return
        da_quando = adesso - r
        if streaming.secondi_inattivo() < da_quando - 5 or streaming.qualcuno_su_jellyfin():
            stato["usato"] = True   # qualcuno l'ha usato: da qui vale il riposo normale
            return
        pg = app.pagine.get("raccolta") if hasattr(app.pagine, "get") else None
        minuti = int(str(impostazioni.carica().get("torna_a_dormire_min", "5")).split()[0])
        if da_quando >= minuti * 60 and not (pg and pg.lavorando):
            stato["risveglio"] = None
            logging.info("risvegliato e non usato: torno in sospensione")
            app.after(0, streaming.sospendi)

    def controlla():
        def lavora():
            if impostazioni.carica().get("torna_a_dormire", True):
                try:
                    torna_a_dormire()
                except Exception:
                    logging.exception("torna a dormire")
            guardando = impostazioni.carica().get("sveglio_streaming", True) and streaming.sta_guardando()
            stato["giri"] = stato.get("giri", 0) + 1
            if (stato["sveglio"] and not guardando) or stato["giri"] % 10 == 0:
                archivio(app).aggiorna_visti()   # hai appena finito di guardare (o ogni 10 minuti)
            if guardando != stato["sveglio"]:
                stato["sveglio"] = guardando
                app.after(0, lambda: streaming.tieni_sveglio(guardando))   # va chiamato dal thread principale
        threading.Thread(target=lavora, daemon=True).start()
        app.after(60_000, controlla)
    app.after(30_000, controlla)
