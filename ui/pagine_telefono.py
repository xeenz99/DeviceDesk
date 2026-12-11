"""Viste aggiuntive della pagina Telefoni: backup sul PC e pulizia della memoria direttamente sul telefono."""

import datetime
import json
import logging
import os
import tempfile
import threading
from tkinter import filedialog, messagebox

import customtkinter as ctk

from core import android, backup, diagnosi, pulizia_tel
from ui import tema
from ui.tema import (ACC, BAD, CARD2, DIM, PRIM, TXT, WARN, barra, bottone, campo, card, casella, etichetta, font,
                     pillola, schede, sezione, vuoto)

APP = "DeviceDesk"


def svuota(w):
    for c in w.winfo_children():
        c.destroy()


def _file_storico():
    return os.path.join(android.cartella_dati(), "backup.json")


def storico():
    try:
        with open(_file_storico(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def registra(id_tel, dati):
    s = storico()
    s[id_tel] = dati
    with open(_file_storico(), "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=2)


# =========================================================================== backup
class VistaBackup(ctk.CTkFrame):
    def __init__(self, master, pagina):
        super().__init__(master, fg_color="transparent")
        self.pagina, self.app = pagina, pagina.app
        self.stop = threading.Event()
        self.in_corso = False
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)
        self.testa = etichetta(self, "Backup del telefono sul PC", TXT, 18, True, anchor="w")
        self.testa.grid(row=0, column=0, sticky="ew")
        self.l_ultimo = etichetta(self, "", DIM, 12, anchor="w")
        self.l_ultimo.grid(row=1, column=0, sticky="ew", pady=(0, 10))

        box = card(self)
        box.grid(row=2, column=0, sticky="ew")
        box.grid_columnconfigure(1, weight=1)
        etichetta(box, "Cartella sul PC", DIM).grid(row=0, column=0, sticky="w", padx=16, pady=(14, 6))
        self.dest = ctk.StringVar(value=os.path.join(os.path.expanduser("~"), "Documents", APP, "Backup"))
        campo(box, textvariable=self.dest).grid(row=0, column=1, sticky="ew", pady=(14, 6))
        bottone(box, "Scegli…", lambda: self.dest.set(filedialog.askdirectory() or self.dest.get()), primario=False,
                width=90).grid(row=0, column=2, padx=16, pady=(14, 6))
        self.opz = ctk.CTkFrame(box, fg_color="transparent")
        self.opz.grid(row=1, column=0, columnspan=3, sticky="ew", padx=16, pady=(6, 14))
        self.scelte = {}
        for i, k in enumerate(("foto", "video", "documenti", "musica", "whatsapp", "rubrica")):
            v = ctk.BooleanVar(value=k != "musica")
            self.scelte[k] = v
            casella(self.opz, backup.NOMI[k], v).grid(row=i // 2, column=i % 2, sticky="w", padx=(0, 30), pady=3)
        self.l_ios = etichetta(box, "Per l'iPhone faccio un backup completo (app, foto, messaggi, impostazioni) nello "
                                    "stesso formato di iTunes/Apple Devices: si può ripristinare da lì.", DIM, 12,
                               anchor="w", justify="left", wraplength=640)
        az = ctk.CTkFrame(box, fg_color="transparent")
        az.grid(row=3, column=0, columnspan=3, sticky="ew", padx=16, pady=(0, 16))
        self.b_vai = bottone(az, "⬇  Avvia backup", self.avvia, width=170)
        self.b_vai.pack(side="left")
        self.b_stop = bottone(az, "■  Ferma", self.stop.set, primario=False, width=90, state="disabled")
        self.b_stop.pack(side="left", padx=8)
        bottone(az, "📂  Apri cartella", self.apri, primario=False, width=140).pack(side="right")

        stato = card(self)
        stato.grid(row=3, column=0, sticky="nsew", pady=(10, 0))
        stato.grid_columnconfigure(0, weight=1)
        stato.grid_rowconfigure(2, weight=1)
        self.l_stato = etichetta(stato, "Pronto. La seconda volta copio solo i file nuovi.", TXT, 13, True, anchor="w")
        self.l_stato.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 6))
        self.prog = barra(stato, 0)
        self.prog.grid(row=1, column=0, sticky="ew", padx=16)
        self.log = ctk.CTkTextbox(stato, fg_color=CARD2, corner_radius=10, font=("Consolas", 12), text_color=TXT, height=120)
        self.log.grid(row=2, column=0, sticky="nsew", padx=16, pady=(10, 16))

    def mostra(self):
        d = self.pagina.dispositivo
        ios = d and d["tipo"] == "ios"
        if ios:
            self.opz.grid_remove()
            self.l_ios.grid(row=2, column=0, columnspan=3, sticky="ew", padx=16, pady=(0, 12))
        else:
            self.l_ios.grid_remove()
            self.opz.grid()
        nome = (d or {}).get("modello") or "telefono"
        self.testa.configure(text=f"Backup di {nome} sul PC")
        u = storico().get(self._id(d) if d else "", {})
        self.l_ultimo.configure(text=f"Ultimo backup: {u['data']} in {u['cartella']}" if u else
                                "Nessun backup ancora fatto con DeviceDesk per questo telefono.")

    def _id(self, d):
        try:
            return android.id_stabile(d["seriale"]) if d["tipo"] == "android" else d["seriale"]
        except Exception:
            return d["seriale"]

    def scrivi(self, msg):
        def f():
            self.log.insert("end", msg + "\n")
            self.log.see("end")
        self.after(0, f)
        self.app.stato(msg)

    def apri(self):
        d = self.pagina.dispositivo
        p = backup.cartella_backup(self.dest.get(), d["modello"]) if d else self.dest.get()
        p = p if os.path.isdir(p) else self.dest.get()
        os.makedirs(p, exist_ok=True)
        try:
            os.startfile(p)
        except Exception:
            pass

    def avvia(self):
        d = self.pagina.dispositivo
        if not d or d["stato"] != "device":
            return messagebox.showinfo(APP, "Collega il telefono e selezionalo nell'elenco a sinistra.")
        if self.in_corso:
            return
        scelte = [k for k, v in self.scelte.items() if v.get()]
        if d["tipo"] == "android" and not scelte:
            return messagebox.showinfo(APP, "Scegli almeno una cosa da salvare.")
        self.in_corso = True
        self.stop.clear()
        self.b_vai.configure(state="disabled", text="Backup in corso…")
        self.b_stop.configure(state="normal")
        self.prog.set(0)
        self.log.delete("1.0", "end")

        def avanz(nome, i, n):
            self.after(0, lambda: (self.prog.set(i / n if n else 0),
                                   self.l_stato.configure(text=f"{nome}: {i:.0f} di {n:.0f}" if nome != "iPhone"
                                                          else f"iPhone: {i:.0f}%")))

        def lavora():
            inizio = datetime.datetime.now()
            try:
                if d["tipo"] == "ios":
                    ris = backup.backup_iphone(d["seriale"], self.dest.get(), d["modello"], self.scrivi, avanz)
                    testo = "Backup dell'iPhone completato."
                else:
                    ris = backup.backup_android(d["seriale"], self.dest.get(), d["modello"], scelte, self.scrivi,
                                                self.stop, avanz)
                    parti = []
                    if "copiati" in ris:
                        parti.append(f"{ris['copiati']} file nuovi copiati ({diagnosi.gb(ris['byte'])}), "
                                     f"{ris['saltati']} già salvati")
                    rub = ris.get("rubrica")
                    if rub:
                        for k, nome in (("contatti", "contatti"), ("sms", "SMS"), ("chiamate", "chiamate")):
                            parti.append(f"{rub[k]} {nome}" if rub.get(k) is not None else f"{nome}: non leggibili "
                                         "(il telefono non li concede via cavo)")
                    testo = ("Backup interrotto: " if self.stop.is_set() else "Backup completato: ") + "; ".join(parti)
                if not self.stop.is_set():
                    registra(self._id(d), {"data": inizio.strftime("%d/%m/%Y %H:%M"), "cartella": ris["cartella"]})
                self.scrivi(testo)
                self.after(0, lambda: (self.l_stato.configure(text=testo), self.prog.set(1), self.mostra()))
                self.app.notifica("Backup del telefono", testo)
            except Exception as exc:
                logging.exception("backup")
                self.scrivi(f"Errore: {exc}")
                self.after(0, lambda: self.l_stato.configure(text=f"Backup non riuscito: {exc}", text_color=BAD))
            finally:
                self.in_corso = False
                self.after(0, lambda: (self.b_vai.configure(state="normal", text="⬇  Avvia backup"),
                                       self.b_stop.configure(state="disabled")))
        threading.Thread(target=lavora, daemon=True).start()


# =========================================================================== pulizia sul telefono
class VistaPulizia(ctk.CTkFrame):
    MAX_FILE = 300   # file mostrati per categoria (la selezione vale comunque per tutti)

    def __init__(self, master, pagina):
        super().__init__(master, fg_color="transparent")
        self.pagina, self.app = pagina, pagina.app
        self.cat, self.sel_cat, self.esclusi = {}, {}, set()
        self.stop = threading.Event()
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)
        testa = ctk.CTkFrame(self, fg_color="transparent")
        testa.grid(row=0, column=0, sticky="ew")
        etichetta(testa, "Libera memoria sul telefono", TXT, 18, True).pack(side="left")
        self.b_an = bottone(testa, "🔍  Analizza il telefono", self.analizza, width=200)
        self.b_an.pack(side="right")
        self.l_info = etichetta(self, "Cerco doppioni, screenshot, media inviati di WhatsApp, download vecchi, video enormi "
                                      "e il cestino della Galleria. Non cancello niente senza conferma.", DIM, 12,
                                anchor="w", justify="left", wraplength=760)
        self.l_info.grid(row=1, column=0, sticky="ew", pady=(2, 10))
        self.area = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.area.grid(row=2, column=0, sticky="nsew")
        self.area.grid_columnconfigure(0, weight=1)
        fondo = card(self)
        fondo.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        self.l_tot = etichetta(fondo, "", TXT, 13, True)
        self.l_tot.pack(side="left", padx=16, pady=12)
        self.b_el = bottone(fondo, "Elimina selezionati", self.elimina, stile="pericolo", width=170, state="disabled")
        self.b_el.pack(side="right", padx=12, pady=10)
        self.modo = schede(fondo, ["Elimina", "Copia sul PC e poi elimina"], None, height=30)
        self.modo.set("Elimina")
        self.modo.pack(side="right", padx=4)
        vuoto(self.area, "🧹", "Analizza il telefono", "Ci vogliono da pochi secondi a qualche minuto, "
                                                       "in base a quante foto hai.").grid(pady=50)

    def mostra(self):
        pass

    def analizza(self):
        d = self.pagina.dispositivo
        if not d or d["tipo"] != "android" or d["stato"] != "device":
            return messagebox.showinfo(APP, "Questa funzione è per i telefoni Android collegati (via cavo o Wi-Fi). "
                                            "Per l'iPhone usa «Importa foto» e poi la pagina Foto.")
        self.b_an.configure(state="disabled", text="Analizzo…")
        svuota(self.area)
        vuoto(self.area, "⏳", "Leggo i file del telefono…", "").grid(pady=50)

        def lavora():
            try:
                cat, tot, n = pulizia_tel.analizza(d["seriale"], self.app.stato)
                self.after(0, lambda: self._mostra(cat, tot, n))
            except Exception as exc:
                logging.exception("pulizia telefono")
                self.app.stato(f"Analisi non riuscita: {exc}")
            finally:
                self.after(0, lambda: self.b_an.configure(state="normal", text="🔍  Analizza il telefono"))
        threading.Thread(target=lavora, daemon=True).start()

    def _mostra(self, cat, tot, n):
        self.cat, self.esclusi = cat, set()
        self.sel_cat = {k: ctk.BooleanVar(value=pred) for k, _, _, pred in pulizia_tel.CATEGORIE}
        svuota(self.area)
        self.l_info.configure(text=f"Ho letto {n:,} file per {diagnosi.gb(tot)}. Spunta cosa eliminare; "
                                   "apri una voce per vedere i file e togliere quelli che vuoi tenere.".replace(",", "."))
        r = 0
        for k, titolo, spieg, _ in pulizia_tel.CATEGORIE:
            file = cat.get(k) or []
            if not file:
                continue
            peso = sum(f["dim"] for f in file)
            box = card(self.area)
            box.grid(row=r, column=0, sticky="ew", pady=4)
            r += 1
            riga = ctk.CTkFrame(box, fg_color="transparent")
            riga.pack(fill="x", padx=12, pady=10)
            casella(riga, "", self.sel_cat[k], width=24, command=self._totale).pack(side="left")
            t = ctk.CTkFrame(riga, fg_color="transparent")
            t.pack(side="left", fill="x", expand=True, padx=(4, 0))
            etichetta(t, titolo, bold=True, anchor="w").pack(anchor="w")
            etichetta(t, spieg, DIM, 12, anchor="w").pack(anchor="w")
            pillola(riga, f"{len(file)} file · {diagnosi.gb(peso)}", WARN if k in ("doppioni", "cestino", "miniature")
                    else PRIM).pack(side="left", padx=8)
            dett = ctk.CTkFrame(box, fg_color="transparent")
            b = bottone(riga, "Mostra file ▾", None, stile="fantasma", width=110, height=28)
            b.configure(command=lambda k=k, dett=dett, b=b: self._apri_dettaglio(k, dett, b))
            b.pack(side="right")
        if r == 0:
            vuoto(self.area, "✨", "Niente da pulire", "Il telefono è già in ordine.").grid(pady=50)
        self._totale()

    def _apri_dettaglio(self, k, dett, b):
        if dett.winfo_ismapped():
            dett.pack_forget()
            b.configure(text="Mostra file ▾")
            return
        b.configure(text="Nascondi ▴")
        dett.pack(fill="x", padx=12, pady=(0, 10))
        if dett.winfo_children():
            return
        file = sorted(self.cat[k], key=lambda f: -f["dim"])
        for f in file[:self.MAX_FILE]:
            r = ctk.CTkFrame(dett, fg_color=CARD2, corner_radius=8)
            r.pack(fill="x", pady=1)
            v = ctk.BooleanVar(value=f["p"] not in self.esclusi)
            casella(r, "", v, width=24, checkbox_width=16, checkbox_height=16,
                    command=lambda p=f["p"], v=v: self._file(p, v)).pack(side="left", padx=(8, 0), pady=4)
            nome = f["p"].replace("/sdcard/", "")
            l = etichetta(r, nome, TXT, 11, anchor="w", cursor="hand2")
            l.pack(side="left", fill="x", expand=True)
            l.bind("<Button-1>", lambda e, p=f["p"]: self._anteprima(p))
            if f.get("tieni"):
                etichetta(r, "copia di: " + f["tieni"].rsplit("/", 1)[-1], DIM, 11).pack(side="left", padx=6)
            etichetta(r, diagnosi.gb(f["dim"]), DIM, 11, width=70, anchor="e").pack(side="right", padx=8)
        if len(file) > self.MAX_FILE:
            etichetta(dett, f"… e altri {len(file) - self.MAX_FILE} file", DIM, 11).pack(anchor="w", pady=4)

    def _file(self, p, v):
        (self.esclusi.discard if v.get() else self.esclusi.add)(p)
        self._totale()

    def selezionati(self):
        visti, out = set(), []
        for k, v in self.sel_cat.items():
            if v.get():
                for f in self.cat.get(k) or []:
                    if f["p"] not in self.esclusi and f["p"] not in visti:
                        visti.add(f["p"])
                        out.append(f)
        return out

    def _totale(self):
        sel = self.selezionati()
        peso = sum(f["dim"] for f in sel)
        self.l_tot.configure(text=f"{len(sel)} file selezionati · {diagnosi.gb(peso)} da liberare" if self.cat else "")
        self.b_el.configure(state="normal" if sel else "disabled")

    def _anteprima(self, p):
        d = self.pagina.dispositivo
        self.app.stato(f"Apro {p.rsplit('/', 1)[-1]}…")

        def lavora():
            try:
                locale = pulizia_tel.anteprima(d["seriale"], p, os.path.join(tempfile.gettempdir(), "DeviceDesk_anteprime"))
                os.startfile(locale)
            except Exception as exc:
                self.app.stato(f"Non riesco ad aprirlo: {exc}")
        threading.Thread(target=lavora, daemon=True).start()

    def elimina(self):
        d = self.pagina.dispositivo
        sel = self.selezionati()
        if not d or not sel:
            return
        copia = self.modo.get() != "Elimina"
        cartella = None
        if copia:
            cartella = filedialog.askdirectory(title="Dove copio i file prima di eliminarli dal telefono?")
            if not cartella:
                return
        peso = diagnosi.gb(sum(f["dim"] for f in sel))
        if not messagebox.askyesno(APP, f"Elimino dal telefono {len(sel)} file ({peso})?\n\n"
                                        + ("Prima li copio nella cartella scelta, ed elimino solo quelli copiati bene."
                                           if copia else "Attenzione: dal telefono non si possono recuperare."),
                                   icon="warning"):
            return
        self.b_el.configure(state="disabled", text="Elimino…")
        percorsi = [f["p"] for f in sel]

        def lavora():
            try:
                if copia:
                    tolti, _ = pulizia_tel.copia_e_elimina(d["seriale"], percorsi, cartella, self.app.stato)
                else:
                    tolti = pulizia_tel.elimina(d["seriale"], percorsi, self.app.stato)
                self.app.stato(f"Fatto: eliminati {tolti} file dal telefono.")
                self.app.notifica("Pulizia del telefono", f"Eliminati {tolti} file ({peso}).")
                self.after(0, self.analizza)
            except Exception as exc:
                logging.exception("elimina telefono")
                self.app.stato(f"Errore: {exc}")
            finally:
                self.after(0, lambda: self.b_el.configure(text="Elimina selezionati"))
        threading.Thread(target=lavora, daemon=True).start()
