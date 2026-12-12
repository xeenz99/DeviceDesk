"""DeviceDesk - diagnostica dei telefoni, importazione e riordino di foto e video."""

import datetime
import logging
import os
import sys
import threading
import webbrowser
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image, ImageOps

from core import (aggiornamenti, android, catalogo, debloat, diagnosi, gaming, impostazioni, ios, organizer, revisione, sfondo,
                  sincronizza, soggetti, strumenti, windows_diag)

from core.programmi import PROGRAMMI
from core.versione import VERSIONE
from ui import tema
from ui.finestra import BarraTitolo, colora_cornice, integra
from ui.impostazioni import PaginaImpostazioni
from ui.miniature import Miniature
from ui.pagine_foto import PaginaCerca, PaginaConverti
from ui.pagine_pc import PaginaRiepilogo, VistaAvvio, VistaDischi, VistaDriver, VistaSpazio, VistaTemperature
from ui.pagine_media import (PaginaConsigliati, PaginaDaRecuperare, PaginaLibreria, PaginaRaccolta, PaginaStreaming, PaginaUscite,
                              avvia_controllo_uscite, avvia_guardiano_streaming, avvia_raccolta_automatica)
from ui.pagine_riparazioni import PaginaRiparazioni, PaginaUsato, VistaAvanzata, VistaStress
from ui.pagine_telefono import VistaBackup, VistaPulizia
from ui.sincronizza_ui import FinestraAnteprima, FinestraCartelleTel
from ui.tema import (ACC, ACC_H, BAD, BG, CARD, CARD2, CARD_SEL, DIM, LINE, LINE2, PRIM, PRIM_H, SIDEBAR, TXT, WARN,
                     Anello, bottone, card, campo, casella, etichetta, font, intestazione, menu, pillola, riga_esito,
                     schede, sezione, vuoto)

APP = "DeviceDesk"
DATI = android.cartella_dati()
logging.basicConfig(filename=os.path.join(DATI, "devicedesk.log"), level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s", encoding="utf-8")

COL_ESITO = {diagnosi.OK: ACC, diagnosi.ATTENZIONE: WARN, diagnosi.PROBLEMA: BAD}
OK, ATTENZIONE, PROBLEMA = diagnosi.OK, diagnosi.ATTENZIONE, diagnosi.PROBLEMA


def svuota(w):
    for c in w.winfo_children():
        c.destroy()


# =========================================================================== pagina telefoni
class PaginaTelefoni(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.dispositivo = None
        self.ultima_diagnosi = None
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)

        testa = intestazione(self, "Telefoni", "Diagnostica, backup, pulizia e schermo sul PC per Android e iPhone.", "📱")
        testa.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 14))
        bottone(testa.azioni, "⟳  Cerca telefoni", self.cerca, width=160).pack(side="right")

        # colonna sinistra: dispositivi + azioni
        sx = card(self, width=290, corner_radius=16)
        sx.grid(row=1, column=0, sticky="nsw", padx=(0, 16))
        sx.grid_propagate(False)
        sezione(sx, "Collegati").pack(anchor="w", padx=16, pady=(16, 6))
        self.lista = ctk.CTkFrame(sx, fg_color="transparent")
        self.lista.pack(fill="x", padx=10)
        self.azioni = ctk.CTkFrame(sx, fg_color="transparent")
        self.azioni.pack(side="bottom", fill="x", padx=12, pady=12)
        sezione(self.azioni, "Cosa vuoi fare").pack(anchor="w", padx=4, pady=(0, 4))
        self.b_diag = bottone(self.azioni, "🩺  Diagnostica", self.diagnostica, state="disabled", anchor="w")
        self.b_diag.pack(fill="x", pady=2)
        self.b_bak = bottone(self.azioni, "🗄  Backup sul PC", lambda: self.vista("backup"), primario=False,
                             state="disabled", anchor="w")
        self.b_bak.pack(fill="x", pady=2)
        self.b_pul = bottone(self.azioni, "🧹  Libera memoria", lambda: self.vista("pulizia"), primario=False,
                             state="disabled", anchor="w")
        self.b_pul.pack(fill="x", pady=2)
        self.b_scr = bottone(self.azioni, "🖥  Schermo sul PC", self.schermo, primario=False, state="disabled", anchor="w")
        self.b_scr.pack(fill="x", pady=2)
        self.b_imp = bottone(self.azioni, "⬇  Importa foto e video", self.importa, primario=False, state="disabled",
                             anchor="w")
        self.b_imp.pack(fill="x", pady=2)
        self.b_rep = bottone(self.azioni, "📄  Salva report", self.salva_report, primario=False, state="disabled", anchor="w")
        self.b_rep.pack(fill="x", pady=2)
        self.b_av = bottone(self.azioni, "🔬  Diagnosi avanzata", lambda: self.vista("avanzata"), primario=False,
                            state="disabled", anchor="w")
        self.b_av.pack(fill="x", pady=2)

        # colonna destra: risultati (diagnosi/guida, backup, pulizia)
        self.destra = ctk.CTkFrame(self, fg_color="transparent")
        self.destra.grid(row=1, column=1, sticky="nsew")
        self.destra.grid_columnconfigure(0, weight=1)
        self.destra.grid_rowconfigure(0, weight=1)
        self.dx = ctk.CTkScrollableFrame(self.destra, fg_color="transparent", scrollbar_button_color=LINE2)
        self.dx.grid_columnconfigure(0, weight=1)
        self.viste = {"diagnosi": self.dx}
        self.vista("diagnosi")
        self.guida()

    def vista(self, nome):
        if nome not in self.viste:
            self.viste[nome] = {"backup": VistaBackup, "pulizia": VistaPulizia, "avanzata": VistaAvanzata}[nome](self.destra, self)
        for v in self.viste.values():
            v.grid_forget()
        self.viste[nome].grid(row=0, column=0, sticky="nsew")
        if hasattr(self.viste[nome], "mostra"):
            self.viste[nome].mostra()

    def schermo(self):
        d = self.dispositivo
        if not d or d["tipo"] != "android":
            return messagebox.showinfo(APP, "Lo schermo sul PC funziona con i telefoni Android (via cavo o Wi-Fi).\n"
                                            "Per l'iPhone usa «Duplica schermo» verso un PC con AirPlay.")
        self.b_scr.configure(state="disabled", text="Avvio…")

        def lavora():
            try:
                strumenti.avvia_scrcpy(d["seriale"], d["modello"] or "Telefono", self.app.stato)
                self.app.stato("Schermo del telefono aperto: usa mouse e tastiera per comandarlo. "
                               "Chiudi la sua finestra per smettere.")
            except Exception as exc:
                logging.exception("scrcpy")
                self.app.stato(f"Non riesco ad aprire lo schermo: {exc}")
            finally:
                self.after(0, lambda: self.b_scr.configure(state="normal", text="🖥  Schermo sul PC"))
        threading.Thread(target=lavora, daemon=True).start()

    # ---------------------------------------------------------------- guida
    def guida(self):
        svuota(self.dx)
        vuoto(self.dx, "📱", "Collega un telefono", "Poi premi «Cerca telefoni». Se non compare, segui questi passi.").pack(pady=(10, 16))
        for titolo, righe in (
            ("Android (Samsung e altri)", [
                "1. Impostazioni › Info sul telefono › Informazioni software",
                "2. Tocca 7 volte «Numero build» per attivare le Opzioni sviluppatore",
                "3. Impostazioni › Opzioni sviluppatore › attiva «Debug USB»",
                "4. Collega il cavo (deve essere un cavo dati) e accetta «Consentire debug USB?»"]),
            ("iPhone", [
                "1. Installa l'app «Apple Devices» dal Microsoft Store (oppure iTunes)",
                "2. Collega l'iPhone, sbloccalo e tocca «Autorizza»",
                "3. Premi «Cerca telefoni»"])):
            box = card(self.dx, corner_radius=16)
            box.pack(fill="x", pady=6)
            ctk.CTkLabel(box, text=titolo, font=font(16, True), text_color=TXT).pack(anchor="w", padx=18, pady=(16, 6))
            for r in righe:
                ctk.CTkLabel(box, text=r, font=font(13), text_color=DIM, anchor="w").pack(anchor="w", padx=18)
            ctk.CTkFrame(box, height=14, fg_color="transparent").pack()

    # ---------------------------------------------------------------- dispositivi
    def cerca(self):
        svuota(self.lista)
        ctk.CTkLabel(self.lista, text="Cerco…", text_color=DIM, font=font()).pack(anchor="w", padx=6)
        self.app.stato("Cerco telefoni collegati…")

        def lavora():
            trovati, note = [], []
            try:
                if not android.percorso_adb():
                    android.scarica_adb(self.app.stato)
                for d in android.dispositivi():
                    d["tipo"] = "android"
                    trovati.append(d)
            except Exception as exc:
                logging.exception("android")
                note.append(f"Android: {exc}")
            if ios.disponibile():
                for d in ios.dispositivi():
                    d["tipo"] = "ios"
                    trovati.append(d)
            else:
                note.append("iPhone: componente non disponibile")
            self.after(0, lambda: self._mostra_dispositivi(trovati, note))

        threading.Thread(target=lavora, daemon=True).start()

    def _mostra_dispositivi(self, trovati, note):
        svuota(self.lista)
        self.dispositivo = None
        for b in (self.b_diag, self.b_imp, self.b_bak, self.b_pul, self.b_scr, self.b_av):
            b.configure(state="disabled")
        if not trovati:
            ctk.CTkLabel(self.lista, text="Nessun telefono trovato.\nSegui la guida a destra.",
                         text_color=DIM, font=font(), justify="left").pack(anchor="w", padx=6, pady=6)
        self._schede = []
        for d in trovati:
            icona = "🤖" if d["tipo"] == "android" else "📱"
            nome = d["modello"] or ("Android" if d["tipo"] == "android" else "iPhone")
            sotto = {"device": "pronto", "unauthorized": "accetta il debug USB sul telefono",
                     "offline": "non risponde"}.get(d["stato"], d["stato"])
            if d["tipo"] == "android":
                sotto += "  ·  via Wi-Fi" if android.e_wifi(d["seriale"]) else "  ·  via cavo"
            s = ctk.CTkButton(self.lista, text=f"{icona}  {nome}\n      {sotto}", anchor="w", height=56,
                              corner_radius=12, fg_color=CARD2, hover_color=LINE, text_color=TXT, border_color=PRIM,
                              font=font(13), command=lambda d=d: self.scegli(d))
            s.pack(fill="x", pady=4)
            s.dati = d
            self._schede.append(s)
        self.app.stato(f"Telefoni trovati: {len(trovati)}" + (f"  ·  {' · '.join(note)}" if note else ""))
        pronti = sorted((d for d in trovati if d["stato"] == "device"),
                        key=lambda d: d["tipo"] == "android" and android.e_wifi(d["seriale"]))
        if len(trovati) == 1 or (pronti and len({d.get("modello") for d in pronti}) == 1):
            self.scegli(pronti[0] if pronti else trovati[0])   # stesso telefono via cavo e Wi-Fi: scelgo il cavo

    def scegli(self, d):
        self.dispositivo = d
        for s in self._schede:
            s.configure(fg_color=CARD_SEL if s.dati is d else CARD2, border_width=2 if s.dati is d else 0)
        pronto = d["stato"] == "device"
        for b in (self.b_diag, self.b_imp, self.b_bak, self.b_pul, self.b_scr, self.b_av):
            b.configure(state="normal" if pronto else "disabled")
        if d["tipo"] == "ios":
            self.b_pul.configure(state="disabled")
            self.b_scr.configure(state="disabled")
        for nome, v in self.viste.items():
            if nome != "diagnosi" and v.winfo_ismapped() and hasattr(v, "mostra"):
                v.mostra()
        if not pronto:
            self.app.stato("Sblocca il telefono e accetta la richiesta, poi premi «Cerca telefoni».")

    # ---------------------------------------------------------------- diagnostica
    def diagnostica(self):
        d = self.dispositivo
        if not d:
            return
        self.b_diag.configure(state="disabled", text="Analizzo…")
        self.vista("diagnosi")
        svuota(self.dx)
        vuoto(self.dx, "🩺", "Analizzo il telefono…", "Batteria, memoria, temperature e app: pochi secondi.").pack(pady=60)

        def lavora():
            try:
                mod = android if d["tipo"] == "android" else ios
                ris = mod.diagnostica(d["seriale"], log=self.app.stato)
                self.ultima_diagnosi = ris
                self.after(0, lambda: self._mostra_diagnosi(ris))
            except Exception as exc:
                logging.exception("diagnostica")
                self.app.stato(f"Diagnostica non riuscita: {exc}")
                self.after(0, self.guida)
            finally:
                self.after(0, lambda: self.b_diag.configure(state="normal", text="🩺  Diagnostica"))

        threading.Thread(target=lavora, daemon=True).start()

    def _mostra_diagnosi(self, d):
        svuota(self.dx)
        voto, controlli = diagnosi.valuta(d)
        vc = ACC if voto >= 75 else WARN if voto >= 50 else BAD

        testa = card(self.dx, corner_radius=16)
        testa.pack(fill="x", pady=(0, 8))
        Anello(testa, voto).pack(side="left", padx=18, pady=16)
        info = ctk.CTkFrame(testa, fg_color="transparent")
        info.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(info, text=f"{d['marca']} {d['modello']}", font=font(22, True), text_color=TXT).pack(anchor="w")
        ctk.CTkLabel(info, text=f"{d['sistema']}   {d.get('interfaccia', '')}", font=font(13), text_color=DIM).pack(anchor="w")
        giudizio = "Ottimo stato" if voto >= 85 else "Buono, con qualche attenzione" if voto >= 65 else "Da sistemare"
        ctk.CTkLabel(info, text=giudizio, font=font(14, True), text_color=vc).pack(anchor="w", pady=(6, 0))

        b = d.get("batteria", {})
        sp = d.get("spazio")
        riquadri = ctk.CTkFrame(self.dx, fg_color="transparent")
        riquadri.pack(fill="x", pady=4)
        valori = [("🔋 Batteria", f"{b['capacita_pct']}%" if b.get("capacita_pct") else f"{b.get('livello', '–')}% carica"),
                  ("💾 Libero", diagnosi.gb(sp[2]) if sp else "–"),
                  ("🧠 RAM", diagnosi.gb(d["ram"][0]) if d.get("ram") and d["ram"][0] else "–"),
                  ("🔁 Cicli", str(b["cicli"]) if b.get("cicli") is not None else "–")]
        for i, (t, v) in enumerate(valori):
            riquadri.grid_columnconfigure(i, weight=1)
            f = card(riquadri, corner_radius=14)
            f.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 6, 0))
            ctk.CTkLabel(f, text=t, font=font(12), text_color=DIM).pack(anchor="w", padx=14, pady=(12, 0))
            ctk.CTkLabel(f, text=v, font=font(20, True), text_color=TXT).pack(anchor="w", padx=14, pady=(0, 12))

        if sp:
            f = card(self.dx, corner_radius=14)
            f.pack(fill="x", pady=8)
            ctk.CTkLabel(f, text=f"Memoria: {diagnosi.gb(sp[1])} usati su {diagnosi.gb(sp[0])}",
                         font=font(13, True), text_color=TXT).pack(anchor="w", padx=14, pady=(12, 6))
            barra = ctk.CTkProgressBar(f, height=10, progress_color=WARN if sp[2] / sp[0] < .2 else ACC, fg_color=CARD2)
            barra.pack(fill="x", padx=14, pady=(0, 10))
            barra.set(sp[1] / sp[0])
            cat = d.get("spazio_categorie") or {}
            if cat:
                testo = "   ·   ".join(f"{k} {diagnosi.gb(v)}" for k, v in sorted(cat.items(), key=lambda x: -x[1])[:6])
                ctk.CTkLabel(f, text=testo, font=font(12), text_color=DIM, wraplength=760, justify="left"
                             ).pack(anchor="w", padx=14, pady=(0, 12))

        ctk.CTkLabel(self.dx, text="CONTROLLI", font=font(11, True), text_color=DIM).pack(anchor="w", pady=(10, 4))
        for titolo, valore, esito, cons in controlli:
            f = card(self.dx, corner_radius=12)
            f.pack(fill="x", pady=3)
            ctk.CTkLabel(f, text="●", text_color=COL_ESITO[esito], font=font(18)).pack(side="left", padx=(14, 8))
            t = ctk.CTkFrame(f, fg_color="transparent")
            t.pack(side="left", fill="x", expand=True, pady=10)
            ctk.CTkLabel(t, text=f"{titolo}:  {valore}", font=font(13, True), text_color=TXT, anchor="w").pack(anchor="w")
            ctk.CTkLabel(t, text=cons, font=font(12), text_color=DIM, anchor="w", wraplength=700,
                         justify="left").pack(anchor="w")

        app = d.get("app_pesanti") or []
        if app:
            ctk.CTkLabel(self.dx, text="APP PIÙ PESANTI", font=font(11, True), text_color=DIM).pack(anchor="w", pady=(14, 4))
            f = card(self.dx, corner_radius=12)
            f.pack(fill="x")
            for a in app[:8]:
                r = ctk.CTkFrame(f, fg_color="transparent")
                r.pack(fill="x", padx=14, pady=3)
                ctk.CTkLabel(r, text=a["nome"], font=font(12), text_color=TXT).pack(side="left")
                ctk.CTkLabel(r, text=f"{diagnosi.gb(a['totale'])}  (cache {diagnosi.gb(a['cache'])})",
                             font=font(12), text_color=DIM).pack(side="right")
        self.b_rep.configure(state="normal")
        self.app.stato("Diagnostica completata.")

    def salva_report(self):
        if not self.ultima_diagnosi:
            return
        cartella = os.path.join(os.path.expanduser("~"), "Documents", APP)
        path = diagnosi.report_html(self.ultima_diagnosi, cartella)
        webbrowser.open("file:///" + path.replace("\\", "/"))
        self.app.stato(f"Report salvato in {path}")

    # ---------------------------------------------------------------- import
    def importa(self):
        d = self.dispositivo
        if not d:
            return
        dest = filedialog.askdirectory(title="Dove copio foto e video del telefono?")
        if not dest:
            return
        nome = (d["modello"] or d["tipo"]).replace(" ", "_")
        dest = os.path.join(dest, nome)
        self.b_imp.configure(state="disabled", text="Importo…")

        def lavora():
            try:
                mod = android if d["tipo"] == "android" else ios
                n = mod.importa_foto(d["seriale"], dest, log=self.app.stato)
                self.after(0, lambda: self._dopo_import(dest, n))
            except Exception as exc:
                logging.exception("importa")
                self.app.stato(f"Importazione non riuscita: {exc}")
            finally:
                self.after(0, lambda: self.b_imp.configure(state="normal", text="⬇  Importa foto e video"))

        threading.Thread(target=lavora, daemon=True).start()

    def _dopo_import(self, dest, n):
        if messagebox.askyesno(APP, f"Copiati {n} file in:\n{dest}\n\nVuoi riordinarli adesso?"):
            self.app.vai("foto")
            self.app.pagine["foto"].sorg.set(dest)




