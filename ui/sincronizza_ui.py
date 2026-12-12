"""Finestre della pagina Sincronizza: scelta della cartella sul telefono e anteprima di serie TV e film ordinati."""

import logging
import os
import posixpath
import threading
from tkinter import messagebox

import customtkinter as ctk

from core import catalogo, sincronizza
from ui import tema
from ui.tema import ACC, CARD, CARD2, DIM, LINE2, PRIM, TXT, WARN, bottone, card, etichetta, font, sezione

APP = "DeviceDesk"
RADICE = "/sdcard"


def svuota(w):
    for c in w.winfo_children():
        c.destroy()


class FinestraCartelleTel(ctk.CTkToplevel):
    """Sfoglia le cartelle del telefono e ne sceglie una."""

    def __init__(self, master, seriale, partenza, scegli):
        super().__init__(master)
        self.title("Cartella sul telefono")
        self.geometry("560x620")
        self.configure(fg_color=tema.BG)
        self.seriale, self.scegli = seriale, scegli
        self.percorso = partenza if partenza.startswith(RADICE) else RADICE
        testa = ctk.CTkFrame(self, fg_color="transparent")
        testa.pack(fill="x", padx=16, pady=(14, 6))
        bottone(testa, "⬆", self.su, primario=False, width=40, height=32).pack(side="left")
        self.l_perc = etichetta(testa, "", TXT, 13, True, anchor="w")
        self.l_perc.pack(side="left", padx=10, fill="x", expand=True)
        self.lista = ctk.CTkScrollableFrame(self, fg_color=CARD, corner_radius=12, scrollbar_button_color=LINE2)
        self.lista.pack(fill="both", expand=True, padx=16)
        sotto = ctk.CTkFrame(self, fg_color="transparent")
        sotto.pack(fill="x", padx=16, pady=12)
        bottone(sotto, "+  Nuova cartella", self.nuova, primario=False, width=150).pack(side="left")
        bottone(sotto, "Usa questa cartella", self.usa, width=170).pack(side="right")
        self.after(200, self.lift)
        self.vai(self.percorso)

    def vai(self, percorso):
        self.percorso = percorso.rstrip("/") or RADICE
        self.l_perc.configure(text=self.percorso.replace(RADICE, "Memoria del telefono", 1))
        svuota(self.lista)
        etichetta(self.lista, "Leggo…", DIM, 12).pack(anchor="w", padx=10, pady=8)

        def lavora():
            try:
                nomi = sincronizza.sottocartelle(self.seriale, self.percorso)
                self.after(0, lambda: self._mostra(nomi))
            except Exception as exc:
                logging.exception("cartelle telefono")
                self.after(0, lambda m=str(exc): self._mostra([], m))
        threading.Thread(target=lavora, daemon=True).start()

    def _mostra(self, nomi, errore=None):
        if not self.winfo_exists():
            return
        svuota(self.lista)
        if errore or not nomi:
            etichetta(self.lista, errore or "Nessuna sottocartella: puoi usare questa o crearne una nuova.", DIM, 12,
                      wraplength=480, justify="left").pack(anchor="w", padx=10, pady=8)
        for n in nomi:
            ctk.CTkButton(self.lista, text=f"📁  {n}", anchor="w", height=34, corner_radius=8, fg_color="transparent",
                          hover_color=CARD2, text_color=TXT, font=font(13),
                          command=lambda n=n: self.vai(posixpath.join(self.percorso, n))).pack(fill="x", padx=4, pady=1)

    def su(self):
        if self.percorso != RADICE:
            self.vai(posixpath.dirname(self.percorso))

    def nuova(self):
        nome = (ctk.CTkInputDialog(title="Nuova cartella", text="Nome della nuova cartella:").get_input() or "").strip()
        nome = nome.replace("/", "-").strip(". ")
        if not nome:
            return
        p = posixpath.join(self.percorso, nome)
        threading.Thread(target=lambda: (sincronizza.crea_cartella(self.seriale, p), self.after(0, lambda: self.vai(p))),
                         daemon=True).start()

    def usa(self):
        self.scegli(self.percorso)
        self.destroy()


