"""Finestre della pagina Sincronizza: scelta della cartella sul telefono e anteprima di serie TV e film ordinati."""

import logging
import os
import posixpath
import threading
from tkinter import messagebox

import customtkinter as ctk

from core import catalogo, sincronizza
from ui import tema
from ui.tema import ACC, CARD, CARD2, DIM, LINE2, PRIM, TXT, WARN, bottone, campo, card, etichetta, font, sezione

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
    """Anteprima dei nomi nuovi, divisi per serie. Si rinomina solo ciò che è spuntato:
    i nomi verificati online sono già spuntati, quelli dubbi no. Le scelte vengono ricordate."""

    def __init__(self, master, cartella_pc, titoli, log, online=True):
        super().__init__(master)
        self.title("Anteprima: serie TV, anime e film")
        self.geometry("1100x760")
        self.configure(fg_color=tema.BG)
        self.cartella, self.titoli, self.log = cartella_pc, titoli, log
        self.voci, self.spunte, self.nomi_serie = [], {}, {}
        self.l_ries = etichetta(self, "Controllo i nomi online…", TXT, 15, True)
        self.l_ries.pack(anchor="w", padx=18, pady=(14, 2))
        etichetta(self, "Si rinominano SOLO i file spuntati. Sono già spuntati quelli verificati online (serie, stagione "
                        "ed episodio esistono davvero). Quelli «da controllare» li spunti tu se sono giusti. Il nome di "
                        "una serie si corregge scrivendolo nel suo riquadro. Le scelte vengono ricordate.", DIM, 12,
                  wraplength=1040, justify="left").pack(anchor="w", padx=18)
        self.lista = ctk.CTkScrollableFrame(self, fg_color=CARD, corner_radius=12, scrollbar_button_color=LINE2)
        self.lista.pack(fill="both", expand=True, padx=18, pady=10)
        self.lista.grid_columnconfigure(0, weight=1)
        sotto = ctk.CTkFrame(self, fg_color="transparent")
        sotto.pack(fill="x", padx=18, pady=(0, 14))
        bottone(sotto, "Chiudi", self.destroy, primario=False, width=100).pack(side="right")
        self.b_salva = bottone(sotto, "Salva le scelte", self.salva, width=150, state="disabled")
        self.b_salva.pack(side="right", padx=6)
        self.b_pc = bottone(sotto, "Salva e riordina anche sul PC", self.riordina_pc, primario=False, width=230,
                            state="disabled")
        self.b_pc.pack(side="right", padx=6)
        if os.path.exists(os.path.join(cartella_pc, ".devicedesk_rinomina.json")):
            bottone(sotto, "Annulla il riordino del PC", self.annulla_pc, stile="fantasma", width=200
                    ).pack(side="left")
        self.after(200, self.lift)
        threading.Thread(target=self._calcola, daemon=True).start()

    def _calcola(self):
        from core import media
        try:
            voci = media.verifica_nomi(self.cartella, titoli=self.titoli)
        except Exception as exc:
            logging.exception("verifica nomi")
            return self.after(0, lambda m=str(exc): self.l_ries.configure(text=f"Controllo non riuscito: {m}"))
        self.after(0, lambda: self._mostra(voci))

    def _mostra(self, voci):
        from core import media
        if not self.winfo_exists():
            return
        self.voci = voci
        svuota(self.lista)
        sicuri = sum(1 for v in voci if v["stato"] == media.SICURO)
        dubbi = sum(1 for v in voci if v["stato"] == media.CONTROLLARE)
        esclusi = sum(1 for v in voci if v["stato"] == media.ESCLUSO)
        self.l_ries.configure(text=f"{sicuri} verificati  ·  {dubbi} da controllare  ·  {esclusi} lasciati come sono")
        gruppi = {}
        for v in voci:
            gruppi.setdefault(v.get("serie") or "Film", []).append(v)
        ordine = sorted(gruppi, key=lambda g: (g == "Film", not any(x["stato"] == media.CONTROLLARE for x in gruppi[g]),
                                               g.lower()))
        r = 0
        for g in ordine:
            elenco = gruppi[g]
            dubbio = any(x["stato"] == media.CONTROLLARE for x in elenco)
            testa = ctk.CTkFrame(self.lista, fg_color=CARD2, corner_radius=10)
            testa.grid(row=r, column=0, sticky="ew", padx=6, pady=(10, 2))
            r += 1
            if g == "Film":
                etichetta(testa, "FILM", TXT, 13, True).pack(side="left", padx=12, pady=8)
            else:
                etichetta(testa, "Serie", DIM, 12).pack(side="left", padx=(12, 6), pady=8)
                var = ctk.StringVar(value=g)
                campo(testa, textvariable=var, width=320, height=30).pack(side="left")
                self.nomi_serie[g] = var
                etichetta(testa, "⚠ da controllare" if dubbio else "✓ verificata online", WARN if dubbio else ACC, 12,
                          True).pack(side="left", padx=10)
            for v in sorted(elenco, key=lambda x: x["nuovo"].lower()):
                riga = ctk.CTkFrame(self.lista, fg_color="transparent")
                riga.grid(row=r, column=0, sticky="ew", padx=14)
                r += 1
                sp = ctk.BooleanVar(value=v["stato"] == media.SICURO)
                self.spunte[v["rel"]] = sp
                ctk.CTkCheckBox(riga, text="", variable=sp, width=24, checkbox_width=18, checkbox_height=18,
                                fg_color=PRIM, border_color=LINE2).pack(side="left")
                testo = ctk.CTkFrame(riga, fg_color="transparent")
                testo.pack(side="left", fill="x", expand=True, pady=2)
                etichetta(testo, v["nuovo"].split("/")[-1], TXT, 12, True, anchor="w").pack(anchor="w")
                dettaglio = f"era: {v['originale']}" + (f"   ·   {v['motivo']}" if v["motivo"] else "")
                etichetta(testo, dettaglio, WARN if v["stato"] == media.CONTROLLARE else DIM, 11, anchor="w",
                          wraplength=980, justify="left").pack(anchor="w")
        if not voci:
            etichetta(self.lista, "Nessuna serie o film riconosciuto in questa cartella.", DIM, 12).grid(row=0, column=0,
                                                                                                         pady=20)
        self.b_salva.configure(state="normal")
        self.b_pc.configure(state="normal")

    def _salva_scelte(self):
        from core import media
        c = catalogo.correzioni()
        for v in self.voci:
            spuntato = self.spunte[v["rel"]].get()
            o = v["originale"]
            c["escludi"].discard(o)
            c["conferma"].discard(o)
            if not spuntato:
                c["escludi"].add(o)          # non toccarlo
            elif v["stato"] != media.SICURO or v["motivo"] == "confermato da te":
                c["conferma"].add(o)         # deciso da te: va bene così
        for vecchio, var in self.nomi_serie.items():
            nuovo = var.get().strip()
            if nuovo and nuovo != vecchio:
                c["serie"][catalogo.chiave(vecchio)] = nuovo
                # i file di questa serie: confermati con il nome corretto da te
                for v in self.voci:
                    if v.get("serie") == vecchio and self.spunte[v["rel"]].get():
                        c["conferma"].add(v["originale"])
                    sorgente = catalogo.analizza(v["originale"])
                    if v.get("serie") == vecchio and sorgente.get("serie"):
                        c["serie"][catalogo.chiave(sorgente["serie"])] = nuovo
        catalogo.salva_correzioni(c)

    def salva(self):
        self._salva_scelte()
        self.l_ries.configure(text="Scelte salvate. Ricontrollo…")
        threading.Thread(target=self._calcola, daemon=True).start()

    def riordina_pc(self):
        from core import media
        self._salva_scelte()
        mappa = media.mappa_sicura(self.cartella, list(sincronizza.elenco_locale(self.cartella)), self.titoli)
        n = sum(1 for a, b in mappa.items() if a != b)
        if not n:
            return messagebox.showinfo(APP, "Niente da rinominare con le scelte attuali.", parent=self)
        if not messagebox.askyesno(APP, f"Rinomino e sposto {n} file (solo quelli spuntati) dentro:\n{self.cartella}\n\n"
                                        "Potrai annullare con «Annulla il riordino del PC».\nProcedo?", parent=self):
            return
        try:
            catalogo.riordina_pc(self.cartella, mappa, self.log)
        except OSError as exc:
            return messagebox.showerror(APP, f"Riordino non completato: {exc}", parent=self)
        self.destroy()

    def annulla_pc(self):
        try:
            catalogo.annulla_riordino(self.cartella, self.log)
        except (OSError, ValueError) as exc:
            return messagebox.showerror(APP, f"Non riesco ad annullare: {exc}", parent=self)
        self.destroy()