# =========================================================================== pagina ottimizza (debloat)
class PaginaOttimizza(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.voci = []
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)
        intestazione(self, "Ottimizza Android", "Toglie le app preinstallate inutili senza root. È reversibile: "
                     "«Ripristina» le rimette.", "🧹").grid(row=0, column=0, rowspan=2, sticky="ew", pady=(0, 14))
        az = ctk.CTkFrame(self, fg_color="transparent")
        az.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        bottone(az, "⟳  Carica app del telefono", self.carica, width=210).pack(side="left")
        self.b_togli = bottone(az, "Togli selezionate", self.togli, width=170, state="disabled")
        self.b_togli.pack(side="left", padx=8)
        bottone(az, "↶  Ripristina tutto", self.ripristina, primario=False, width=170).pack(side="right")
        self.lista = ctk.CTkScrollableFrame(self, fg_color="transparent", scrollbar_button_color=LINE2)
        self.lista.grid(row=3, column=0, sticky="nsew")
        self.lista.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(self.lista, text="Collega il telefono Android (con Debug USB), selezionalo nella pagina "
                                      "Telefoni e premi «Carica app del telefono».",
                     text_color=DIM, font=font(13)).grid(row=0, column=0, pady=60)

    def _android(self):
        d = self.app.pagine["telefoni"].dispositivo
        if not d or d["tipo"] != "android" or d["stato"] != "device":
            messagebox.showinfo(APP, "Vai su «Telefoni», premi «Cerca telefoni» e seleziona il tuo Android.")
            return None
        return d

    def carica(self):
        d = self._android()
        if not d:
            return
        self.app.stato("Leggo le app installate…")

        def lavora():
            try:
                lista = debloat.candidati(d["seriale"])
                self.after(0, lambda: self._mostra(lista))
            except Exception as exc:
                logging.exception("debloat")
                self.app.stato(f"Errore: {exc}")
        threading.Thread(target=lavora, daemon=True).start()

    def _mostra(self, lista):
        svuota(self.lista)
        self.voci = []
        if not lista:
            ctk.CTkLabel(self.lista, text="Nessuna app superflua trovata: il telefono è già pulito 👍",
                         text_color=DIM, font=font(14)).grid(row=0, column=0, pady=60)
        riga = 0
        for gruppo, titolo in ((debloat.CONSIGLIATA, "CONSIGLIATE – sicure da togliere"),
                               (debloat.FACOLTATIVA, "FACOLTATIVE – togli solo se non le usi")):
            elementi = [x for x in lista if x["livello"] == gruppo and not x["rimossa"]]
            if not elementi:
                continue
            ctk.CTkLabel(self.lista, text=titolo, font=font(11, True), text_color=DIM
                         ).grid(row=riga, column=0, sticky="w", pady=(12, 4))
            riga += 1
            for x in elementi:
                f = card(self.lista, corner_radius=12)
                f.grid(row=riga, column=0, sticky="ew", pady=3)
                var = ctk.BooleanVar(value=gruppo == debloat.CONSIGLIATA)
                ctk.CTkCheckBox(f, text="", variable=var, width=24, fg_color=PRIM, hover_color=PRIM_H,
                                checkmark_color="#ffffff", border_color=LINE2).pack(side="left", padx=(14, 6), pady=12)
                t = ctk.CTkFrame(f, fg_color="transparent")
                t.pack(side="left", fill="x", expand=True)
                ctk.CTkLabel(t, text=x["nome"], font=font(13, True), text_color=TXT, anchor="w").pack(anchor="w")
                ctk.CTkLabel(t, text=x["desc"], font=font(12), text_color=DIM, anchor="w").pack(anchor="w")
                self.voci.append((x["pkg"], var))
                riga += 1
        tolte = [x for x in lista if x["rimossa"]]
        if tolte:
            ctk.CTkLabel(self.lista, text="GIÀ TOLTE (ripristinabili)", font=font(11, True), text_color=DIM
                         ).grid(row=riga, column=0, sticky="w", pady=(12, 4))
            riga += 1
            for x in tolte:
                f = card(self.lista, corner_radius=12)
                f.grid(row=riga, column=0, sticky="ew", pady=3)
                ctk.CTkLabel(f, text=f"✓  {x['nome']}", font=font(13), text_color=DIM).pack(side="left", padx=14, pady=10)
                bottone(f, "Ripristina", lambda p=x["pkg"]: self.ripristina([p]), primario=False,
                        width=100).pack(side="right", padx=10)
                riga += 1
        self.b_togli.configure(state="normal" if self.voci else "disabled")
        self.app.stato(f"{len(self.voci)} app che si possono togliere.")

    def togli(self):
        d = self._android()
        scelte = [p for p, v in self.voci if v.get()]
        if not d or not scelte:
            return
        if not messagebox.askyesno(APP, f"Togliere {len(scelte)} app dal telefono?\n"
                                        "Potrai rimetterle in ogni momento con «Ripristina»."):
            return
        self.b_togli.configure(state="disabled", text="Tolgo…")

        def lavora():
            debloat.rimuovi(d["seriale"], scelte, log=self.app.stato)
            lista = debloat.candidati(d["seriale"])
            self.after(0, lambda: (self._mostra(lista), self.b_togli.configure(text="Togli selezionate")))
        threading.Thread(target=lavora, daemon=True).start()

    def ripristina(self, pacchetti=None):
        d = self._android()
        if not d:
            return
        if pacchetti is None and not messagebox.askyesno(APP, "Rimettere tutte le app tolte con DeviceDesk?"):
            return

        def lavora():
            debloat.ripristina(d["seriale"], pacchetti, log=self.app.stato)
            lista = debloat.candidati(d["seriale"])
            self.after(0, lambda: self._mostra(lista))
        threading.Thread(target=lavora, daemon=True).start()