class FinestraAnteprima(ctk.CTkToplevel):
    """Come verranno chiamati e ordinati i file sul telefono (serie per stagione, film)."""

    def __init__(self, master, cartella_pc, titoli, log, online=True):
        super().__init__(master)
        self.title("Anteprima: serie TV e film")
        self.geometry("980x720")
        self.configure(fg_color=tema.BG)
        self.cartella, self.log = cartella_pc, log
        locali = sincronizza.elenco_locale(cartella_pc)
        self.mappa = catalogo.nuovi_nomi_cartella(cartella_pc, list(locali), titoli, online)
        serie, film, invariati = catalogo.riassunto(self.mappa)
        verifica = catalogo.controlla_online(list(serie)) if online and serie else {}
        episodi = sum(sum(s.values()) for s in serie.values())
        etichetta(self, f"{len(serie)} serie ({episodi} episodi)  ·  {film} film  ·  {invariati} file lasciati come sono",
                  TXT, 15, True).pack(anchor="w", padx=18, pady=(14, 2))
        etichetta(self, "Così finiranno sul telefono. ✓ = serie confermata online (TVmaze), ⚠ = nome da controllare. "
                        "I file del PC non vengono toccati, a meno che tu prema «Riordina anche sul PC».", DIM, 12,
                  wraplength=900, justify="left").pack(anchor="w", padx=18)
        corpo = ctk.CTkFrame(self, fg_color="transparent")
        corpo.pack(fill="both", expand=True, padx=18, pady=10)
        corpo.grid_columnconfigure(1, weight=1)
        corpo.grid_rowconfigure(0, weight=1)

        sx = ctk.CTkScrollableFrame(corpo, fg_color=CARD, corner_radius=12, width=260, scrollbar_button_color=LINE2)
        sx.grid(row=0, column=0, sticky="nsw", padx=(0, 10))
        sezione(sx, "Serie TV").pack(anchor="w", padx=8, pady=(8, 2))
        if not serie:
            etichetta(sx, "Nessuna serie riconosciuta.", DIM, 12).pack(anchor="w", padx=8)
        for nome, stagioni in serie.items():
            esito = verifica.get(nome)
            segno = "  ✓" if esito else "  ⚠ non trovata online" if esito == "" else ""
            etichetta(sx, nome + segno, WARN if esito == "" else TXT, 13, True, anchor="w", wraplength=230,
                      justify="left").pack(anchor="w", padx=8, pady=(6, 0))
            for st, n in stagioni.items():
                etichetta(sx, f"   {st}  ·  {n} episodi" if n != 1 else f"   {st}  ·  1 episodio", DIM, 12).pack(anchor="w", padx=8)
        if film:
            sezione(sx, f"Film: {film}").pack(anchor="w", padx=8, pady=(12, 2))

        dx = ctk.CTkTextbox(corpo, fg_color=CARD, corner_radius=12, font=("Consolas", 12), text_color=TXT, wrap="none")
        dx.grid(row=0, column=1, sticky="nsew")
        righe = []
        for vecchio, nuovo in sorted(self.mappa.items(), key=lambda kv: kv[1].lower()):
            if vecchio != nuovo:
                righe.append(f"{nuovo}\n      ← {vecchio}")
        dx.insert("1.0", "\n".join(righe) or "Nessun file da rinominare: non ho riconosciuto serie o film.")
        dx.configure(state="disabled")

        sotto = ctk.CTkFrame(self, fg_color="transparent")
        sotto.pack(fill="x", padx=18, pady=(0, 14))
        etichetta(sotto, "I file non riconosciuti (video personali, documenti) restano con il loro nome.", DIM, 12
                  ).pack(side="left")
        bottone(sotto, "Chiudi", self.destroy, width=100).pack(side="right")
        self.b_pc = bottone(sotto, "Riordina anche sul PC", self.riordina_pc, primario=False, width=190)
        self.b_pc.pack(side="right", padx=6)
        if os.path.exists(os.path.join(cartella_pc, ".devicedesk_rinomina.json")):
            bottone(sotto, "Annulla il riordino del PC", self.annulla_pc, stile="fantasma", width=200
                    ).pack(side="right", padx=6)
        self.after(200, self.lift)

    def riordina_pc(self):
        n = sum(1 for a, b in self.mappa.items() if a != b)
        if not n or not messagebox.askyesno(APP, f"Rinomino e sposto {n} file dentro:\n{self.cartella}\n\n"
                                                 "Potrai annullare con «Annulla il riordino del PC».\nProcedo?",
                                            parent=self):
            return
        try:
            catalogo.riordina_pc(self.cartella, self.mappa, self.log)
        except OSError as exc:
            return messagebox.showerror(APP, f"Riordino non completato: {exc}", parent=self)
        self.destroy()

    def annulla_pc(self):
        try:
            catalogo.annulla_riordino(self.cartella, self.log)
        except (OSError, ValueError) as exc:
            return messagebox.showerror(APP, f"Non riesco ad annullare: {exc}", parent=self)
        self.destroy()