# =========================================================================== pagina foto (analizza, controlla, conferma)
class PaginaFoto(ctk.CTkFrame):
    """Un unico percorso: 1) Analizza  2) Controlla (tieni/elimina)  3) Conferma e sposta."""

    GRUPPI_PER_PAGINA = 20
    FILE_PER_PAGINA = 40
    SCHEDE_A = [("Doppioni_esatti", "Doppioni"), ("Foto_simili", "Foto simili"), ("Miniature_cache", "Miniature e cestino"),
                ("Video_brevi", "Video brevi"),
                ("LivePhoto_video", "Live Photo"), ("Screenshot", "Screenshot")]
    SCHEDE_B = [("Sfocate", "Sfocate"), ("Mosse", "Mosse"), ("Scure_o_vuote", "Scure o vuote"), ("Bassa_qualita", "Bassa qualità"),
                ("Ricevute", "Ricevute o salvate"), ("Registrazioni_schermo", "Registraz. schermo"),
                ("Video_ricevuti", "Video ricevuti")]
    SCHEDE_C = [("Documenti_scontrini", "Documenti e scontrini"), ("Schermi_fotografati", "Schermi fotografati"),
                ("Oggetti_promemoria", "Oggetti e promemoria"), ("Scatti_accidentali", "Scatti accidentali"),
                ("Senza_valore", "Senza valore")]
    SCHEDE = SCHEDE_A + SCHEDE_B + SCHEDE_C

    SPIEGAZIONI = {
        "Doppioni_esatti": "Copie identiche: la prima di ogni gruppo (MIGLIORE) resta, le copie sono già segnate da eliminare.",
        "Foto_simili": "Scatti quasi uguali: tenuta la foto con risoluzione più alta (MIGLIORE), le altre sono segnate da eliminare.",
        "Video_brevi": "Video di pochi secondi, spesso aperti per sbaglio. Segna da eliminare quelli che non ti servono.",
        "LivePhoto_video": "Mini-video delle Live Photo dell'iPhone: la foto resta, si elimina solo il video.",
        "Screenshot": "Screenshot: finiranno nella cartella Screenshot. Segna quelli che non ti servono più.",
        "Sfocate": "Foto probabilmente fuori fuoco. Controllale: alcune (cielo, nebbia, effetto ritratto) possono essere giuste.",
        "Mosse": "Foto probabilmente mosse (mano o soggetto in movimento). Controllale prima di eliminarle.",
        "Scure_o_vuote": "Foto quasi nere, bruciate o di un solo colore: spesso scatti in tasca o per sbaglio.",
        "Bassa_qualita": "Foto della fotocamera a risoluzione molto bassa (sotto 0,3 megapixel): le più piccole per prime.",
        "Ricevute": "Immagini senza i dati della fotocamera: arrivate da WhatsApp, Telegram, Instagram, salvate da "
                    "internet, sticker e miniature.",
        "Miniature_cache": "Anteprime della Galleria e foto già nel cestino del telefono, copiate per sbaglio: "
                           "non sono foto vere, sono già segnate da eliminare.",
        "Registrazioni_schermo": "Registrazioni dello schermo del telefono.",
        "Video_ricevuti": "Video ricevuti su WhatsApp e simili: spesso inoltri e meme.",
        "Documenti_scontrini": "Secondo l'IA: fogli, appunti, scontrini, biglietti. Alcuni potrebbero servirti!",
        "Schermi_fotografati": "Secondo l'IA: foto fatte a monitor, TV o altri telefoni.",
        "Oggetti_promemoria": "Secondo l'IA: prodotti, etichette, parcheggi, foto fatte per ricordarsi qualcosa.",
        "Scatti_accidentali": "Secondo l'IA: pavimento, soffitto, tasca, dita sull'obiettivo.",
        "Senza_valore": "Secondo l'IA: niente persone e niente da ricordare. Controlla bene prima di eliminare."}

    CELLA = 160          # larghezza di una miniatura con bordi e margini (pixel logici)
    LATO = 140           # lato dell'anteprima piccola

    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.mini = Miniature(self)
        self.sorg, self.dest = ctk.StringVar(), ctk.StringVar()
        self.secondi, self.soglia, self.copia = 3, 5, False
        self.ops, self.gr, self.elimina = [], {}, {}
        self.scheda, self.pagina, self.attivo = "Doppioni_esatti", 0, None
        self.widget_file = {}  # path -> [(riquadro, pulsante tieni/elimina)], per aggiornare senza ridisegnare
        self.voci_cat = {}
        self.attive = set()
        self.ia_in_corso = False
        self.stop = threading.Event()
        self._colonne, self._timer_dim, self.lato_ant = 0, None, 268
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # ---------------- intestazione compatta su una riga
        testa = ctk.CTkFrame(self, fg_color="transparent")
        testa.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        self.passi = ctk.CTkLabel(testa, text="", font=font(12), text_color=DIM)
        self.passi.pack(side="right")
        ctk.CTkLabel(testa, text="Riordina foto", font=tema.font_titolo(19), text_color=TXT).pack(side="left")
        ctk.CTkLabel(testa, text="Doppioni, foto venute male, screenshot e video inutili: li trovo, tu controlli, "
                     "poi sistemo tutto.", font=font(12), text_color=DIM).pack(side="left", padx=(14, 0), pady=(4, 0))

        # ---------------- passo 1: cartelle e opzioni (dopo l'analisi si chiude in una riga)
        self.box = box = card(self, corner_radius=14)
        box.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        box.grid_columnconfigure(1, weight=1)
        self.righe_cartelle = []
        for r, (t, var) in enumerate((("Foto da sistemare", self.sorg), ("Cartella finale", self.dest))):
            sp = (10 if r == 0 else 3, 3)
            lab = ctk.CTkLabel(box, text=t, font=font(12), text_color=DIM)
            lab.grid(row=r, column=0, sticky="w", padx=(14, 10), pady=sp)
            ent = campo(box, textvariable=var, height=32)
            ent.grid(row=r, column=1, sticky="ew", pady=sp)
            sc = bottone(box, "Scegli…", lambda v=var: v.set(filedialog.askdirectory() or v.get()),
                         primario=False, width=84, height=32)
            sc.grid(row=r, column=2, padx=8, pady=sp)
            self.righe_cartelle.append((lab, ent, sc))
        self.b_an = bottone(box, "1.  Analizza", self.analizza, width=140, height=32)
        self.b_an.grid(row=0, column=3, padx=(0, 14), pady=(10, 3))

        opz = ctk.CTkFrame(box, fg_color="transparent")
        opz.grid(row=2, column=0, columnspan=4, sticky="ew", padx=14, pady=(6, 4))
        ctk.CTkLabel(opz, text="File da tenere:", font=font(12), text_color=DIM).pack(side="left")
        self.modo = schede(opz, ["Sposta", "Copia", "Lascia dove sono"], lambda v: self._aggiorna_dest(), height=28)
        self.modo.pack(side="left", padx=(6, 18))
        self.modo.set("Sposta")
        ctk.CTkLabel(opz, text="Simili:", font=font(12), text_color=DIM).pack(side="left")
        sens = schede(opz, ["Prudente", "Normale", "Aggressivo"],
                      lambda v: setattr(self, "soglia", {"Prudente": 3, "Normale": 5, "Aggressivo": 8}[v]), height=28)
        sens.pack(side="left", padx=(6, 18))
        sens.set("Normale")
        ctk.CTkLabel(opz, text="Video brevi sotto", font=font(12), text_color=DIM).pack(side="left")
        menu(opz, ["2", "3", "4", "5", "8", "10"], ctk.StringVar(value="3"),
             lambda v: setattr(self, "secondi", int(v)), width=60, height=28).pack(side="left", padx=6)
        ctk.CTkLabel(opz, text="secondi", font=font(12), text_color=DIM).pack(side="left")
        self.b_chiudi_imp = bottone(opz, "▴  Nascondi", lambda: self._mostra_impostazioni(False), stile="fantasma",
                                    width=100, height=26)

        # cosa cercare: bottoni a scelta multipla
        self.cerca_var, self.chip = {}, {}
        self.cosa = ctk.CTkFrame(box, fg_color=CARD2, corner_radius=12)
        self.cosa.grid(row=3, column=0, columnspan=4, sticky="ew", padx=14, pady=(4, 12))
        testa_c = ctk.CTkFrame(self.cosa, fg_color="transparent")
        testa_c.pack(fill="x", padx=12, pady=(8, 2))
        ctk.CTkLabel(testa_c, text="COSA CERCARE", font=font(11, True), text_color=TXT).pack(side="left")
        self.l_cosa = ctk.CTkLabel(testa_c, text="", font=font(11), text_color=DIM)
        self.l_cosa.pack(side="left", padx=8)
        for t, v in (("Tutto", True), ("Niente", False)):
            bottone(testa_c, t, lambda v=v: self._tutte_le_ricerche(v), stile="fantasma", width=60, height=24
                    ).pack(side="left", padx=2)
        corpo_c = ctk.CTkFrame(self.cosa, fg_color="transparent")
        corpo_c.pack(fill="x", padx=12, pady=(0, 8))
        gruppi_ricerca = [
            ("Doppioni e copie", [("Doppioni_esatti", "Doppioni"), ("Foto_simili", "Foto simili"),
                                  ("LivePhoto_video", "Video Live Photo"), ("Miniature_cache", "Miniature e cestino")]),
            ("Foto venute male", [("Sfocate", "Sfocate"), ("Mosse", "Mosse"),
                                  ("Scure_o_vuote", "Scure o vuote"), ("Bassa_qualita", "Bassa qualità")]),
            ("Provenienza e video", [("Ricevute", "Ricevute o salvate"), ("Screenshot", "Screenshot"),
                                     ("Registrazioni_schermo", "Registrazioni schermo"),
                                     ("Video_ricevuti", "Video ricevuti"), ("Video_brevi", "Video brevi")]),
            ("Soggetti (con IA)", [("Documenti_scontrini", "Documenti e scontrini"),
                                   ("Schermi_fotografati", "Schermi fotografati"),
                                   ("Oggetti_promemoria", "Oggetti e promemoria"),
                                   ("Scatti_accidentali", "Scatti accidentali"), ("Senza_valore", "Senza valore")]),
        ]
        for r, (titolo, voci) in enumerate(gruppi_ricerca):
            ctk.CTkLabel(corpo_c, text=titolo, font=font(12), text_color=DIM, width=140, anchor="w"
                         ).grid(row=r, column=0, sticky="w", pady=2)
            fila = ctk.CTkFrame(corpo_c, fg_color="transparent")
            fila.grid(row=r, column=1, sticky="w", pady=2)
            for chiave, testo in voci:
                v = ctk.BooleanVar(value=True)
                self.cerca_var[chiave] = v
                b = ctk.CTkButton(fila, text=testo, height=26, corner_radius=13, border_width=1, font=font(12),
                                  width=40, command=lambda v=v: v.set(not v.get()))
                b.pack(side="left", padx=(0, 6))
                self.chip[chiave] = (b, testo)
                v.trace_add("write", lambda *_, k=chiave: self._colora_chip(k))
                self._colora_chip(chiave)

        # riga riassuntiva che prende il posto delle impostazioni dopo l'analisi
        self.riassunto = card(self, corner_radius=12)
        self.l_riass = ctk.CTkLabel(self.riassunto, text="", font=font(12), text_color=DIM, anchor="w")
        self.l_riass.pack(side="left", fill="x", expand=True, padx=14, pady=6)
        bottone(self.riassunto, "⟳  Analizza di nuovo", self.analizza, primario=False, width=150, height=30
                ).pack(side="right", padx=(4, 8), pady=6)
        self.b_ia = bottone(self.riassunto, "Soggetti con l'IA", self.analizza_ia, primario=False, width=140,
                            height=30, state="disabled")
        self.b_ia.pack(side="right", padx=4)
        bottone(self.riassunto, "✎  Modifica", lambda: self._mostra_impostazioni(True), primario=False, width=104,
                height=30).pack(side="right", padx=4)

        # ---------------- passo 2: categorie a sinistra, risultati al centro, anteprima a destra
        corpo = ctk.CTkFrame(self, fg_color="transparent")
        corpo.grid(row=2, column=0, sticky="nsew")
        corpo.grid_columnconfigure(1, weight=1)
        corpo.grid_rowconfigure(0, weight=1)

        self.cat = card(corpo, width=232, corner_radius=14)
        self.cat.grid(row=0, column=0, sticky="nsw", padx=(0, 10))
        self.cat.pack_propagate(False)
        ctk.CTkLabel(self.cat, text="2. CONTROLLA", font=font(11, True), text_color=TXT, anchor="w"
                     ).pack(fill="x", padx=14, pady=(10, 0))
        ctk.CTkLabel(self.cat, text="scegli cosa guardare", font=font(11), text_color=DIM, anchor="w"
                     ).pack(fill="x", padx=14)
        self.cat_lista = ctk.CTkScrollableFrame(self.cat, fg_color="transparent", width=200,
                                                scrollbar_button_color=LINE2)
        self.cat_lista.pack(fill="both", expand=True, padx=(4, 2), pady=(4, 8))
        self.cat_lista.grid_columnconfigure(0, weight=1)

        self.ris = ctk.CTkFrame(corpo, fg_color="transparent")
        self.ris.grid(row=0, column=1, sticky="nsew")
        self.ris.grid_columnconfigure(0, weight=1)
        self.ris.grid_rowconfigure(1, weight=1)
        self.testa_ris = ctk.CTkFrame(self.ris, fg_color="transparent")
        self.testa_ris.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        self.testa_ris.grid_columnconfigure(0, weight=1)
        self.l_titolo = ctk.CTkLabel(self.testa_ris, text="", font=font(15, True), text_color=TXT, anchor="w")
        self.l_titolo.grid(row=0, column=0, sticky="w")
        self.legenda = ctk.CTkLabel(self.testa_ris, text="", font=font(12), text_color=DIM, anchor="w", justify="left",
                                    wraplength=700)
        self.legenda.grid(row=1, column=0, sticky="ew")
        az = ctk.CTkFrame(self.testa_ris, fg_color="transparent")
        az.grid(row=0, column=1, rowspan=2, sticky="e", padx=(10, 0))
        self.pag_f = ctk.CTkFrame(az, fg_color="transparent")
        bottone(self.pag_f, "‹", lambda: self.vai_pagina(-1), primario=False, width=32, height=30).pack(side="left")
        self.l_pag = ctk.CTkLabel(self.pag_f, text="", font=font(12), text_color=DIM, width=56)
        self.l_pag.pack(side="left")
        bottone(self.pag_f, "›", lambda: self.vai_pagina(1), primario=False, width=32, height=30).pack(side="left")
        bottone(az, "Tieni tutti", lambda: self.tutti(False), primario=False, width=92, height=30
                ).pack(side="right", padx=(6, 0))
        bottone(az, "Elimina tutti", lambda: self.tutti(True), stile="pericolo", width=100, height=30
                ).pack(side="right", padx=(6, 0))
        self.area = ctk.CTkScrollableFrame(self.ris, fg_color="transparent", scrollbar_button_color=LINE2)
        self.area.grid(row=1, column=0, sticky="nsew")
        self.area.grid_columnconfigure(0, weight=1)

        self.ant = ant = card(corpo, width=300, corner_radius=14)
        ant.grid(row=0, column=2, sticky="ns", padx=(10, 0))
        ant.pack_propagate(False)
        sotto = ctk.CTkFrame(ant, fg_color="transparent")
        sotto.pack(side="bottom", fill="x", padx=12, pady=12)   # i pulsanti restano sempre visibili
        self.b_toggle = bottone(sotto, "", self.toggle_attivo, primario=False, height=34)
        self.b_toggle.pack(side="left", fill="x", expand=True)
        bottone(sotto, "Apri", self.apri, primario=False, width=64, height=34).pack(side="left", padx=(6, 0))
        self.a_img = ctk.CTkLabel(ant, text="Clicca una foto\nper vederla qui", width=self.lato_ant,
                                  height=self.lato_ant, fg_color=CARD2, corner_radius=10, text_color=DIM)
        self.a_img.pack(padx=12, pady=(12, 8))
        self.a_info = ctk.CTkLabel(ant, text="", font=font(12), text_color=TXT, wraplength=self.lato_ant,
                                   justify="left", anchor="nw")
        self.a_info.pack(fill="both", expand=True, padx=14)
        for w in (self.ris, ant):
            w.bind("<Configure>", self._al_ridimensiona, add="+")

        # ---------------- passo 3: conferma
        barra = card(self, corner_radius=12)
        barra.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        self.l_tot = ctk.CTkLabel(barra, text="", font=font(13, True), text_color=TXT)
        self.l_tot.pack(side="left", padx=16, pady=6)
        self.b_ok = bottone(barra, "3.  Conferma", self.conferma, width=150, height=32, state="disabled")
        self.b_ok.pack(side="right", padx=10, pady=6)
        bottone(barra, "↶  Annulla l'ultimo riordino", self.annulla, stile="fantasma", width=190, height=32
                ).pack(side="right", padx=3)
        self._ordine, self._migliori = [], set()
        self.after(500, lambda: self.winfo_toplevel().bind("<KeyPress>", self._tasto, add="+"))
        self._passo(1)
        self._vista_risultati(False)
        self._messaggio("Scegli la cartella con le foto (ad esempio quelle copiate dal telefono),\n"
                        "poi premi «Analizza». Finché non confermi, nessun file viene toccato.")

    # =============================================================== utilità
    def _passo(self, n):
        nomi = ["1 Analizza", "2 Controlla", "3 Conferma"]
        self.passi.configure(text="   ›   ".join(f"● {x}" if i + 1 == n else x for i, x in enumerate(nomi)))

    def _messaggio(self, testo):
        svuota(self.area)
        self.widget_file = {}
        ctk.CTkLabel(self.area, text=testo, text_color=DIM, font=font(14), justify="center").grid(row=0, column=0, pady=90)

    def _vista_risultati(self, on):
        """on=True: categorie, anteprima e riga riassuntiva; on=False: impostazioni complete."""
        for w in (self.cat, self.ant, self.testa_ris):
            w.grid() if on else w.grid_remove()
        self._mostra_impostazioni(not on)

    def _mostra_impostazioni(self, mostra):
        if mostra:
            self.riassunto.grid_remove()
            self.box.grid()
            self._aggiorna_dest()
            if self.ops:
                self.b_chiudi_imp.pack(side="right")
            else:
                self.b_chiudi_imp.pack_forget()
        else:
            self._aggiorna_riassunto()
            self.box.grid_remove()
            self.riassunto.grid(row=1, column=0, sticky="ew", pady=(0, 8))

    def _aggiorna_riassunto(self):
        modo = self.modo.get()
        dove = {"Sposta": f"spostati in {self.dest.get()}", "Copia": f"copiati in {self.dest.get()}"}.get(
            modo, "lasciati dove sono")
        sens = {3: "prudente", 5: "normale", 8: "aggressivo"}.get(self.soglia, "normale")
        self.l_riass.configure(text=f"{self.sorg.get()}    ·    file da tenere {dove}    ·    simili: {sens}    ·    "
                                    f"{len(self.scelte())} ricerche su {len(self.cerca_var)}")

    def _aggiorna_dest(self):
        """«Cartella finale» serve solo se i file vanno spostati o copiati."""
        lascia = self.modo.get() == "Lascia dove sono"
        for w in self.righe_cartelle[1]:
            w.grid_remove() if lascia else w.grid()

    def _scala(self):
        try:
            return self._get_widget_scaling()
        except Exception:
            return 1.0

    def _larghezza_area(self):
        return max(self.CELLA + 20, self.ris.winfo_width() / self._scala() - 26)

    def _al_ridimensiona(self, _e=None):
        if self._timer_dim:
            self.after_cancel(self._timer_dim)
        self._timer_dim = self.after(180, self._adatta)

    def _adatta(self):
        """Adatta anteprima, testo e numero di colonne alla grandezza della finestra."""
        self._timer_dim = None
        s = self._scala()
        if self.ant.winfo_ismapped():
            # a schermo intero l'anteprima si allarga (circa un quarto dello spazio)
            larga = int(max(280, min(480, self.ris.master.winfo_width() / s * 0.24)))
            if abs(larga - self.ant.cget("width")) > 8:
                self.ant.configure(width=larga)
            w, h = self.ant.winfo_width() / s, self.ant.winfo_height() / s
            lato = int(max(140, min(w - 24, h - 24 - 58 - 130)))
            if abs(lato - self.lato_ant) > 6:
                self.lato_ant = lato
                self.a_img.configure(width=lato, height=lato)
                self.a_info.configure(wraplength=lato)
                if self.attivo:
                    self.mostra(self.attivo)
        self.legenda.configure(wraplength=max(300, self.ris.winfo_width() / s - 260))
        if self.ops and self.gr.get(self.scheda) and int(self._larghezza_area() // self.CELLA) != self._colonne:
            self.disegna()

    def _membri(self, chiave):
        return [x for e in self.gr.get(chiave, []) for x in (e if isinstance(e, list) else [e])]

    def _costruisci_categorie(self):
        """Elenco delle categorie a sinistra: solo quelle con qualcosa dentro."""
        svuota(self.cat_lista)
        self.voci_cat, vuote, r = {}, [], 0
        for titolo, colore_t, elenco in ((("DOPPIONI E SIMILI", DIM, self.SCHEDE_A),
                                          ("FORSE INUTILI", WARN, self.SCHEDE_B),
                                          ("SOGGETTI (IA)", WARN, self.SCHEDE_C))):
            voci = [(k, t) for k, t in elenco if k in self.attive]
            piene = [(k, t) for k, t in voci if self.gr.get(k)]
            vuote += [t for k, t in voci if not self.gr.get(k)]
            if not piene:
                continue
            ctk.CTkLabel(self.cat_lista, text=titolo, font=font(10, True), text_color=colore_t, anchor="w"
                         ).grid(row=r, column=0, sticky="ew", padx=8, pady=(10 if r else 2, 2))
            r += 1
            for k, t in piene:
                f = ctk.CTkFrame(self.cat_lista, fg_color="transparent", corner_radius=8, cursor="hand2")
                f.grid(row=r, column=0, sticky="ew", pady=1)
                r += 1
                f.grid_columnconfigure(0, weight=1)
                nome = ctk.CTkLabel(f, text=t, font=font(12), text_color=TXT, anchor="w", height=26, cursor="hand2")
                nome.grid(row=0, column=0, sticky="w", padx=(10, 4), pady=2)
                segnati = ctk.CTkLabel(f, text="", font=font(10, True), text_color=BAD, height=20, corner_radius=6,
                                       fg_color="transparent", cursor="hand2")
                segnati.grid(row=0, column=1, sticky="e")
                conto = ctk.CTkLabel(f, text="", font=font(11, True), text_color=DIM, height=26, cursor="hand2")
                conto.grid(row=0, column=2, sticky="e", padx=(6, 10))
                for w in (f, nome, segnati, conto):
                    w.bind("<Button-1>", lambda e, k=k: self.vai_scheda(k))
                self.voci_cat[k] = (f, nome, segnati, conto)
        if not self.voci_cat:
            ctk.CTkLabel(self.cat_lista, text="Non ho trovato niente\nda sistemare 👍", font=font(12), text_color=DIM,
                         justify="left").grid(row=r, column=0, sticky="w", padx=8, pady=8)
            r += 1
        if vuote:
            ctk.CTkLabel(self.cat_lista, text="Niente trovato in: " + ", ".join(vuote), font=font(11),
                         text_color=DIM, wraplength=190, justify="left", anchor="w"
                         ).grid(row=r, column=0, sticky="ew", padx=8, pady=(14, 4))

    def _totali(self):
        sel = [x for x in self.ops if self.elimina.get(x["path"])]
        peso = sum(x["dim"] for x in sel)
        self.l_tot.configure(text=f"{len(sel)} da eliminare  ·  {organizer.gb(peso)} liberati" if self.ops else "")
        for k, (f, nome, segnati, conto) in self.voci_cat.items():
            scelta = k == self.scheda
            n_el = sum(1 for x in self._membri(k) if self.elimina.get(x["path"]))
            f.configure(fg_color=tema.tinta(PRIM, .18, CARD) if scelta else "transparent")
            nome.configure(text_color=PRIM if scelta else TXT, font=font(12, scelta))
            segnati.configure(text=f" ✕ {n_el} " if n_el else "", fg_color=tema.tinta(BAD, .18) if n_el else "transparent")
            conto.configure(text=str(len(self.gr.get(k, []))))

    def _colora_chip(self, chiave):
        b, testo = self.chip[chiave]
        on = self.cerca_var[chiave].get()
        b.configure(text=("✓ " if on else "") + testo, fg_color=tema.tinta(PRIM, .2, CARD2) if on else CARD,
                    hover_color=tema.tinta(PRIM, .3, CARD2), text_color=PRIM if on else DIM,
                    border_color=PRIM if on else LINE)
        n = sum(v.get() for v in self.cerca_var.values())
        if hasattr(self, "l_cosa"):
            self.l_cosa.configure(text=f"{n} di {len(self.cerca_var)} attive · clicca per accendere o spegnere")

    def _tutte_le_ricerche(self, valore):
        for v in self.cerca_var.values():
            v.set(valore)

    def scelte(self):
        return {k for k, v in self.cerca_var.items() if v.get()}

    def analizza(self):
        if str(self.b_an.cget("state")) == "disabled":
            return  # analisi già in corso
        if self.sorg.get() and self.modo.get() == "Lascia dove sono":
            self.dest.set(self.sorg.get())  # serve solo per il report e per «Annulla»
        if not self.sorg.get() or not self.dest.get():
            return messagebox.showwarning(APP, "Scegli la cartella delle foto e la cartella finale.")
        sorg, dest = os.path.abspath(self.sorg.get()), os.path.abspath(self.dest.get())
        if os.path.normcase(dest) == os.path.normcase(sorg) and self.modo.get() != "Lascia dove sono":
            # stessa cartella: chiedo se lasciarle lì o ordinarle dentro la stessa cartella
            if messagebox.askyesno(APP, "Hai scelto la stessa cartella.\n\n"
                                        "Sì = lascia le foto dove sono (elimina solo gli scarti)\n"
                                        "No = ordinale per anno e mese dentro questa stessa cartella"):
                self.modo.set("Lascia dove sono")
                self._aggiorna_dest()
        if not self.scelte():
            return messagebox.showwarning(APP, "In «Cosa cercare» spunta almeno una voce.")
        self.b_an.configure(state="disabled", text="Analizzo…")
        self.b_ok.configure(state="disabled")
        for w in (self.cat, self.ant, self.testa_ris):
            w.grid_remove()
        self._messaggio("Analisi in corso… con migliaia di foto può richiedere qualche minuto.")

        def lavora():
            try:
                ops = organizer.analizza(self.sorg.get(), self.dest.get(), self.secondi, self.soglia,
                                         self.app.stato, self.stop, cerca=self.scelte() & set(organizer.TUTTE))
                self.after(0, lambda: self._dopo_analisi(ops))
            except Exception as exc:
                logging.exception("analizza")
                self.app.stato(f"Errore: {exc}")
                self.after(0, lambda m=str(exc): (self._vista_risultati(False), self._messaggio(f"Analisi non riuscita:\n{m}")))
            finally:
                self.after(0, lambda: self.b_an.configure(state="normal", text="1.  Analizza"))
        threading.Thread(target=lavora, daemon=True).start()

    def _dopo_analisi(self, ops):
        self.ops, self.gr = ops, organizer.gruppi(ops)
        self.attive = self.scelte()
        self.elimina = organizer.decisioni_predefinite(ops)
        self.b_ok.configure(state="normal" if ops else "disabled")
        self.b_ia.configure(state="normal" if ops else "disabled")
        self._passo(2)
        # apre la prima scheda che ha qualcosa da controllare
        attive = [k for k, _ in self.SCHEDE if k in self.attive]
        self.scheda = next((k for k in attive if self.gr.get(k)), attive[0] if attive else "Doppioni_esatti")
        self.pagina = 0
        self._costruisci_categorie()
        self._vista_risultati(True)
        self.app.stato(f"{len(ops)} file analizzati. Controlla le categorie a sinistra, poi premi «Conferma».")
        self.update_idletasks()
        self.disegna()

    def analizza_ia(self):
        if not self.ops:
            return
        scelte_ia = self.scelte() & set(soggetti.TUTTE)
        if not self.ia_in_corso and not scelte_ia:
            return messagebox.showinfo(APP, "In «Cosa cercare» spunta almeno una voce tra i «Soggetti (con IA)».")
        if self.ia_in_corso:
            self.stop.set()  # secondo clic = interrompi
            return
        st = soggetti.stato()
        if st == "spento":
            return messagebox.showinfo(APP, "Per riconoscere i soggetti serve Ollama (gratuito):\n"
                                            "1. scaricalo da ollama.com e installalo\n"
                                            "2. riapri questa schermata e premi di nuovo «Soggetti con l'IA».")
        if st == "manca_modello":
            if not messagebox.askyesno(APP, f"Devo scaricare il modello IA «{soggetti.MODELLO}» (circa 3 GB, "
                                            "solo la prima volta). Procedo?"):
                return
        n = sum(1 for x in self.ops if x["tipo"] == "foto" and not x["motivo"])
        if not messagebox.askyesno(APP, f"L'IA guarderà {n} foto, sul tuo PC (non escono dal computer).\n"
                                        "Ci vuole circa 1 secondo a foto: puoi interromperla quando vuoi "
                                        "premendo di nuovo il pulsante.\n\nInizio?"):
            return
        self.stop.clear()
        self.ia_in_corso = True
        self.b_ia.configure(text="■  Interrompi IA")

        def lavora():
            try:
                if st == "manca_modello":
                    self.app.stato("Scarico il modello IA (circa 3 GB)…")
                    soggetti.scarica_modello()
                k = soggetti.analizza_soggetti(self.ops, self.app.stato, self.stop, cerca=scelte_ia)
                self.app.stato(f"IA completata: {k} foto forse inutili, guarda le categorie «Soggetti (IA)» a sinistra.")
                self.after(0, lambda: self._dopo_ia())
            except Exception as exc:
                logging.exception("ia soggetti")
                self.app.stato(f"Errore IA: {exc}")
            finally:
                self.ia_in_corso = False
                self.after(0, lambda: self.b_ia.configure(text="Soggetti con l'IA"))
        threading.Thread(target=lavora, daemon=True).start()

    def _dopo_ia(self):
        self.gr = organizer.gruppi(self.ops)
        self.scheda = next((k for k, _ in self.SCHEDE_C if self.gr.get(k)), self.scheda)
        self.pagina = 0
        self._costruisci_categorie()
        self.disegna()

    # =============================================================== 2. controllo
    def vai_scheda(self, chiave):
        self.scheda, self.pagina = chiave, 0
        self.disegna()

    def vai_pagina(self, passo):
        self.pagina += passo
        self.disegna()

    def disegna(self):
        if not self.ops:
            return
        self._totali()
        elementi = self.gr.get(self.scheda, [])
        raggruppata = self.scheda in ("Doppioni_esatti", "Foto_simili")
        self.l_titolo.configure(text=f"{dict(self.SCHEDE)[self.scheda]}  ·  {len(elementi)}")
        self.legenda.configure(text=self.SPIEGAZIONI[self.scheda] + "\nClic: la vedi in grande  ·  TIENI / ELIMINA: cambi "
                               "scelta  ·  Shift+clic: stessa scelta per tutte fino a lì  ·  tastiera: ← → per muoverti, "
                               "Canc elimina, Invio tieni, Spazio cambia")
        larg = self._larghezza_area()
        self._colonne = max(1, int(larg // self.CELLA))
        if not elementi:
            self.pag_f.pack_forget()
            return self._messaggio("Niente da controllare qui 👍\nScegli un'altra categoria a sinistra.")
        per_pag = self.GRUPPI_PER_PAGINA if raggruppata else self.FILE_PER_PAGINA
        pagine = (len(elementi) - 1) // per_pag + 1
        self.pagina = max(0, min(self.pagina, pagine - 1))
        self.l_pag.configure(text=f"{self.pagina + 1} / {pagine}")
        if pagine > 1:
            self.pag_f.pack(side="left", padx=(0, 10))
        else:
            self.pag_f.pack_forget()
        svuota(self.area)
        self.widget_file = {}
        parte = elementi[self.pagina * per_pag:(self.pagina + 1) * per_pag]
        self._ordine = [x for e in parte for x in (e if raggruppata else [e])]
        self._migliori = {e[0]["path"] for e in parte} if raggruppata else set()
        if raggruppata:
            # gruppi uno accanto all'altro finché c'è spazio, poi si va a capo
            riga, usato, r = None, 0, 0
            for gruppo in parte:
                per_riga = min(len(gruppo), self._colonne)
                largo = per_riga * self.CELLA + 16
                if riga is None or usato + largo > larg:
                    riga = ctk.CTkFrame(self.area, fg_color="transparent")
                    riga.grid(row=r, column=0, sticky="w")
                    r, usato = r + 1, 0
                g = card(riga, corner_radius=12)
                g.pack(side="left", anchor="n", padx=(0, 8), pady=4)
                usato += largo + 8
                data = gruppo[0]["data"]
                ctk.CTkLabel(g, text=f"{data:%d/%m/%Y %H:%M}  ·  {len(gruppo)} foto", font=font(11), text_color=DIM,
                             height=20).pack(anchor="w", padx=10, pady=(6, 0))
                fila = ctk.CTkFrame(g, fg_color="transparent")
                fila.pack(anchor="w", padx=5, pady=(0, 5))
                for j, x in enumerate(gruppo):
                    self._miniatura(fila, x, migliore=(j == 0)).grid(row=j // per_riga, column=j % per_riga,
                                                                      padx=3, pady=3)
        else:
            griglia = ctk.CTkFrame(self.area, fg_color="transparent")
            griglia.grid(row=0, column=0, sticky="w")
            for i, x in enumerate(parte):
                self._miniatura(griglia, x).grid(row=i // self._colonne, column=i % self._colonne, padx=3, pady=3)
        primo = parte[0][0] if raggruppata else parte[0]
        self.mostra(primo)

    def _miniatura(self, master, x, migliore=False):
        box = ctk.CTkFrame(master, fg_color=CARD, corner_radius=12, border_width=3)
        img = ctk.CTkLabel(box, text="…", width=self.LATO, height=self.LATO, fg_color=CARD2, corner_radius=10,
                           font=font(26), text_color=DIM, cursor="hand2")
        img.pack(padx=4, pady=(4, 2))
        if x["tipo"] == "foto":
            self.mini.carica(x["path"], self.LATO, lambda ci, w=img: w.winfo_exists() and w.configure(image=ci, text=""))
        else:
            sec = organizer.durata_video(x["path"])
            img.configure(text=f"🎬\n{sec:.1f} s" if sec else "🎬", font=font(18))
            self.mini.carica(x["path"], self.LATO, lambda ci, w=img, sec=sec: w.winfo_exists() and w.configure(
                image=ci, text=f"▶ {sec:.0f}s" if sec else "▶", compound="center", text_color="#ffffff"))
        stato = ctk.CTkButton(box, text="", height=24, corner_radius=7, font=font(11, True), border_width=0,
                              width=self.LATO, command=lambda: self.cambia(x))
        stato.pack(padx=4, pady=(1, 1))
        info = organizer.gb(x["dim"]) + (f" · {x['pixel'] / 1e6:.1f} MP" if x.get("pixel") else "")
        if x.get("nota") and not migliore:
            info = x["nota"]
        ctk.CTkLabel(box, text=("★ MIGLIORE · " if migliore else "") + info, font=font(10), text_color=DIM, height=18,
                     width=self.LATO).pack(pady=(0, 4))
        self.widget_file.setdefault(x["path"], []).append((box, stato))
        self._colora(x["path"])
        for w in (box, img):
            w.bind("<Button-1>", lambda e, x=x: self._clic_foto(e, x))
            w.bind("<Double-Button-1>", lambda _, x=x: self.apri(x))
        return box

    def _colora(self, path):
        el = self.elimina.get(path)
        c = BAD if el else ACC
        sel = self.attivo is not None and self.attivo["path"] == path
        for box, stato in self.widget_file.get(path, []):
            if box.winfo_exists():
                box.configure(border_color=c, fg_color=CARD_SEL if sel else CARD)
                stato.configure(text="✕  ELIMINA" if el else "✓  TIENI", text_color=c, fg_color=tema.tinta(c, .16),
                                hover_color=tema.tinta(c, .3))

    def cambia(self, x):
        """Tieni ↔ elimina per un file."""
        self.elimina[x["path"]] = not self.elimina.get(x["path"])
        self._colora(x["path"])
        if self.attivo is x:
            self._aggiorna_anteprima()
        self._totali()

    def clic(self, x):
        self.mostra(x)

    def _clic_foto(self, evento, x):
        """Clic = anteprima. Shift+clic = dalla foto selezionata fino a questa, tutte con la scelta opposta a questa."""
        if evento is not None and evento.state & 0x0001 and self.attivo in self._ordine and x in self._ordine:
            a, b = sorted((self._ordine.index(self.attivo), self._ordine.index(x)))
            valore = not self.elimina.get(x["path"])
            for y in self._ordine[a:b + 1]:
                if valore and y["path"] in self._migliori:
                    continue  # la foto migliore di un gruppo non si elimina in blocco
                self.elimina[y["path"]] = valore
                self._colora(y["path"])
            self._totali()
        self.mostra(x)

    def _tasto(self, e):
        """Scelta rapida da tastiera mentre si controllano i risultati."""
        if not self.ops or not self._ordine or not self.winfo_ismapped() or self.attivo not in self._ordine:
            return
        try:
            fuoco = self.focus_get()
        except Exception:
            fuoco = None
        if fuoco is not None and fuoco.winfo_class() in ("Entry", "Text", "TEntry"):
            return  # sta scrivendo in un campo
        k = e.keysym
        if k in ("Right", "Down"):
            self._sposta(1)
        elif k in ("Left", "Up"):
            self._sposta(-1)
        elif k in ("Delete", "BackSpace", "Return", "KP_Enter", "space"):
            x = self.attivo
            self.elimina[x["path"]] = {"Delete": True, "BackSpace": True}.get(k, False if k != "space"
                                                                             else not self.elimina.get(x["path"]))
            self._colora(x["path"])
            self._aggiorna_anteprima()
            self._totali()
            self._sposta(1)
        else:
            return
        return "break"

    def _sposta(self, passo):
        i = self._ordine.index(self.attivo) + passo
        if 0 <= i < len(self._ordine):
            self.mostra(self._ordine[i])
            self._rendi_visibile(self._ordine[i])
        elif i >= len(self._ordine):
            per_pag = self.GRUPPI_PER_PAGINA if self.scheda in ("Doppioni_esatti", "Foto_simili") else self.FILE_PER_PAGINA
            if (self.pagina + 1) * per_pag < len(self.gr.get(self.scheda, [])):
                self.vai_pagina(1)
                self.app.stato("Pagina successiva.")
            else:
                self.app.stato("Fine della categoria: scegline un'altra a sinistra oppure premi «Conferma».")

    def _rendi_visibile(self, x):
        """Scorre la lista in modo che la foto selezionata si veda."""
        try:
            box = self.widget_file[x["path"]][0][0]
            canvas = self.area._parent_canvas
            alto = max(1, self.area.winfo_height())
            y = box.winfo_rooty() - self.area.winfo_rooty()
            inizio, fine = canvas.yview()
            if y < inizio * alto or y + box.winfo_height() > fine * alto:
                canvas.yview_moveto(max(0.0, (y - 20) / alto))
        except Exception:
            pass

    def toggle_attivo(self):
        if self.attivo:
            self.cambia(self.attivo)

    def tutti(self, valore):
        elementi = self.gr.get(self.scheda, [])
        for e in elementi:
            membri = e[1:] if isinstance(e, list) else [e]  # nei gruppi la migliore non si tocca
            for x in membri:
                self.elimina[x["path"]] = valore
                self._colora(x["path"])
        self._aggiorna_anteprima()
        self._totali()

    def mostra(self, x):
        prima, self.attivo = self.attivo, x
        if prima is not None and prima is not x:
            self._colora(prima["path"])
        self._colora(x["path"])
        lato = self.lato_ant
        if x["tipo"] == "video":
            sec = organizer.durata_video(x["path"])
            self.a_img.configure(image=None, text=f"🎬\n\nVideo{f' di {sec:.1f} secondi' if sec else ''}\n\n"
                                                  "premi «Apri» per guardarlo")
            self.mini.carica(x["path"], lato, lambda ci: self.attivo is x and self.a_img.configure(
                image=ci, text="▶  premi «Apri»", compound="bottom"), adatta=False)
        else:
            self.a_img.configure(image=None, text="…")
            self.mini.carica(x["path"], lato, lambda ci: self.attivo is x and self.a_img.configure(image=ci, text=""),
                             adatta=False)
        dettagli = [os.path.basename(x["path"]), f"{x['data']:%d/%m/%Y %H:%M}", organizer.gb(x["dim"])]
        if x.get("pixel"):
            dettagli.append(f"{x['pixel'] / 1e6:.1f} megapixel")
        if x.get("nota"):
            dettagli.append(f"Perché: {x['nota']}")
        if x.get("anche"):
            nomi = dict(self.SCHEDE)
            dettagli.append("Anche in: " + ", ".join(nomi.get(m, m) for m in x["anche"]))
        self.a_info.configure(text="\n".join(dettagli))
        self._aggiorna_anteprima()

    def _aggiorna_anteprima(self):
        if self.attivo:
            el = self.elimina.get(self.attivo["path"])
            self.b_toggle.configure(text="✓  Tienila" if el else "✕  Eliminala",
                                    fg_color=ACC if el else BAD, hover_color=ACC_H if el else BAD,
                                    text_color="#ffffff", border_width=0)

    def apri(self, x=None):
        x = x or self.attivo
        if x and hasattr(os, "startfile"):
            try:
                os.startfile(x["path"])
            except OSError:
                logging.exception("apri file")

    # =============================================================== 3. conferma
    def conferma(self):
        if not self.ops:
            return
        sel = [x for x in self.ops if self.elimina.get(x["path"])]
        resto = len(self.ops) - len(sel)
        modo = self.modo.get()
        lascia, copia = modo == "Lascia dove sono", modo == "Copia"
        seconda = (f"• gli altri {resto} file restano dove sono" if lascia else
                   f"• {resto} file saranno {'copiati' if copia else 'spostati'} in:\n  {self.dest.get()}\n"
                   "  ordinati per anno e mese")
        if not messagebox.askyesno(APP, f"• {len(sel)} file andranno nel Cestino ({organizer.gb(sum(x['dim'] for x in sel))})\n"
                                        f"{seconda}\n\nProcedo?"):
            return
        self.b_ok.configure(state="disabled", text="Lavoro…")
        self._passo(3)

        def lavora():
            try:
                el, fatti = organizer.completa(self.ops, self.elimina, self.dest.get(), copia=copia,
                                               cestino=revisione.nel_cestino, log=self.app.stato, stop=self.stop,
                                               lascia=lascia)
                self.after(0, lambda: self._fine(el, fatti))
            except Exception as exc:
                logging.exception("completa")
                self.app.stato(f"Errore: {exc}")
            finally:
                self.after(0, lambda: self.b_ok.configure(text="3.  Conferma"))
        threading.Thread(target=lavora, daemon=True).start()

    def _fine(self, eliminati, fatti):
        lascia = self.modo.get() == "Lascia dove sono"
        if lascia:
            # i file tenuti sono rimasti al loro posto: si può continuare a controllare le altre schede
            # (es. dopo i doppioni, le foto scure o di bassa qualità) senza rifare l'analisi
            self.ops = [x for x in self.ops if os.path.exists(x["path"])]
            self.gr = organizer.gruppi(self.ops)
            self.elimina = {}
            self._passo(2)
            self.b_ok.configure(state="normal" if self.ops else "disabled")
            self.app.stato(f"Fatto: {eliminati} file nel Cestino. Puoi continuare con le altre schede "
                           "(le foto restano tutte da tenere finché non le segni).")
            self._costruisci_categorie()
            self.disegna()
            if not self.gr.get(self.scheda):
                self._messaggio(f"✓  {eliminati} file nel Cestino (recuperabili dal Cestino di Windows).\n\n"
                                "Scegli un'altra categoria a sinistra per continuare a controllare.")
            return
        self.ops, self.gr, self.elimina = [], {}, {}
        self._totali()
        self._vista_risultati(False)
        self._passo(1)
        svuota(self.area)
        box = card(self.area, corner_radius=16)
        box.grid(row=0, column=0, pady=60)
        ctk.CTkLabel(box, text="✓  Fatto!", font=font(26, True), text_color=ACC).pack(padx=40, pady=(30, 6))
        ctk.CTkLabel(box, text=f"{eliminati} file nel Cestino  ·  " +
                     (f"{fatti} file sistemati per anno e mese" if fatti else "gli altri file sono rimasti dove erano"),
                     font=font(14), text_color=TXT).pack(padx=40)
        ctk.CTkLabel(box, text="I file eliminati restano nel Cestino di Windows finché non lo svuoti.",
                     font=font(12), text_color=DIM).pack(padx=40, pady=(6, 16))
        riga = ctk.CTkFrame(box, fg_color="transparent")
        riga.pack(pady=(0, 30))
        bottone(riga, "Apri la cartella finale", lambda: hasattr(os, "startfile") and os.startfile(self.dest.get()),
                primario=False, width=200).pack(side="left", padx=6)

        def di_nuovo():
            self.sorg.set(self.dest.get())
            self.modo.set("Lascia dove sono")
            self.analizza()
        bottone(riga, "Analizza la cartella finale", di_nuovo, width=220).pack(side="left", padx=6)

    def annulla(self):
        if not self.dest.get():
            return messagebox.showinfo(APP, "Scegli prima la cartella finale usata.")
        if messagebox.askyesno(APP, "Rimettere i file spostati nella loro cartella di origine?\n"
                                    "(I file nel Cestino si recuperano dal Cestino di Windows.)"):
            threading.Thread(target=lambda: organizer.annulla(self.dest.get(), self.app.stato), daemon=True).start()


# =========================================================================== pagina sincronizza
class PaginaSincronizza(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        imp = sincronizza.carica_impostazioni()
        self.pc = ctk.StringVar(value=imp.get("cartella_pc", ""))
        self.tel = ctk.StringVar(value=imp.get("cartella_tel", "/sdcard/Movies/DeviceDesk"))
        self.specchio = ctk.BooleanVar(value=imp.get("specchio", False))
        self.auto = ctk.BooleanVar(value=imp.get("auto", False))
        self.altrove = ctk.BooleanVar(value=imp.get("altrove", True))
        self.ordina = ctk.BooleanVar(value=imp.get("ordina", False))
        self.titoli = ctk.BooleanVar(value=imp.get("titoli", True))
        self.ordina_pc = ctk.BooleanVar(value=imp.get("ordina_pc", False))
        self.doppia = ctk.BooleanVar(value=imp.get("doppia", True))
        self.wifi = list(imp.get("wifi", []))
        self.stop = threading.Event()
        self.in_corso = False
        self.ultima_firma, self.ultimo_tel = None, None
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(4, weight=1)

        intestazione(self, "Al telefono", "Metti film e serie in una cartella del PC: arrivano sul telefono via "
                     "cavo o Wi-Fi, completi e senza doppioni.", "🔄").grid(row=0, column=0, rowspan=2, sticky="ew", pady=(0, 14))

        box = card(self, corner_radius=16)
        box.grid(row=2, column=0, sticky="ew")
        box.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(box, text="Cartella del PC", font=font(13), text_color=DIM).grid(row=0, column=0, sticky="w", padx=16, pady=8)
        ctk.CTkEntry(box, textvariable=self.pc, height=36, corner_radius=9, border_width=1, border_color=LINE, fg_color=CARD2, text_color=TXT
                     ).grid(row=0, column=1, sticky="ew", pady=8)
        bottone(box, "Scegli…", lambda: self.pc.set(filedialog.askdirectory() or self.pc.get()),
                primario=False, width=90).grid(row=0, column=2, padx=16)
        ctk.CTkLabel(box, text="Cartella del telefono", font=font(13), text_color=DIM).grid(row=1, column=0, sticky="w", padx=16, pady=8)
        ctk.CTkComboBox(box, variable=self.tel, height=36, corner_radius=9, border_width=1, border_color=LINE, fg_color=CARD2, text_color=TXT,
                        button_color=LINE, values=["/sdcard/Movies/DeviceDesk"] + sincronizza.CARTELLE_TELEFONO
                        ).grid(row=1, column=1, sticky="ew", pady=8)
        bottone(box, "Sfoglia…", self.sfoglia_telefono, primario=False, width=90).grid(row=1, column=2, padx=16)
        opz = ctk.CTkFrame(box, fg_color="transparent")
        opz.grid(row=2, column=0, columnspan=3, sticky="w", padx=16, pady=(4, 14))
        ctk.CTkCheckBox(opz, text="Sincronizza da solo quando colleghi il telefono o aggiungi file", variable=self.auto,
                        fg_color=PRIM, hover_color=PRIM_H, checkmark_color="#ffffff", border_color=LINE2, text_color=TXT, font=font(12),
                        command=self.salva).pack(anchor="w", pady=2)
        ctk.CTkCheckBox(opz, text="Non copiare i file già presenti altrove sul telefono (stesso nome e dimensione)",
                        variable=self.altrove, fg_color=PRIM, hover_color=PRIM_H, checkmark_color="#ffffff",
                        border_color=LINE2, text_color=TXT, font=font(12), command=self.salva).pack(anchor="w", pady=2)
        ctk.CTkCheckBox(opz, text="Togli dal telefono i file che cancelli dal PC (solo quelli copiati da DeviceDesk)",
                        variable=self.specchio, fg_color=WARN, hover_color=WARN, checkmark_color="#ffffff",
                        border_color=LINE2, text_color=TXT, font=font(12), command=self.salva).pack(anchor="w", pady=2)
        ctk.CTkCheckBox(opz, text="Più veloce: se il telefono è collegato sia col cavo sia in Wi-Fi, usa tutti e due insieme",
                        variable=self.doppia, fg_color=PRIM, hover_color=PRIM_H, checkmark_color="#ffffff",
                        border_color=LINE2, text_color=TXT, font=font(12), command=self.salva).pack(anchor="w", pady=2)
        riga_s = ctk.CTkFrame(opz, fg_color="transparent")
        riga_s.pack(anchor="w", pady=(8, 2))
        ctk.CTkCheckBox(riga_s, text="Serie TV e film: rinomina e ordina per serie e stagione (Serie TV › Nome › Stagione 01)",
                        variable=self.ordina, fg_color=PRIM, hover_color=PRIM_H, checkmark_color="#ffffff",
                        border_color=LINE2, text_color=TXT, font=font(12, True), command=self.salva).pack(side="left")
        bottone(riga_s, "Anteprima nomi", self.anteprima, primario=False, width=130, height=28).pack(side="left", padx=10)
        ctk.CTkCheckBox(opz, text="Metti il titolo dell'episodio nel nome, se c'è (es. «Dark - S01E03 - Passato e presente»)",
                        variable=self.titoli, fg_color=PRIM, hover_color=PRIM_H, checkmark_color="#ffffff",
                        border_color=LINE2, text_color=TXT, font=font(12), command=self.salva).pack(anchor="w", padx=(28, 0),
                                                                                                    pady=2)
        ctk.CTkCheckBox(opz, text="Sistema i nomi anche nella cartella del PC (si può annullare dall'anteprima)",
                        variable=self.ordina_pc, fg_color=PRIM, hover_color=PRIM_H, checkmark_color="#ffffff",
                        border_color=LINE2, text_color=TXT, font=font(12), command=self.salva).pack(anchor="w", padx=(28, 0),
                                                                                                    pady=2)

        wf = ctk.CTkFrame(box, fg_color=CARD2, corner_radius=12)
        wf.grid(row=3, column=0, columnspan=3, sticky="ew", padx=16, pady=(0, 14))
        ctk.CTkLabel(wf, text="📶  COLLEGAMENTO WI-FI", font=font(11, True), text_color=DIM).pack(side="left", padx=12, pady=10)
        self.l_wifi = ctk.CTkLabel(wf, text="non configurato" if not self.wifi else f"ultimo: {self.wifi[-1]}",
                                   font=font(12), text_color=DIM)
        self.l_wifi.pack(side="left", padx=6)
        bottone(wf, "Associa senza cavo (codice)", self.associa_dialogo, primario=False, width=210
                ).pack(side="right", padx=(4, 10), pady=8)
        bottone(wf, "Attiva Wi-Fi (con cavo collegato)", self.attiva_wifi, primario=False, width=240
                ).pack(side="right", padx=4, pady=8)

        az = ctk.CTkFrame(self, fg_color="transparent")
        az.grid(row=3, column=0, sticky="ew", pady=12)
        self.b_vai = bottone(az, "🔄  Sincronizza ora", self.avvia, width=180)
        self.b_vai.pack(side="left")
        bottone(az, "Controlla differenze", self.differenze, primario=False, width=170).pack(side="left", padx=8)
        self.b_stop = bottone(az, "■  Ferma", lambda: self.stop.set(), primario=False, width=100, state="disabled")
        self.b_stop.pack(side="left")

        stato = card(self, corner_radius=16)
        stato.grid(row=4, column=0, sticky="nsew")
        stato.grid_columnconfigure(0, weight=1)
        stato.grid_rowconfigure(3, weight=1)
        self.l_file = ctk.CTkLabel(stato, text="Pronto.", font=font(14, True), text_color=TXT, anchor="w")
        self.l_file.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 4))
        self.barra = ctk.CTkProgressBar(stato, height=12, progress_color=ACC, fg_color=CARD2)
        self.barra.grid(row=1, column=0, sticky="ew", padx=16)
        self.barra.set(0)
        self.l_dett = ctk.CTkLabel(stato, text="", font=font(12), text_color=DIM, anchor="w")
        self.l_dett.grid(row=2, column=0, sticky="ew", padx=16, pady=(4, 6))
        self.log = ctk.CTkTextbox(stato, fg_color=CARD2, corner_radius=10, font=("Consolas", 12), text_color=TXT)
        self.log.grid(row=3, column=0, sticky="nsew", padx=16, pady=(0, 16))

        self.after(3000, self._ciclo_auto)

    # ------------------------------------------------------------ utilità
    def salva(self):
        sincronizza.salva_impostazioni({"cartella_pc": self.pc.get(), "cartella_tel": self.tel.get(),
                                        "specchio": self.specchio.get(), "auto": self.auto.get(),
                                        "altrove": self.altrove.get(), "ordina": self.ordina.get(),
                                        "titoli": self.titoli.get(), "ordina_pc": self.ordina_pc.get(),
                                        "doppia": self.doppia.get(),
                                        "wifi": self.wifi[-5:]})

    def scrivi(self, msg):
        self.after(0, lambda: (self.log.insert("end", msg + "\n"), self.log.see("end")))
        self.app.stato(msg)

    def _telefono(self, avvisa=True):
        d = self.app.pagine["telefoni"].dispositivo
        if d and d["tipo"] == "android" and d["stato"] == "device":
            return d["seriale"]
        try:
            if not android.percorso_adb():
                android.scarica_adb(self.scrivi)
            pronti = [x["seriale"] for x in android.dispositivi() if x["stato"] == "device"]
            if not pronti and (self.wifi or avvisa):
                if android.riconnetti(reversed(self.wifi), self.scrivi):
                    pronti = [x["seriale"] for x in android.dispositivi() if x["stato"] == "device"]
        except Exception:
            pronti = []
        if pronti:
            pronti.sort(key=android.e_wifi)  # prima il cavo (più veloce), poi il Wi-Fi
            return pronti[0]
        if avvisa:
            self.after(0, lambda: messagebox.showinfo(APP, "Nessun telefono trovato. Collegalo con il cavo (Debug USB attivo) "
                                                           "oppure configura il Wi-Fi qui sopra."))
        return None

    def _controlla(self):
        if not self.pc.get() or not os.path.isdir(self.pc.get()):
            messagebox.showwarning(APP, "Scegli una cartella del PC valida.")
            return False
        if not self.tel.get().startswith("/sdcard/"):
            messagebox.showwarning(APP, "La cartella del telefono deve iniziare con /sdcard/")
            return False
        self.salva()
        return True

    def _avanzamento(self, a):
        def aggiorna():
            frazione = a["byte"] / a["tot_byte"] if a["tot_byte"] else 1
            self.barra.set(frazione)
            mancano = (a["tot_byte"] - a["byte"]) / a["velocita"] if a["velocita"] > 0 else 0
            self.l_file.configure(text=f"{a['file']}")
            self.l_dett.configure(text=("cavo + Wi-Fi  ·  " if a.get("strade", 1) > 1 else "") +
                                  f"file {a['n']} di {a['tot_file']}  ·  {organizer.gb(a['byte'])} di "
                                       f"{organizer.gb(a['tot_byte'])} ({frazione:.0%})  ·  "
                                       f"{a['velocita'] / 1024**2:.0f} MB/s  ·  mancano circa {int(mancano // 60)} min")
        self.after(0, aggiorna)

    # ------------------------------------------------------------ cartella del telefono e serie TV
    def sfoglia_telefono(self):
        def lavora():
            ser = self._telefono()
            if ser:
                self.after(0, lambda: FinestraCartelleTel(self, ser, self.tel.get(),
                                                          lambda p: (self.tel.set(p), self.salva())))
        threading.Thread(target=lavora, daemon=True).start()

    def anteprima(self):
        if not self.pc.get() or not os.path.isdir(self.pc.get()):
            return messagebox.showwarning(APP, "Scegli prima la cartella del PC.")
        self.app.stato("Preparo l'anteprima e controllo i nomi delle serie online…")
        FinestraAnteprima(self, self.pc.get(), self.titoli.get(), self.scrivi)

    # ------------------------------------------------------------ Wi-Fi
    def _ricorda_wifi(self, indirizzo):
        if indirizzo in self.wifi:
            self.wifi.remove(indirizzo)
        self.wifi.append(indirizzo)
        self.salva()
        self.after(0, lambda: self.l_wifi.configure(text=f"attivo: {indirizzo}", text_color=ACC))

    def attiva_wifi(self):
        def lavora():
            try:
                if not android.percorso_adb():
                    android.scarica_adb(self.scrivi)
                cavo = [x["seriale"] for x in android.dispositivi() if x["stato"] == "device" and not android.e_wifi(x["seriale"])]
                if not cavo:
                    return self.after(0, lambda: messagebox.showinfo(APP, "Collega prima il telefono con il cavo (Debug USB attivo)."))
                ind = android.attiva_wifi_da_cavo(cavo[0], self.scrivi)
                self._ricorda_wifi(ind)
                self.after(0, lambda: messagebox.showinfo(APP, "Fatto! Ora puoi staccare il cavo: la sincronizzazione "
                                                               "funziona via Wi-Fi finché non riavvii il telefono.\n\n"
                                                               "Per non dipendere dal cavo usa «Associa senza cavo»."))
            except Exception as exc:
                logging.exception("wifi")
                self.scrivi(f"Wi-Fi non attivato: {exc}")
        threading.Thread(target=lavora, daemon=True).start()

    def associa_dialogo(self):
        w = ctk.CTkToplevel(self)
        w.title("Associa il telefono via Wi-Fi")
        w.geometry("520x470")
        w.configure(fg_color=CARD2)
        w.transient(self)
        w.after(100, w.grab_set)
        guida = ("Sul telefono (stessa rete Wi-Fi del PC):\n"
                 "1. Impostazioni › Opzioni sviluppatore › Debug wireless › attivalo\n"
                 "2. Tocca «Associa dispositivo con codice di accoppiamento»\n"
                 "3. Scrivi qui sotto l'indirizzo IP e porta e il codice che vedi\n"
                 "4. Poi, nella schermata Debug wireless, copia «Indirizzo IP e porta»")
        ctk.CTkLabel(w, text=guida, font=font(12), text_color=TXT, justify="left").pack(anchor="w", padx=20, pady=(18, 10))
        campi = {}
        for chiave, etichetta, esempio in (("pair", "Indirizzo per l'associazione", "192.168.1.23:41235"),
                                           ("codice", "Codice di 6 cifre", "123456"),
                                           ("connetti", "Indirizzo IP e porta (schermata Debug wireless)", "192.168.1.23:37011")):
            ctk.CTkLabel(w, text=etichetta, font=font(12), text_color=DIM).pack(anchor="w", padx=20, pady=(6, 0))
            e = ctk.CTkEntry(w, placeholder_text=esempio, height=36, fg_color=CARD, border_width=0)
            e.pack(fill="x", padx=20)
            campi[chiave] = e
        esito = ctk.CTkLabel(w, text="", font=font(12), text_color=DIM)
        esito.pack(pady=8)

        def vai():
            p, c, k = (campi[x].get().strip() for x in ("pair", "codice", "connetti"))
            if not (p and c and k):
                return esito.configure(text="Compila tutti e tre i campi.", text_color=WARN)
            esito.configure(text="Associo…", text_color=DIM)

            def lavora():
                try:
                    if not android.percorso_adb():
                        android.scarica_adb(self.scrivi)
                    android.associa(p, c, self.scrivi)
                    if not android.connetti(k):
                        raise android.ErroreAndroid("associato, ma la connessione non riesce: controlla «Indirizzo IP e porta»")
                    self._ricorda_wifi(k)
                    self.after(0, lambda: (esito.configure(text="✓ Collegato via Wi-Fi!", text_color=ACC),
                                           w.after(1500, w.destroy)))
                except Exception as exc:
                    self.after(0, lambda: esito.configure(text=f"Errore: {exc}", text_color=BAD))
            threading.Thread(target=lavora, daemon=True).start()
        bottone(w, "Associa e collega", vai, width=200).pack(pady=(0, 16))

    # ------------------------------------------------------------ azioni
    def differenze(self):
        if not self._controlla():
            return

        def lavora():
            ser = self._telefono()
            if not ser:
                return
            try:
                loc = sincronizza.elenco_locale(self.pc.get())
                if self.ordina.get():
                    loc = catalogo.applica_a_locali(loc, self.titoli.get(), self.pc.get())
                rem = sincronizza.elenco_remoto(ser, self.tel.get())
                cop, tog, _ = sincronizza.piano(loc, rem, self.specchio.get(),
                                                sincronizza.copiati_prima(android.id_stabile(ser), self.tel.get()))
                self.scrivi(f"Sul PC: {len(loc)} file · sul telefono: {len(rem)} file")
                if self.altrove.get() and cop:
                    altrove = sincronizza.cerca_altrove(ser, [os.path.basename(r) for r in cop], self.tel.get())
                    cop, presenti, diversi = sincronizza.filtra_gia_presenti(cop, loc, altrove)
                    for r, dove in presenti:
                        self.scrivi(f"  = già sul telefono: {r}  →  {dove}")
                    for r, dove in diversi:
                        self.scrivi(f"  ! stesso nome ma dimensione diversa (forse incompleto): {dove}")
                self.scrivi(f"Da copiare: {len(cop)} ({organizer.gb(sum(loc[r][0] for r in cop))})")
                for r in cop[:30]:
                    self.scrivi(f"  + {r}")
                if tog:
                    self.scrivi(f"Da togliere dal telefono: {len(tog)}")
                    for r in tog[:30]:
                        self.scrivi(f"  – {r}")
            except Exception as exc:
                logging.exception("differenze")
                self.scrivi(f"Errore: {exc}")
        threading.Thread(target=lavora, daemon=True).start()

    def avvia(self, automatico=False):
        if self.in_corso or (not automatico and not self._controlla()):
            return
        self.in_corso = True
        self.stop.clear()
        self.b_vai.configure(state="disabled", text="Sincronizzo…")
        self.b_stop.configure(state="normal")
        self.barra.set(0)

        def lavora():
            try:
                ser = self._telefono(avvisa=not automatico)
                if ser:
                    if automatico:
                        self.scrivi("Sincronizzazione automatica…")
                    sincronizza.sincronizza(ser, self.pc.get(), self.tel.get(), self.specchio.get(),
                                            self.scrivi, self._avanzamento, self.stop,
                                            controlla_altrove=self.altrove.get(), ordina=self.ordina.get(),
                                            titoli=self.titoli.get(), ordina_pc=self.ordina_pc.get(),
                                            seriali_extra=sincronizza.altre_strade(ser) if self.doppia.get() else None)
                    self.ultima_firma = sincronizza.firma_cartella(self.pc.get())
                    self.ultimo_tel = ser
                    self.after(0, lambda: (self.barra.set(1), self.l_file.configure(text="Sincronizzato ✓")))
                    if automatico:
                        self.app.notifica("Telefono sincronizzato", f"La cartella {os.path.basename(self.pc.get())} "
                                                                    "è aggiornata sul telefono.")
            except Exception as exc:
                logging.exception("sincronizza")
                self.scrivi(f"Errore: {exc}")
            finally:
                self.in_corso = False
                self.after(0, lambda: (self.b_vai.configure(state="normal", text="🔄  Sincronizza ora"),
                                       self.b_stop.configure(state="disabled")))
        threading.Thread(target=lavora, daemon=True).start()

    def _ciclo_auto(self):
        """Ogni 15 secondi: se è attiva la modalità automatica e c'è qualcosa di nuovo, sincronizza."""
        def controlla():
            try:
                if not (self.auto.get() and self.pc.get() and os.path.isdir(self.pc.get())) or self.in_corso:
                    return
                if not android.percorso_adb():
                    return
                pronti = [x["seriale"] for x in android.dispositivi() if x["stato"] == "device"]
                if not pronti and self.wifi and android.riconnetti(reversed(self.wifi)):
                    pronti = [x["seriale"] for x in android.dispositivi() if x["stato"] == "device"]
                if not pronti:
                    self.ultimo_tel = None
                    return
                pronti.sort(key=android.e_wifi)
                firma = sincronizza.firma_cartella(self.pc.get())
                if pronti[0] != self.ultimo_tel or firma != self.ultima_firma:
                    self.after(0, lambda: self.avvia(automatico=True))
            except Exception:
                logging.exception("ciclo auto")
            finally:
                self.after(15000, self._ciclo_auto)
        threading.Thread(target=controlla, daemon=True).start()


# =========================================================================== pagina questo PC
class PaginaPC(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.dati = None
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)
        testa = intestazione(self, "Questo PC", "Diagnosi, temperature, dischi, programmi all'avvio, driver e spazio.", "🖥")
        testa.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        self.b_diag = bottone(testa.azioni, "🩺  Diagnostica il PC", self.diagnostica, width=190)
        self.b_diag.pack(side="right")
        self.SCHEDE = {"Diagnosi": None, "Temperature": VistaTemperature, "Dischi": VistaDischi, "Avvio": VistaAvvio,
                       "Driver": VistaDriver, "Spazio": VistaSpazio, "Stress test": VistaStress}
        self.tab = schede(self, list(self.SCHEDE), self.mostra_scheda)
        self.tab.grid(row=1, column=0, sticky="w", pady=(0, 12))
        self.contenuto = ctk.CTkFrame(self, fg_color="transparent")
        self.contenuto.grid(row=2, column=0, sticky="nsew")
        self.contenuto.grid_columnconfigure(0, weight=1)
        self.contenuto.grid_rowconfigure(0, weight=1)

        diag = ctk.CTkFrame(self.contenuto, fg_color="transparent")
        diag.grid_columnconfigure(0, weight=1)
        diag.grid_rowconfigure(1, weight=1)
        self.viste = {"Diagnosi": diag}
        az = ctk.CTkFrame(diag, fg_color="transparent")
        az.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        for testo, cmd in (("🧹 Pulisci temporanei", self.pulisci),
                           ("⟳ Windows Update", lambda: self._apri("ms-settings:windowsupdate")),
                           ("💽 Ottimizza unità", lambda: self._apri("dfrgui")),
                           ("🛡 Sicurezza", lambda: self._apri("windowsdefender:"))):
            bottone(az, testo, cmd, primario=False, width=160).pack(side="left", padx=(0, 6))

        self.area = ctk.CTkScrollableFrame(diag, fg_color="transparent", scrollbar_button_color=LINE2)
        self.area.grid(row=1, column=0, sticky="nsew")
        self.area.grid_columnconfigure(0, weight=1)
        vuoto(self.area, "🩺", "Controllo completo del PC", "Premi «Diagnostica il PC»: controllo dischi, aggiornamenti, "
              "antivirus, stabilità, temperature e programmi all'avvio. Non modifico niente.").grid(row=0, column=0, pady=70)
        self.tab.set("Diagnosi")
        self.mostra_scheda("Diagnosi")

    def mostra_scheda(self, nome):
        if nome not in self.viste:
            self.viste[nome] = self.SCHEDE[nome](self.contenuto, self.app)
        for v in self.viste.values():
            v.grid_forget()
        self.viste[nome].grid(row=0, column=0, sticky="nsew")
        if self.tab.get() != nome:
            self.tab.set(nome)

    def _apri(self, cosa):
        try:
            os.startfile(cosa)
        except Exception as exc:
            self.app.stato(f"Non riesco ad aprire {cosa}: {exc}")

    def diagnostica(self):
        self.b_diag.configure(state="disabled", text="Analizzo…")

        def lavora():
            try:
                d = windows_diag.diagnostica(self.app.stato)
                self.dati = d
                self.after(0, lambda: self._mostra(d))
            except Exception as exc:
                logging.exception("diagnostica pc")
                self.app.stato(f"Diagnostica non riuscita: {exc}")
            finally:
                self.after(0, lambda: self.b_diag.configure(state="normal", text="🩺  Diagnostica il PC"))
        threading.Thread(target=lavora, daemon=True).start()

    def _mostra(self, d):
        svuota(self.area)
        voto, controlli = windows_diag.valuta(d)
        vc = ACC if voto >= 75 else WARN if voto >= 50 else BAD
        sist = d.get("os", {})
        testa = card(self.area, corner_radius=16)
        testa.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        Anello(testa, voto).pack(side="left", padx=18, pady=16)
        info = ctk.CTkFrame(testa, fg_color="transparent")
        info.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(info, text=sist.get("pc") or "Questo PC", font=font(22, True), text_color=TXT).pack(anchor="w")
        ctk.CTkLabel(info, text=f"{sist.get('nome', 'Windows')} {sist.get('versione') or ''} · build {sist.get('build', '?')}",
                     font=font(13), text_color=DIM).pack(anchor="w")
        giudizio = "Ottimo stato" if voto >= 85 else "Buono, con qualche attenzione" if voto >= 65 else "Da sistemare"
        ctk.CTkLabel(info, text=giudizio, font=font(14, True), text_color=vc).pack(anchor="w", pady=(6, 0))

        # componenti
        cpu, sch = d.get("cpu", {}), d.get("scheda", {})
        gpu = next((g for g in d.get("gpu", []) if "Microsoft" not in (g.get("nome") or "")), {})
        nv = d.get("nvidia") or {}
        comp = ctk.CTkFrame(self.area, fg_color="transparent")
        comp.grid(row=1, column=0, sticky="ew", pady=4)
        valori = [("CPU", cpu.get("nome", "–"), f"{cpu.get('core', '?')} core / {cpu.get('thread', '?')} thread"
                   + (f" · carico {cpu['carico']}%" if cpu.get("carico") is not None else "")),
                  ("Scheda video", gpu.get("nome", "–"), f"driver {nv.get('driver') or gpu.get('driver', '?')}"
                   + (f" · {nv['temp']} °C" if nv.get("temp") is not None else "")),
                  ("RAM", diagnosi.gb(sist.get("ram_tot")), f"libera {diagnosi.gb(sist.get('ram_lib'))}"),
                  ("Scheda madre", f"{sch.get('produttore', '')} {sch.get('modello', '')}".strip() or "–",
                   f"BIOS {sch.get('bios', '?')}" + (f" del {sch['bios_data']}" if sch.get("bios_data") else ""))]
        for i, (t, v, sotto) in enumerate(valori):
            comp.grid_columnconfigure(i % 2, weight=1)
            f = card(comp, corner_radius=14)
            f.grid(row=i // 2, column=i % 2, sticky="ew", padx=(0 if i % 2 == 0 else 6, 0), pady=3)
            ctk.CTkLabel(f, text=t, font=font(11), text_color=DIM).pack(anchor="w", padx=14, pady=(10, 0))
            ctk.CTkLabel(f, text=v, font=font(15, True), text_color=TXT, wraplength=360, justify="left").pack(anchor="w", padx=14)
            ctk.CTkLabel(f, text=sotto, font=font(11), text_color=DIM).pack(anchor="w", padx=14, pady=(0, 10))

        # dischi: barre dello spazio
        vol = [v for v in d.get("volumi", []) if v.get("tot")]
        if vol:
            ctk.CTkLabel(self.area, text="SPAZIO SUI DISCHI", font=font(11, True), text_color=DIM).grid(row=2, column=0, sticky="w", pady=(10, 4))
            f = card(self.area, corner_radius=14)
            f.grid(row=3, column=0, sticky="ew")
            for v in sorted(vol, key=lambda x: x["lettera"]):
                r = ctk.CTkFrame(f, fg_color="transparent")
                r.pack(fill="x", padx=14, pady=6)
                usato = 1 - v["libero"] / v["tot"]
                ctk.CTkLabel(r, text=f"{v['lettera']}:  {v.get('etichetta') or ''}", font=font(12, True), text_color=TXT,
                             width=140, anchor="w").pack(side="left")
                b = ctk.CTkProgressBar(r, height=10, fg_color=CARD2,
                                       progress_color=BAD if usato > .9 else WARN if usato > .8 else ACC)
                b.pack(side="left", fill="x", expand=True, padx=10)
                b.set(usato)
                ctk.CTkLabel(r, text=f"{diagnosi.gb(v['libero'])} liberi su {diagnosi.gb(v['tot'])}", font=font(12),
                             text_color=DIM, width=190, anchor="e").pack(side="right")

        ctk.CTkLabel(self.area, text="CONTROLLI", font=font(11, True), text_color=DIM).grid(row=4, column=0, sticky="w", pady=(12, 4))
        for i, (titolo, valore, esito, cons) in enumerate(sorted(controlli, key=lambda x: {PROBLEMA: 0, ATTENZIONE: 1}.get(x[2], 2))):
            f = card(self.area, corner_radius=12)
            f.grid(row=5 + i, column=0, sticky="ew", pady=3)
            ctk.CTkLabel(f, text="●", text_color=COL_ESITO[esito], font=font(18)).pack(side="left", padx=(14, 8))
            t = ctk.CTkFrame(f, fg_color="transparent")
            t.pack(side="left", fill="x", expand=True, pady=10)
            ctk.CTkLabel(t, text=f"{titolo}:  {valore}", font=font(13, True), text_color=TXT, anchor="w").pack(anchor="w")
            ctk.CTkLabel(t, text=cons, font=font(12), text_color=DIM, anchor="w", wraplength=800, justify="left").pack(anchor="w")

        avvio = d.get("avvio", [])
        if avvio:
            base = 6 + len(controlli)
            ctk.CTkLabel(self.area, text=f"PROGRAMMI ALL'AVVIO ({len(avvio)})", font=font(11, True), text_color=DIM
                         ).grid(row=base, column=0, sticky="w", pady=(12, 4))
            f = card(self.area, corner_radius=12)
            f.grid(row=base + 1, column=0, sticky="ew")
            for a in avvio[:20]:
                ctk.CTkLabel(f, text=f"•  {a.get('nome', '?')}", font=font(12), text_color=TXT, anchor="w").pack(anchor="w", padx=14, pady=1)
        self.app.stato("Diagnostica del PC completata.")

    def pulisci(self):
        def conta():
            tot = windows_diag.dimensione_temporanei()
            self.after(0, lambda: chiedi(tot))

        def chiedi(tot):
            if not messagebox.askyesno(APP, f"I file temporanei occupano {diagnosi.gb(tot)}.\n"
                                            "Elimino quelli più vecchi di un giorno? (I file in uso vengono saltati.)"):
                return
            threading.Thread(target=lambda: windows_diag.pulisci_temporanei(1, self.app.stato), daemon=True).start()
        self.app.stato("Calcolo lo spazio dei file temporanei…")
        threading.Thread(target=conta, daemon=True).start()


# =========================================================================== pagina gaming
class PaginaGaming(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)
        intestazione(self, "Gaming", "Solo impostazioni ufficiali di Windows. Prima di cambiarle salvo i valori "
                     "originali: «Ripristina» rimette tutto com'era.", "🎮").grid(row=0, column=0, rowspan=2, sticky="ew",
                                                                                  pady=(0, 14))
        az = ctk.CTkFrame(self, fg_color="transparent")
        az.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        bottone(az, "⚡  Applica le consigliate", self.applica_consigliate, width=210).pack(side="left")
        bottone(az, "⟳  Aggiorna", self.carica, primario=False, width=110).pack(side="left", padx=8)
        bottone(az, "↶  Ripristina originali", self.ripristina_tutto, primario=False, width=180).pack(side="right")
        self.area = ctk.CTkScrollableFrame(self, fg_color="transparent", scrollbar_button_color=LINE2)
        self.area.grid(row=3, column=0, sticky="nsew")
        self.area.grid_columnconfigure(0, weight=1)
        self.after(500, self.carica)

    def carica(self):
        def lavora():
            try:
                voci = gaming.elenco()
                hw = gaming.controlli_hardware()
                self.after(0, lambda: self._mostra(voci, hw))
            except Exception as exc:
                logging.exception("gaming")
                self.app.stato(f"Errore: {exc}")
        threading.Thread(target=lavora, daemon=True).start()

    def _mostra(self, voci, hw):
        svuota(self.area)
        r = 0
        if not gaming.amministratore():
            ctk.CTkLabel(self.area, text="ℹ  Alcune voci richiedono di avviare DeviceDesk come amministratore "
                                         "(tasto destro › Esegui come amministratore).",
                         font=font(12), text_color=WARN).grid(row=r, column=0, sticky="w", pady=(0, 6))
            r += 1
        ctk.CTkLabel(self.area, text="IMPOSTAZIONI DI WINDOWS", font=font(11, True), text_color=DIM).grid(row=r, column=0, sticky="w", pady=(4, 4))
        r += 1
        for v in voci:
            f = card(self.area, corner_radius=12)
            f.grid(row=r, column=0, sticky="ew", pady=3)
            r += 1
            col = ACC if v["attiva"] else WARN if v["attiva"] is False else DIM
            ctk.CTkLabel(f, text="●", text_color=col, font=font(18)).pack(side="left", padx=(14, 8))
            t = ctk.CTkFrame(f, fg_color="transparent")
            t.pack(side="left", fill="x", expand=True, pady=10)
            ctk.CTkLabel(t, text=v["titolo"], font=font(13, True), text_color=TXT, anchor="w").pack(anchor="w")
            ctk.CTkLabel(t, text=v["descr"], font=font(12), text_color=DIM, anchor="w", wraplength=720,
                         justify="left").pack(anchor="w")
            if v["attiva"]:
                ctk.CTkLabel(f, text="✓ Ottimizzato", font=font(12, True), text_color=ACC).pack(side="right", padx=8)
                bottone(f, "Ripristina", lambda k=v["chiave"]: self._ripristina([k]), primario=False, width=100
                        ).pack(side="right", padx=4)
            elif v["bloccata"]:
                ctk.CTkLabel(f, text="Serve amministratore", font=font(12), text_color=DIM).pack(side="right", padx=14)
            else:
                bottone(f, "Applica", lambda k=v["chiave"]: self._applica([k]), width=100).pack(side="right", padx=14)

        if hw:
            ctk.CTkLabel(self.area, text="HARDWARE (da sistemare a mano)", font=font(11, True), text_color=DIM
                         ).grid(row=r, column=0, sticky="w", pady=(14, 4))
            r += 1
            for h in hw:
                f = card(self.area, corner_radius=12)
                f.grid(row=r, column=0, sticky="ew", pady=3)
                r += 1
                ctk.CTkLabel(f, text="●", text_color=ACC if h["ok"] else WARN, font=font(18)).pack(side="left", padx=(14, 8))
                t = ctk.CTkFrame(f, fg_color="transparent")
                t.pack(side="left", fill="x", expand=True, pady=10)
                ctk.CTkLabel(t, text=f"{h['titolo']}:  {h['valore']}", font=font(13, True), text_color=TXT, anchor="w").pack(anchor="w")
                ctk.CTkLabel(t, text=h["consiglio"], font=font(12), text_color=DIM, anchor="w", wraplength=720,
                             justify="left").pack(anchor="w")
                if not h["ok"] and h.get("azione"):
                    bottone(f, "Apri impostazioni", lambda a=h["azione"]: os.startfile(a), primario=False,
                            width=150).pack(side="right", padx=14)

        consigli = ("Altri consigli: driver video aggiornati (NVIDIA App), giochi installati sull'SSD, "
                    "pochi programmi all'avvio (vedi «Questo PC»), e nel pannello NVIDIA «Modalità bassa latenza» "
                    "su Attivo nei giochi competitivi.")
        ctk.CTkLabel(self.area, text=consigli, font=font(12), text_color=DIM, wraplength=860, justify="left"
                     ).grid(row=r, column=0, sticky="w", pady=(14, 4))
        self.app.stato("Stato delle ottimizzazioni aggiornato.")

    def _applica(self, chiavi):
        def lavora():
            for k in chiavi:
                try:
                    gaming.applica(k, self.app.stato)
                except Exception as exc:
                    logging.exception("applica")
                    self.app.stato(f"Errore su {k}: {exc}")
            self.after(0, self.carica)
        threading.Thread(target=lavora, daemon=True).start()

    def _ripristina(self, chiavi=None):
        def lavora():
            gaming.ripristina(chiavi, self.app.stato)
            self.after(0, self.carica)
        threading.Thread(target=lavora, daemon=True).start()

    def applica_consigliate(self):
        consigliate = ["modalita_gioco", "registrazione_sfondo", "hags", "finestra_ottimizzata", "mouse"]
        if messagebox.askyesno(APP, "Applico: Modalità gioco, niente registrazione in background, pianificazione GPU, "
                                    "ottimizzazione giochi in finestra e mouse senza accelerazione.\n\n"
                                    "Il piano energetico non lo cambio (scalda di più): se vuoi, applicalo a parte.\n"
                                    "Potrai ripristinare tutto. Procedo?"):
            self._applica(consigliate)

    def ripristina_tutto(self):
        if messagebox.askyesno(APP, "Rimettere tutte le impostazioni come erano prima di DeviceDesk?"):
            self._ripristina(None)


# =========================================================================== finestra
NAVIGAZIONE = [
    (None, [("riepilogo", "🏠", "Riepilogo")]),
    ("PC", [("pc", "🖥", "Questo PC"), ("gaming", "🎮", "Gaming")]),
    ("Telefoni", [("telefoni", "📱", "Telefoni"), ("ottimizza", "🧹", "Ottimizza Android")]),
    ("Foto", [("foto", "📷", "Riordina foto"), ("cerca", "🔎", "Cerca e persone"), ("converti", "🔁", "Converti")]),
    ("Riparazioni", [("riparazioni", "🛠", "Schede riparazione"), ("usato", "🔍", "Controllo usato")]),
]
# la seconda parte del programma: film e serie TV, separata dagli strumenti
NAVIGAZIONE_MEDIA = [
    (None, [("libreria", "📚", "Libreria"), ("uscite", "📅", "Uscite"), ("consigliati", "✨", "Consigliati"),
            ("da_recuperare", "📝", "Da recuperare"), ("raccolta", "📥", "Raccolta")]),
    ("Guarda", [("streaming", "📺", "TV e streaming"), ("sincronizza", "📲", "Al telefono")]),
]
MODI = {m: (PROGRAMMI[m]["etichetta"], PROGRAMMI[m]["icona"], nav)
        for m, nav in (("strumenti", NAVIGAZIONE), ("media", NAVIGAZIONE_MEDIA))}
# «DeviceDesk.exe --solo media» (o strumenti): mostra solo uno dei due programmi


def _solo():
    args = sys.argv[1:]
    for i, a in enumerate(args):
        if a.startswith("--solo"):
            return a.split("=", 1)[1] if "=" in a else (args[i + 1] if i + 1 < len(args) else "")
    return ""


SOLO = _solo() if _solo() in MODI else ""
PAGINE = {"riepilogo": PaginaRiepilogo, "pc": PaginaPC, "gaming": PaginaGaming, "telefoni": PaginaTelefoni,
          "ottimizza": PaginaOttimizza, "foto": PaginaFoto, "sincronizza": PaginaSincronizza, "cerca": PaginaCerca,
          "converti": PaginaConverti, "impostazioni": PaginaImpostazioni, "riparazioni": PaginaRiparazioni,
          "usato": PaginaUsato, "libreria": PaginaLibreria, "uscite": PaginaUscite, "consigliati": PaginaConsigliati,
          "streaming": PaginaStreaming, "raccolta": PaginaRaccolta,
          "da_recuperare": PaginaDaRecuperare}


class Pagine(dict):
    """Le pagine si creano solo la prima volta che servono: l'avvio è più veloce e consuma meno."""

    def __init__(self, app, contenitore):
        super().__init__()
        self.app, self.contenitore = app, contenitore

    def __missing__(self, chiave):
        pagina = PAGINE[chiave](self.contenitore, self.app)
        self[chiave] = pagina
        return pagina


class App(ctk.CTk):
    def __init__(self):
        self.imp = impostazioni.carica()
        tema.imposta_tema(self.imp.get("tema", "Scuro"))
        super().__init__(fg_color=BG)
        self.title(APP)
        self.geometry("1320x840")
        self.minsize(1100, 700)
        self.icona = None
        self._avvisati = set()
        icona = os.path.join(os.path.dirname(os.path.abspath(__file__)), "devicedesk.ico")
        self.percorso_icona = icona if os.path.exists(icona) else None
        if self.percorso_icona:
            try:
                self.iconbitmap(icona)
            except Exception:
                pass
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # ---- barra laterale
        self.sb = sb = ctk.CTkFrame(self, width=236, fg_color=SIDEBAR, corner_radius=0)
        sb.grid(row=0, column=0, rowspan=3, sticky="nsw")
        sb.grid_propagate(False)
        ctk.CTkFrame(self, width=1, fg_color=LINE, corner_radius=0).grid(row=0, column=0, rowspan=3, sticky="nse")
        self.logo = logo = ctk.CTkFrame(sb, fg_color="transparent", height=70)
        logo.pack(fill="x", padx=18, pady=(18, 10))
        self.logo_quadrato = ctk.CTkLabel(logo, text="D", width=36, height=36, corner_radius=10, fg_color=PRIM,
                                          text_color="#ffffff", font=font(18, True))
        self.logo_quadrato.pack(side="left")
        self.logo_testo = tt = ctk.CTkFrame(logo, fg_color="transparent")
        tt.pack(side="left", padx=10)
        self.logo_nome = ctk.CTkLabel(tt, text="DeviceDesk", font=tema.font_titolo(17), text_color=TXT, anchor="w")
        self.logo_nome.pack(anchor="w")
        self.logo_motto = ctk.CTkLabel(tt, text="PC e telefoni sotto controllo", font=font(11), text_color=DIM, anchor="w")
        self.logo_motto.pack(anchor="w")
        self.voci, self.voci_testo, self.sezioni = {}, {}, []
        # interruttore tra le due parti del programma
        self.modo_voci = {}
        self.sw_modo = ctk.CTkSegmentedButton(sb, values=[v[0] for v in MODI.values()], command=self._scegli_modo,
                                              height=32, font=font(12, True), corner_radius=9, border_width=3,
                                              fg_color=CARD2, unselected_color=CARD2, unselected_hover_color=LINE,
                                              selected_color=PRIM, selected_hover_color=PRIM_H, text_color=TXT)
        if not SOLO:
            self.sw_modo.pack(fill="x", padx=12, pady=(0, 6))
        self.nav = {}
        for modo, (_, _, navigazione) in MODI.items():
            if SOLO and modo != SOLO:
                continue
            f = ctk.CTkFrame(sb, fg_color="transparent")
            self.nav[modo] = f
            for sez, voci in navigazione:
                if sez:
                    l_sez = ctk.CTkLabel(f, text=sez.upper(), font=font(10, True), text_color=DIM, anchor="w")
                    l_sez.pack(fill="x", padx=24, pady=(12, 2))
                    self.sezioni.append((l_sez, sez.upper()))
                for chiave, icona_voce, testo in voci:
                    self._voce(f, chiave, icona_voce, testo)
                    self.modo_voci[chiave] = modo
        self.modo = None
        self.ultima = {"strumenti": "riepilogo", "media": "libreria"}
        self._mostra_modo(SOLO or (self.imp.get("modo") if self.imp.get("modo") in MODI else "strumenti"))
        basso = ctk.CTkFrame(sb, fg_color="transparent")
        basso.pack(side="bottom", fill="x", padx=12, pady=12)
        self.b_agg = ctk.CTkButton(basso, text=f"Versione {VERSIONE}  ·  ⟳ Aggiornamenti", height=28, corner_radius=8,
                                   fg_color="transparent", hover_color=CARD2, text_color=DIM, font=font(11),
                                   command=lambda: self.controlla_aggiornamenti(manuale=True))
        self.b_agg.pack(side="bottom", fill="x")
        riga = ctk.CTkFrame(basso, fg_color="transparent")
        riga.pack(side="bottom", fill="x", pady=(0, 4))
        self._voce(riga, "impostazioni", "⚙", "Impostazioni", side="left")
        # riduce la barra alle sole icone per lasciare più spazio alle pagine
        self.b_barra = ctk.CTkButton(basso, text="", height=30, corner_radius=8, fg_color="transparent",
                                     hover_color=CARD2, text_color=DIM, font=font(12), anchor="w",
                                     command=lambda: self.imposta_barra(not self.barra_compatta))
        self.b_barra.pack(side="bottom", fill="x", pady=(0, 2))
        from ui.finestra import _font_icone
        fi = _font_icone()
        # icone di Windows: E706 = sole, E708 = luna (se il carattere manca uso del testo)
        self._icone_tema = ("\uE706", "\uE708") if fi else ("Chiaro", "Scuro")
        self.b_tema = ctk.CTkButton(riga, text=self._icone_tema[0 if tema.scuro() else 1], width=40, height=38,
                                    corner_radius=9, fg_color="transparent", hover_color=CARD2, text_color=TXT,
                                    font=ctk.CTkFont(family=fi, size=15) if fi else font(11),
                                    command=self.cambia_tema)
        self.b_tema.pack(side="right")
        self.barra_compatta = False
        if self.imp.get("barra_compatta"):
            self.imposta_barra(True, salva=False)
        else:
            self.b_barra.configure(text="«   Riduci la barra")

        # ---- barra del titolo, contenuto, barra di stato
        self.barra_titolo = None
        self.cornice = integra(self, self.chiudi_finestra, classica=self.imp.get("barra_classica"))
        if self.cornice:
            self.barra_titolo = BarraTitolo(self, self, self.cornice, self.chiudi_finestra)
            self.barra_titolo.grid(row=0, column=1, sticky="ew")
            for w in (logo, self.logo_nome, self.logo_motto, tt):
                self.barra_titolo.zona_trascinamento(w)
        else:
            ctk.CTkFrame(self, height=8, fg_color="transparent").grid(row=0, column=1)
        stato = ctk.CTkFrame(self, fg_color="transparent", height=30)
        stato.grid(row=2, column=1, sticky="ew", padx=20, pady=(0, 6))
        ctk.CTkFrame(stato, width=7, height=7, corner_radius=4, fg_color=ACC).pack(side="left", padx=(0, 8))
        self.barra = ctk.CTkLabel(stato, text="Pronto.", anchor="w", font=font(12), text_color=DIM)
        self.barra.pack(side="left", fill="x", expand=True)
        corpo = ctk.CTkFrame(self, fg_color="transparent")
        corpo.grid(row=1, column=1, sticky="nsew", padx=20, pady=(4 if self.cornice else 14, 4))
        corpo.grid_columnconfigure(0, weight=1)
        corpo.grid_rowconfigure(0, weight=1)
        self.pagine = Pagine(self, corpo)
        self.attuale = None
        self.vai(self.ultima[self.modo])

        # ---- sottofondo
        self.protocol("WM_DELETE_WINDOW", self.chiudi_finestra)
        self.icona = sfondo.Icona(self.percorso_icona, lambda fn: self.after(0, fn), self.mostra,
                                  self._sincronizza_ora, self.esci)
        sfondo.istanza_unica(lambda: self.after(0, self.mostra))
        if sincronizza.carica_impostazioni().get("auto"):
            self.after(1500, lambda: self.pagine["sincronizza"])  # la sincronizzazione automatica parte da lì
        if sfondo.avviato_in_sfondo() and self.icona.attiva:
            self.withdraw()
        self.after(5000, self.controlla_aggiornamenti)
        self.after(60_000, self._controlli_periodici)
        avvia_controllo_uscite(self)
        avvia_guardiano_streaming(self)
        avvia_raccolta_automatica(self)

    # ---------------------------------------------------------------- barra laterale
    def _voce(self, master, chiave, icona, testo, side=None):
        b = ctk.CTkButton(master, text=f"{icona}   {testo}", anchor="w", height=38, corner_radius=9,
                          fg_color="transparent", hover_color=CARD2, text_color=TXT, font=font(13),
                          command=lambda: self.vai(chiave))
        if side:
            b.pack(side=side, fill="x", expand=True)
        else:
            b.pack(fill="x", padx=12, pady=1)
        self.voci[chiave] = b
        self.voci_testo[chiave] = (icona, testo)
        tema.suggerimento(b, lambda: testo if self.barra_compatta else None)

    def imposta_barra(self, compatta, salva=True):
        """Barra laterale completa (icona + nome) o ridotta alle sole icone."""
        self.barra_compatta = compatta
        self.sb.configure(width=68 if compatta else 236)
        for k, b in self.voci.items():
            icona, testo = self.voci_testo[k]
            b.configure(text=icona if compatta else f"{icona}   {testo}", anchor="center" if compatta else "w")
        attuale = self.sw_modo.get()
        self.sw_modo.configure(values=[v[1] if compatta else v[0] for v in MODI.values()])
        modo = next((m for m, v in MODI.items() if attuale in (v[0], v[1])), self.modo)
        self.sw_modo.set(MODI[modo][1] if compatta else MODI[modo][0])
        for l_sez, testo in self.sezioni:
            l_sez.configure(text="" if compatta else testo, height=6 if compatta else 28)
            l_sez.pack_configure(pady=(6, 2) if compatta else (12, 2))
        if compatta:
            self.logo_testo.pack_forget()
            self.logo.pack_configure(padx=16)
            self.voci["impostazioni"].pack_configure(side="top")
            self.b_tema.pack_configure(side="top", pady=(2, 0))
            self.b_agg.configure(text="⟳")
            self.b_barra.configure(text="»", anchor="center")
        else:
            self.logo.pack_configure(padx=18)
            self.logo_testo.pack(side="left", padx=10)
            self.voci["impostazioni"].pack_configure(side="left")
            self.b_tema.pack_configure(side="right", pady=0)
            self.b_agg.configure(text=f"Versione {VERSIONE}  ·  ⟳ Aggiornamenti")
            self.b_barra.configure(text="«   Riduci la barra", anchor="w")
        if salva:
            impostazioni.imposta("barra_compatta", compatta)

    def _mostra_modo(self, modo):
        if modo == self.modo:
            return
        if modo not in self.nav:
            return
        for m, f in self.nav.items():
            f.pack_forget()
        if SOLO:
            self.nav[modo].pack(fill="x", after=self.logo)
        else:
            self.nav[modo].pack(fill="x", after=self.sw_modo)
        self.modo = modo
        self.sw_modo.set(MODI[modo][1] if self.barra_compatta_attiva() else MODI[modo][0])
        # ogni programma ha nome, logo e colore suoi
        p = PROGRAMMI[modo]
        self.accento = p["colore"]
        self.logo_quadrato.configure(text=p["lettera"], fg_color=p["colore"])
        self.logo_nome.configure(text=p["nome"])
        self.logo_motto.configure(text=p["motto"])
        self.sw_modo.configure(selected_color=p["colore"], selected_hover_color=p["colore_h"])
        self.title(p["nome"])

    def barra_compatta_attiva(self):
        return getattr(self, "barra_compatta", False)

    def _scegli_modo(self, valore):
        modo = next(m for m, v in MODI.items() if valore in (v[0], v[1]))
        self._mostra_modo(modo)
        impostazioni.imposta("modo", modo)
        self.vai(self.ultima.get(modo) or ("riepilogo" if modo == "strumenti" else "libreria"))

    def vai(self, chiave, scheda=None):
        modo = self.modo_voci.get(chiave)
        if modo and hasattr(self, "nav"):
            self._mostra_modo(modo)
            self.ultima[modo] = chiave
        pagina = self.pagine[chiave]
        if self.attuale is not pagina:
            for p in self.pagine.values():
                if p is not pagina:
                    p.grid_forget()
            pagina.grid(row=0, column=0, sticky="nsew")
            self.attuale = pagina
        acc = getattr(self, "accento", PRIM)
        for k, b in self.voci.items():
            attiva = k == chiave
            b.configure(fg_color=tema.tinta(acc, .14, SIDEBAR) if attiva else "transparent",
                        text_color=acc if attiva else TXT, font=font(13, attiva))
        if scheda and hasattr(pagina, "mostra_scheda"):
            pagina.mostra_scheda(scheda)

    def stato(self, testo):
        self.after(0, lambda: self.barra.configure(text=testo))

    # ---------------------------------------------------------------- tema
    def cambia_tema(self):
        nuovo = "Chiaro" if tema.scuro() else "Scuro"
        impostazioni.imposta("tema", nuovo)
        self.applica_tema(nuovo)

    def applica_tema(self, modo):
        tema.imposta_tema(modo)
        self.b_tema.configure(text=self._icone_tema[0 if tema.scuro() else 1])
        if "impostazioni" in self.pagine:
            self.pagine["impostazioni"].tema.set(modo)
        colora_cornice(self, barra_classica=self.cornice is None)
        attuale = next((k for k, p in self.pagine.items() if p is self.attuale), "riepilogo")
        self.vai(attuale)

    # ---------------------------------------------------------------- sottofondo e notifiche
    def notifica(self, titolo, testo):
        self.stato(f"{titolo}: {testo}")
        if impostazioni.carica().get("notifiche", True) and self.icona and self.icona.attiva:
            self.icona.notifica(titolo, testo)

    def mostra(self):
        self.deiconify()
        self.lift()
        self.focus_force()
        if self.cornice:
            self.cornice.aggiorna()

    def chiudi_finestra(self):
        if impostazioni.carica().get("sfondo", True) and self.icona and self.icona.attiva:
            self.withdraw()
            if not getattr(self, "_detto_sfondo", False):
                self._detto_sfondo = True
                self.icona.notifica("DeviceDesk è ancora attivo", "Lo trovi vicino all'orologio. "
                                    "Per chiuderlo: tasto destro sull'icona › Esci.")
        else:
            self.esci()

    def esci(self):
        if self.icona:
            self.icona.chiudi()
        sfondo.chiudi_istanza()
        self.destroy()

    def _sincronizza_ora(self):
        self.mostra()
        self.vai("sincronizza")
        self.pagine["sincronizza"].avvia()

    def _controlli_periodici(self):
        """Ogni 30 minuti: avvisa se un disco è quasi pieno (una volta al giorno per disco)."""
        def lavora():
            try:
                import psutil
                soglia = impostazioni.carica().get("avvisa_disco_pct", 10) / 100
                oggi = datetime.date.today().isoformat()
                for p in psutil.disk_partitions(all=False):
                    try:
                        u = psutil.disk_usage(p.mountpoint)
                    except Exception:
                        continue
                    chiave = (p.mountpoint, oggi)
                    if u.total and u.free / u.total < soglia and chiave not in self._avvisati:
                        self._avvisati.add(chiave)
                        self.notifica("Disco quasi pieno", f"Su {p.mountpoint[:2]} restano {diagnosi.gb(u.free)}. "
                                                           "Apri DeviceDesk › Questo PC › Spazio.")
            except Exception:
                logging.debug("controlli periodici", exc_info=True)
        threading.Thread(target=lavora, daemon=True).start()
        self.after(30 * 60_000, self._controlli_periodici)

    # ---------------------------------------------------------------- cartelle ricordate
    def ultima_cartella_foto(self):
        if "foto" in self.pagine and self.pagine["foto"].sorg.get():
            return self.pagine["foto"].sorg.get()
        return impostazioni.carica().get("cartella_foto", "")

    def ricorda_cartella_foto(self, c):
        impostazioni.imposta("cartella_foto", c)

    # ---------------------------------------------------------------- aggiornamenti
    def controlla_aggiornamenti(self, manuale=False):
        if not aggiornamenti.repo():
            if manuale:
                self._imposta_repo()
            return

        def lavora():
            try:
                info = aggiornamenti.controlla()
            except Exception as exc:
                logging.warning("aggiornamenti: %s", exc)
                if manuale:
                    self.after(0, lambda: messagebox.showwarning(APP, f"Non riesco a controllare gli aggiornamenti:\n{exc}"))
                return
            if info:
                self.after(0, lambda: (self.b_agg.configure(text=f"⬆ Aggiorna alla {info['versione']}", text_color=PRIM),
                                       self._finestra_aggiornamento(info)))
                self.notifica("Aggiornamento disponibile", f"DeviceDesk {info['versione']} è pronto da installare.")
            elif manuale:
                self.after(0, lambda: messagebox.showinfo(APP, f"Hai già l'ultima versione ({VERSIONE}) 👍"))
        threading.Thread(target=lavora, daemon=True).start()

    def _imposta_repo(self):
        d = ctk.CTkInputDialog(title="Aggiornamenti", text="Scrivi il repository GitHub da cui scaricare gli aggiornamenti\n"
                                                           "(es. tuonome/DeviceDesk):")
        nome = (d.get_input() or "").strip().strip("/")
        if "/" in nome:
            aggiornamenti.imposta_repo(nome.replace("https://github.com/", ""))
            self.controlla_aggiornamenti(manuale=True)

    def _finestra_aggiornamento(self, info):
        self.mostra()
        w = ctk.CTkToplevel(self, fg_color=BG)
        w.title("Aggiornamento disponibile")
        w.geometry("540x460")
        w.transient(self)
        w.after(100, w.grab_set)
        w.after(150, lambda: colora_cornice(w, barra_classica=True))
        ctk.CTkLabel(w, text=f"DeviceDesk {info['versione']} è disponibile", font=font(18, True), text_color=TXT
                     ).pack(anchor="w", padx=22, pady=(22, 2))
        ctk.CTkLabel(w, text=f"Tu hai la {VERSIONE}" + (f" · download {diagnosi.gb(info['dimensione'])}"
                                                       if info.get("dimensione") else ""),
                     font=font(12), text_color=DIM).pack(anchor="w", padx=22)
        sezione(w, "Novità").pack(anchor="w", padx=22, pady=(14, 4))
        nov = ctk.CTkTextbox(w, height=200, fg_color=CARD, corner_radius=10, wrap="word", font=font(12), text_color=TXT,
                             border_width=1, border_color=LINE)
        nov.pack(fill="both", expand=True, padx=22)
        nov.insert("1.0", info["novita"] or "Miglioramenti e correzioni.")
        nov.configure(state="disabled")
        barra_p = tema.barra(w, 0)
        stato = ctk.CTkLabel(w, text="", font=font(12), text_color=DIM)
        bot = ctk.CTkFrame(w, fg_color="transparent")
        bot.pack(fill="x", padx=22, pady=16)

        def aggiorna():
            b_si.configure(state="disabled", text="Scarico…")
            barra_p.pack(fill="x", padx=22, before=bot)
            stato.pack(before=bot)

            def lavora():
                try:
                    cmd = aggiornamenti.installa(info, lambda f: self.after(0, lambda: barra_p.set(f)),
                                                 log=lambda m: self.after(0, lambda: stato.configure(text=m)))
                    self.after(0, lambda: stato.configure(text="Installo e riavvio DeviceDesk…"))
                    if self.icona:
                        self.icona.chiudi()
                    sfondo.chiudi_istanza()
                    self.after(800, lambda: aggiornamenti.avvia_e_chiudi(cmd))
                except Exception as exc:
                    logging.exception("aggiornamento")
                    self.after(0, lambda: (stato.configure(text=f"Errore: {exc}", text_color=BAD),
                                           b_si.configure(state="normal", text="Riprova")))
            threading.Thread(target=lavora, daemon=True).start()

        b_si = bottone(bot, "⬆  Aggiorna ora", aggiorna, width=170)
        b_si.pack(side="right")
        bottone(bot, "Più tardi", w.destroy, primario=False, width=110).pack(side="right", padx=8)


# =========================================================================== prova automatica (solo per lo sviluppo)
def giro_di_prova(app, cartella):
    """DEVICEDESK_FOTO=cartella: apre ogni pagina e scheda, salva uno screenshot della finestra ed esce.

    Serve al controllo automatico su GitHub per vedere l'app vera su Windows senza toccare niente.
    """
    import traceback
    os.makedirs(cartella, exist_ok=True)
    errori = open(os.path.join(cartella, "errori.txt"), "w", encoding="utf-8")

    def segnala(exc, val, tb):
        if not errori.closed:
            errori.write("".join(traceback.format_exception(exc, val, tb)) + "\n")
            errori.flush()
    app.report_callback_exception = segnala
    passi = []
    if os.environ.get("DEVICEDESK_FOTO_RAPIDO"):   # controllo veloce dell'installer: apre qualche pagina ed esce
        passi = [("pagina", k) for k in ("riepilogo", "pc", "telefoni", "foto", "cerca", "converti", "impostazioni")]
    for tema_nome in () if passi else ("Scuro", "Chiaro"):
        passi.append(("tema", tema_nome))
        for chiave in ["riepilogo", "pc", "gaming", "telefoni", "ottimizza", "sincronizza", "foto", "cerca",
                       "converti", "riparazioni", "usato", "libreria", "uscite", "consigliati", "streaming", "da_recuperare",
                       "raccolta",
                       "impostazioni"]:
            passi.append(("pagina", chiave))
            if chiave == "pc" and tema_nome == "Scuro":
                for s in ("Temperature", "Dischi", "Avvio", "Driver", "Spazio", "Stress test", "Diagnosi"):
                    passi.append(("scheda", s))
            if chiave == "telefoni" and tema_nome == "Scuro":
                passi += [("vista", "backup"), ("vista", "pulizia"), ("vista", "avanzata"), ("vista", "diagnosi")]
    passi += [] if os.environ.get("DEVICEDESK_FOTO_RAPIDO") else [("tema", "Scuro"), ("analisi_foto", None), ("scheda_foto", "Video_brevi"),
              ("scheda_foto", "Scure_o_vuote"), ("scheda_foto", "Foto_simili"), ("massimizza", None),
              ("scheda_foto", "Foto_simili"), ("barra", None), ("scheda_foto", "Video_brevi"), ("barra", None),
              ("impostazioni_foto", None), ("demo_riparazione", None), ("tab_rip", "Test all'arrivo"),
              ("tab_rip", "Riparazione"), ("tab_rip", "Accettazione"), ("report_rip", None), ("anteprima_sync", None),
              ("chiudi_finestre", None), ("libreria_demo", None), ("pagina", "uscite"), ("pagina", "consigliati"), ("pagina", "da_recuperare"), ("pagina", "raccolta"),
              ("barra", None), ("pagina", "libreria"), ("barra", None), ("stress", None),
              ("massimizza", None), ("pagina", "riepilogo"),
              ("massimizza", None), ("massimizza", None), ("diagnosi", None)]
    stato = {"i": 0, "n": 0, "tema": "Scuro"}

    def foto(nome):
        try:
            from PIL import ImageGrab
            app.update()
            if app.cornice:
                import ctypes
                from ctypes import wintypes
                r = wintypes.RECT()
                ctypes.windll.user32.GetWindowRect(app.cornice.hwnd, ctypes.byref(r))
                box = (r.left, r.top, r.right, r.bottom)
            else:
                x, y = app.winfo_rootx(), app.winfo_rooty()
                box = (x, max(0, y - 32), x + app.winfo_width(), y + app.winfo_height())
            ImageGrab.grab(box, all_screens=True).save(os.path.join(cartella, f"{stato['n']:02d}_{nome}.png"))
            stato["n"] += 1
        except Exception:
            segnala(*sys.exc_info())

    def passo():
        if stato["i"] >= len(passi):
            errori.close()
            app.esci()
            return
        tipo, val = passi[stato["i"]]
        stato["i"] += 1
        attesa = 1800
        try:
            if tipo == "tema":
                app.applica_tema(val)
                stato["tema"] = val
            elif tipo == "pagina":
                app.vai(val)
            elif tipo == "scheda":
                app.pagine["pc"].mostra_scheda(val)
                attesa = 9000 if val in ("Dischi", "Driver", "Temperature") else 2500
            elif tipo == "vista":
                app.pagine["telefoni"].vista(val)
            elif tipo == "massimizza":
                app.barra_titolo.massimizza() if app.barra_titolo else app.state("zoomed")
            elif tipo == "analisi_foto":
                cartella_foto = _foto_di_prova()
                app.vai("foto")
                f = app.pagine["foto"]
                f.sorg.set(cartella_foto)
                f.dest.set(cartella_foto)
                f.modo.set("Lascia dove sono")
                f.analizza()
                attesa = 12000
            elif tipo == "anteprima_sync":
                import tempfile
                d = tempfile.mkdtemp(prefix="serie_prova_")
                for rel in ("Breaking.Bad.S01E01.720p.HDTV.x264.mkv", "Breaking.Bad.S01E02.720p.HDTV.x264.mkv",
                            "Serie/The Last of Us/S01/Abbandonata S01E07 [720p].mkv", "Strana Serie S01E01.mkv",
                            "Breaking.Bad.S01E99.mkv",
                            "breaking bad 2x01.mkv", "Dark/Stagione 1/01 - Segreti.mp4", "Dark/Stagione 1/02 - Bugie.mp4",
                            "Mare.Fuori.S03E01.ITA.1080p.mkv", "Inception.2010.1080p.BluRay.mkv", "Video vacanza.mp4"):
                    p = os.path.join(d, *rel.split("/"))
                    os.makedirs(os.path.dirname(p), exist_ok=True)
                    open(p, "wb").close()
                app.vai("sincronizza")
                pg = app.pagine["sincronizza"]
                pg.pc.set(d)
                pg.ordina.set(True)
                fin = FinestraAnteprima(pg, d, True, lambda *_: None)
                app._finestra_prova = fin
                fin.geometry(f"1000x680+{app.winfo_rootx() + 240}+{app.winfo_rooty() + 100}")
                attesa = 12000
            elif tipo == "libreria_demo":
                pg = app.pagine["sincronizza"]
                impostazioni.imposta("cartella_media", pg.pc.get())
                from core import visti
                for st, ep in ((1, 1), (1, 3), (1, 4)):   # visti (il 3 e il 4 senza file: non devono risultare mancanti)
                    visti.segna("Breaking Bad", st, ep, True)
                app.vai("libreria")
                from ui.pagine_media import archivio
                arc = archivio(app)
                arc._leggi_jellyfin = lambda: 0
                arc.attivita = {"visti": [], "prossimi": [], "continua": [
                    {"tipo": "episodio", "serie": "Breaking Bad", "stagione": 1, "episodio": 2, "titolo": "Il gatto è nel sacco",
                     "percorso": "", "percentuale": 40, "minuti_restanti": 28}]}
                arc.carica()
                attesa = 25000
            elif tipo == "chiudi_finestre":
                fin = getattr(app, "_finestra_prova", None)
                if fin is not None and fin.winfo_exists():
                    fin.destroy()
                attesa = 500
            elif tipo == "demo_riparazione":
                _scheda_di_prova(app)
            elif tipo == "tab_rip":
                app.pagine["riparazioni"].mostra_scheda(val)
            elif tipo == "report_rip":
                from core import report_rip, riparazioni
                s = app.pagine["riparazioni"].scheda
                p = report_rip.salva(report_rip.scheda_html(s, riparazioni.cartella(s["numero"])), cartella,
                                     "report_scheda_di_prova")
                if not p.endswith(".pdf"):
                    errori.write(f"Report PDF non creato (resta {p})\n")
                attesa = 500
            elif tipo == "stress":
                app.vai("pc", "Stress test")
                app.pagine["pc"].viste["Stress test"].avvia(secondi=25)
                attesa = 70000
            elif tipo == "barra":
                app.imposta_barra(not app.barra_compatta, salva=False)
            elif tipo == "impostazioni_foto":
                app.pagine["foto"]._mostra_impostazioni(True)
            elif tipo == "scheda_foto":
                f = app.pagine["foto"]
                f.scheda, f.pagina = val, 0
                f.disegna()
                attesa = 4000
            elif tipo == "diagnosi":
                app.vai("pc", "Diagnosi")
                app.pagine["pc"].diagnostica()
                attesa = 45000
        except Exception:
            segnala(*sys.exc_info())
        if val == "riepilogo":
            attesa = 5000
        app.after(attesa, lambda: (foto(f"{stato['tema']}_{tipo}_{val}"), app.after(200, passo)))
    app.after(3000, passo)


def _scheda_di_prova(app):
    """Scheda di riparazione con dati finti, per le schermate del giro di prova."""
    from core import riparazioni, test_tel
    s = riparazioni.nuova()
    s["cliente"].update({"nome": "Mario Rossi", "telefono": "333 1234567"})
    s["dispositivo"].update({"tipo": "Android", "marca": "Samsung", "modello": "Galaxy S24 Ultra",
                             "imei": "356509055498386", "seriale": "R5CX12345AB", "sistema": "Android 14",
                             "batteria_pct": 91, "cicli": 212})
    s["difetto"] = "Il telefono non si ricarica, a volte si spegne."
    s["estetica"] = "Graffio sul vetro posteriore, angolo in basso a destra ammaccato."
    s["preventivo"], s["sblocco"] = "79", "1234"
    s["test_prima"] = test_tel.risultati_vuoti()
    for k in ("touch", "schermo", "altoparlante", "vibrazione", "tasti"):
        s["test_prima"][k]["esito"] = test_tel.OK
    s["test_prima"]["ricarica"] = {"esito": test_tel.KO, "nota": "nessun caricatore rilevato"}
    try:
        im = _foto_di_prova_singola()
        riparazioni.salva_foto_pil(s, im)
    except Exception:
        pass
    riparazioni.salva(s)
    app.vai("riparazioni")
    pag = app.pagine["riparazioni"]
    pag.aggiorna_elenco()
    pag.apri(s["numero"])


def _foto_di_prova_singola():
    from PIL import ImageDraw
    im = Image.new("RGB", (800, 600), (40, 44, 52))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([250, 60, 550, 540], 40, fill=(20, 20, 24), outline=(160, 160, 170), width=6)
    d.line([300, 120, 470, 330], fill=(230, 230, 230), width=3)
    return im


def _foto_di_prova():
    """Cartella di foto e video finti per il giro di prova: simili, scure, piccole, un video breve."""
    import random
    import tempfile
    from PIL import ImageDraw
    d = tempfile.mkdtemp(prefix="foto_prova_")
    random.seed(1)

    def foto(nome, colore, lato=(1600, 1200), seme=1, spost=0, exif=True):
        im = Image.new("RGB", lato, colore)
        dr = ImageDraw.Draw(im)
        r = random.Random(seme)
        for _ in range(60):
            x, y = r.randint(0, lato[0]), r.randint(0, lato[1])
            dr.ellipse([x + spost, y, x + spost + 120, y + 90], fill=(r.randint(0, 255), r.randint(0, 255), r.randint(0, 255)))
        e = Image.Exif()
        if exif:
            e[271], e[306] = "samsung", "2025:04:20 21:31:22"
        im.save(os.path.join(d, nome), exif=e)
    foto("IMG_20250420_213122.jpg", (40, 90, 160))
    foto("IMG_20250420_213124.jpg", (40, 90, 160), spost=4)
    foto("IMG_20250420_213125.jpg", (40, 90, 160), spost=8)
    foto("IMG_20250501_100000.jpg", (200, 120, 40), seme=5)
    Image.new("RGB", (1600, 1200), (4, 4, 6)).save(os.path.join(d, "IMG_20250502_235959.jpg"))
    foto("IMG_20250503_120000.jpg", (90, 160, 90), lato=(480, 360), seme=7)
    try:
        import cv2
        import numpy as np
        w = cv2.VideoWriter(os.path.join(d, "VID_20250504_101010.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 15, (640, 360))
        for i in range(22):
            fr = np.zeros((360, 640, 3), np.uint8)
            fr[:] = (30 + i * 5, 80, 160)
            cv2.circle(fr, (100 + i * 20, 180), 50, (255, 255, 255), -1)
            w.write(fr)
        w.release()
    except Exception:
        pass
    return d


if __name__ == "__main__":
    app = App()
    if os.environ.get("DEVICEDESK_FOTO"):
        giro_di_prova(app, os.environ["DEVICEDESK_FOTO"])
    app.mainloop()
