"""Viste di «Questo PC» (temperature, dischi, avvio, driver, spazio) e pagina Riepilogo."""

import datetime
import logging
import os
import subprocess
import threading
import webbrowser
from tkinter import filedialog, messagebox

import customtkinter as ctk

from core import android, avvio, diagnosi, dischi, driver, gaming, monitor, sincronizza
from ui import tema
from ui.tema import (ACC, BAD, CARD2, DIM, PRIM, TXT, WARN, barra, bottone, card, etichetta, font, interruttore,
                     pillola, riga_esito, sezione, tessera, vuoto)

APP = "DeviceDesk"
COL = {dischi.OK: ACC, dischi.ATTENZIONE: WARN, dischi.PROBLEMA: BAD}


def svuota(w):
    for c in w.winfo_children():
        c.destroy()


def in_thread(fn):
    threading.Thread(target=fn, daemon=True).start()


def apri_in_esplora(percorso, seleziona=True):
    try:
        if os.name == "nt":
            if seleziona and os.path.isfile(percorso):
                subprocess.Popen(["explorer", "/select,", os.path.normpath(percorso)])
            else:
                os.startfile(percorso)
    except Exception:
        logging.exception("esplora risorse")


def gradi(v):
    return "–" if v is None else f"{v:.0f} °C"


def percento(v):
    return "–" if v is None else f"{v:.0f}%"


# =========================================================================== temperature e carico
class VistaTemperature(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.acceso = False
        self.grid_columnconfigure(0, weight=1)
        riga = ctk.CTkFrame(self, fg_color="transparent")
        riga.grid(row=0, column=0, sticky="ew")
        self.tessere = {}
        for i, (k, t) in enumerate((("cpu", "Carico CPU"), ("ram", "RAM usata"), ("gpu_temp", "Scheda video"),
                                    ("gpu_ventola", "Ventola scheda video"), ("sistema_temp", "Sensore di sistema"))):
            riga.grid_columnconfigure(i, weight=1, uniform="t")
            self.tessere[k] = tessera(riga, t, "–", "")
            self.tessere[k].grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 8, 0))

        for r, (titolo, attr) in enumerate((("Temperature (°C)", "g_temp"), ("Utilizzo (%)", "g_uso")), start=1):
            box = card(self)
            box.grid(row=r, column=0, sticky="ew", pady=(10, 0))
            testa = ctk.CTkFrame(box, fg_color="transparent")
            testa.pack(fill="x", padx=16, pady=(12, 0))
            etichetta(testa, titolo, bold=True).pack(side="left")
            leg = ctk.CTkFrame(testa, fg_color="transparent")
            leg.pack(side="right")
            setattr(self, attr + "_leg", leg)
            g = tema.Grafico(box, altezza=150, massimo=100)
            g.pack(fill="x", padx=10, pady=(4, 10))
            setattr(self, attr, g)
        self._legenda(self.g_temp_leg, (("Scheda video", BAD), ("Sistema", WARN)))
        self._legenda(self.g_uso_leg, (("CPU", PRIM), ("Scheda video", ACC), ("RAM", WARN)))
        self.nota = ctk.CTkLabel(self, text="", font=font(12), text_color=DIM, justify="left", anchor="w", wraplength=900)
        self.nota.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        self.after(300, self._ciclo)

    @staticmethod
    def _legenda(f, voci):
        for t, c in voci:
            ctk.CTkFrame(f, width=10, height=10, corner_radius=5, fg_color=c).pack(side="left", padx=(12, 5))
            ctk.CTkLabel(f, text=t, font=font(11), text_color=DIM).pack(side="left")

    def _ciclo(self):
        if not self.winfo_exists():
            return
        visibile = self.winfo_viewable()
        if visibile and not self.acceso:
            monitor.MONITOR.accendi()
            self.acceso = True
        elif not visibile and self.acceso:
            monitor.MONITOR.spegni()
            self.acceso = False
        if visibile:
            self.aggiorna()
        self.after(2000, self._ciclo)

    def aggiorna(self):
        m = monitor.MONITOR
        u = m.ultimo
        if not u:
            return
        self.tessere["cpu"].valore.configure(text=percento(u.get("cpu")))
        self.tessere["ram"].valore.configure(text=percento(u.get("ram")))
        if u.get("ram_tot"):
            self.tessere["ram"].sotto.configure(text=f"{diagnosi.gb(u['ram_usata'])} di {diagnosi.gb(u['ram_tot'])}")
        gt = u.get("gpu_temp")
        self.tessere["gpu_temp"].valore.configure(text=gradi(gt), text_color=BAD if (gt or 0) >= 85 else WARN if (gt or 0) >= 75 else TXT)
        self.tessere["gpu_temp"].sotto.configure(text=(u.get("gpu_nome") or "nessuna NVIDIA trovata")[:34])
        self.tessere["gpu_ventola"].valore.configure(text=percento(u.get("gpu_ventola")))
        self.tessere["gpu_ventola"].sotto.configure(text="ferma (0 RPM) a riposo" if u.get("gpu_ventola") == 0 else
                                                     (f"{u['gpu_watt']:.0f} W" if u.get("gpu_watt") else ""))
        st = u.get("sistema_temp")
        affidabile = monitor.zona_affidabile(m.serie("sistema_temp"))
        self.tessere["sistema_temp"].valore.configure(text=gradi(st) if affidabile or st is None else "n.d.")
        self.tessere["sistema_temp"].sotto.configure(text="sensore ACPI della scheda madre" if affidabile
                                                     else "valore fisso del BIOS, non reale")
        self.g_temp.imposta({"Scheda video": (BAD, m.serie("gpu_temp")),
                             "Sistema": (WARN, m.serie("sistema_temp") if affidabile else [])}, massimo=100)
        self.g_uso.imposta({"CPU": (PRIM, m.serie("cpu")), "Scheda video": (ACC, m.serie("gpu_uso")),
                            "RAM": (WARN, m.serie("ram"))}, massimo=100)
        cpu = [x for x in m.serie("cpu")[-30:] if x is not None]
        note = []
        if cpu and max(cpu) - min(cpu) > 40 and sum(cpu) / len(cpu) < 25:
            note.append("Il carico della CPU fa dei picchi anche a riposo: è la causa tipica delle ventole che "
                        "salgono e scendono. Con il piano «Bilanciato» e una curva delle ventole più dolce nel BIOS "
                        "il rumore si calma.")
        note.append("La temperatura interna della CPU richiede un driver speciale che DeviceDesk non installa: "
                    "se ti serve il valore esatto usa HWiNFO (gratuito).")
        self.nota.configure(text="  ".join(note))


# =========================================================================== dischi
class VistaDischi(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        az = ctk.CTkFrame(self, fg_color="transparent")
        az.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        self.b = bottone(az, "⟳  Controlla dischi", self.carica, width=180)
        self.b.pack(side="left")
        etichetta(az, "Legge lo stato SMART che i dischi comunicano a Windows. Non modifica niente.", DIM, 12
                  ).pack(side="left", padx=12)
        self.area = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.area.grid(row=1, column=0, sticky="nsew")
        self.area.grid_columnconfigure(0, weight=1)
        self.caricato = False
        self.bind("<Map>", lambda e: None if self.caricato else self.carica(), add="+")

    def carica(self):
        self.caricato = True
        self.b.configure(state="disabled", text="Controllo…")

        def lavora():
            try:
                d = dischi.leggi_dischi()
                self.after(0, lambda: self._mostra(d))
            except Exception as exc:
                logging.exception("dischi")
                self.app.stato(f"Non riesco a leggere i dischi: {exc}")
            finally:
                self.after(0, lambda: self.b.configure(state="normal", text="⟳  Controlla dischi"))
        in_thread(lavora)

    def _mostra(self, elenco):
        svuota(self.area)
        if not elenco:
            vuoto(self.area, "💽", "Nessun disco letto", "Windows non ha restituito informazioni sui dischi.").grid(pady=60)
            return
        mancano = False
        for i, d in enumerate(elenco):
            esito, note = dischi.valuta_disco(d)
            f = card(self.area)
            f.grid(row=i, column=0, sticky="ew", pady=5)
            f.grid_columnconfigure(1, weight=1)
            tipo = {"SSD": "SSD", "HDD": "Disco meccanico"}.get(d.get("tipo"), d.get("tipo") or "")
            ctk.CTkLabel(f, text="💾" if "SSD" in tipo else "🖴", font=font(26), width=56, height=56, corner_radius=14,
                         fg_color=tema.tinta(COL[esito], .14)).grid(row=0, column=0, rowspan=3, padx=16, pady=16, sticky="n")
            testa = ctk.CTkFrame(f, fg_color="transparent")
            testa.grid(row=0, column=1, sticky="ew", pady=(16, 0))
            etichetta(testa, d.get("nome") or "Disco", bold=True, dim=15).pack(side="left")
            pillola(testa, {"ok": "In salute", "attenzione": "Da tenere d'occhio", "problema": "Problema"}[esito],
                    COL[esito]).pack(side="left", padx=10)
            lettere = " ".join(f"{x}:" for x in (d.get("lettere") or "").split())
            dett = " · ".join(x for x in (tipo, d.get("bus"), diagnosi.gb(d.get("dim")), lettere and f"unità {lettere}") if x)
            etichetta(f, dett, DIM, 12, anchor="w").grid(row=1, column=1, sticky="w")
            info = ctk.CTkFrame(f, fg_color="transparent")
            info.grid(row=2, column=1, sticky="ew", pady=(8, 14), padx=(0, 16))
            vita = dischi.vita_residua(d)
            if vita is not None:
                r = ctk.CTkFrame(info, fg_color="transparent")
                r.pack(fill="x")
                etichetta(r, f"Vita residua {vita}%", TXT, 12, True, width=140, anchor="w").pack(side="left")
                barra(r, vita / 100, ACC if vita > 30 else WARN if vita > 10 else BAD).pack(side="left", fill="x",
                                                                                             expand=True, padx=8)
            dati = []
            if d.get("temp"):
                dati.append(f"🌡 {d['temp']} °C")
            if d.get("ore") is not None:
                dati.append(f"⏱ {d['ore']:,} ore di accensione".replace(",", "."))
            if d.get("accensioni") is not None:
                dati.append(f"⏻ {d['accensioni']:,} accensioni".replace(",", "."))
            if dati:
                etichetta(info, "    ".join(dati), DIM, 12, anchor="w").pack(anchor="w", pady=(6, 0))
            for n in note:
                etichetta(info, n, COL[esito] if esito != dischi.OK else DIM, 12, anchor="w", justify="left",
                          wraplength=780).pack(anchor="w", pady=(4, 0))
            if vita is None and d.get("temp") is None:
                mancano = True
        if mancano and not gaming.amministratore():
            etichetta(self.area, "ℹ  Usura e temperatura si leggono solo avviando DeviceDesk come amministratore "
                                 "(tasto destro sull'icona › Esegui come amministratore).", WARN, 12,
                      anchor="w").grid(row=len(elenco), column=0, sticky="w", pady=8)
        self.app.stato("Stato dei dischi aggiornato.")


# =========================================================================== avvio
class VistaAvvio(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        az = ctk.CTkFrame(self, fg_color="transparent")
        az.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        bottone(az, "⟳  Aggiorna", self.carica, primario=False, width=120).pack(side="left")
        self.l = etichetta(az, "", DIM, 12)
        self.l.pack(side="left", padx=12)
        bottone(az, "Apri in Gestione attività", lambda: subprocess.Popen(["taskmgr", "/7", "/startup"])
                if os.name == "nt" else None, primario=False, width=200).pack(side="right")
        self.area = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.area.grid(row=1, column=0, sticky="nsew")
        self.area.grid_columnconfigure(0, weight=1)
        self.caricato = False
        self.bind("<Map>", lambda e: None if self.caricato else self.carica(), add="+")

    def carica(self):
        self.caricato = True
        try:
            voci = avvio.elenco()
        except Exception as exc:
            logging.exception("avvio")
            voci = []
            self.app.stato(f"Errore: {exc}")
        svuota(self.area)
        attivi = sum(v["attivo"] for v in voci)
        self.l.configure(text=f"{attivi} programmi partono con Windows. Disattivare non disinstalla niente "
                              "e si può riattivare in ogni momento.")
        if not voci:
            vuoto(self.area, "🚀", "Nessun programma all'avvio", "").grid(pady=60)
            return
        for i, v in enumerate(sorted(voci, key=lambda v: (not v["attivo"], v["nome"].lower()))):
            f = card(self.area, corner_radius=12)
            f.grid(row=i, column=0, sticky="ew", pady=3)
            t = ctk.CTkFrame(f, fg_color="transparent")
            t.pack(side="left", fill="x", expand=True, padx=16, pady=10)
            riga = ctk.CTkFrame(t, fg_color="transparent")
            riga.pack(anchor="w")
            etichetta(riga, v["nome"], bold=True).pack(side="left")
            if v["per"] == "tutti":
                pillola(riga, "tutti gli utenti", DIM).pack(side="left", padx=8)
            etichetta(t, v["eseguibile"], DIM, 11, anchor="w").pack(anchor="w")
            var = ctk.BooleanVar(value=v["attivo"])
            sw = interruttore(f, "", var, width=56)
            sw.configure(command=lambda v=v, var=var: self._cambia(v, var))
            sw.pack(side="right", padx=16)

    def _cambia(self, voce, var):
        try:
            avvio.imposta(voce, var.get())
            self.app.stato(f"«{voce['nome']}» {'partirà' if var.get() else 'non partirà più'} con Windows.")
        except PermissionError:
            var.set(not var.get())
            messagebox.showinfo(APP, "Questo programma è impostato per tutti gli utenti: per cambiarlo avvia "
                                     "DeviceDesk come amministratore, oppure usa Gestione attività.")
        except Exception as exc:
            var.set(not var.get())
            messagebox.showerror(APP, f"Non riesco a cambiarlo: {exc}")


# =========================================================================== driver
class VistaDriver(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        az = ctk.CTkFrame(self, fg_color="transparent")
        az.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        self.b = bottone(az, "⟳  Controlla driver", self.carica, width=180)
        self.b.pack(side="left")
        bottone(az, "Aggiornamenti facoltativi di Windows", lambda: self._apri("ms-settings:windowsupdate-optionalupdates"),
                primario=False, width=270).pack(side="right")
        self.area = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.area.grid(row=1, column=0, sticky="nsew")
        self.area.grid_columnconfigure(0, weight=1)
        self.caricato = False
        self.bind("<Map>", lambda e: None if self.caricato else self.carica(), add="+")

    def _apri(self, cosa):
        try:
            os.startfile(cosa)
        except Exception as exc:
            self.app.stato(f"Non riesco ad aprire {cosa}: {exc}")

    def carica(self):
        self.caricato = True
        self.b.configure(state="disabled", text="Controllo…")
        svuota(self.area)
        etichetta(self.area, "Leggo i driver installati (qualche secondo)…", DIM).grid(pady=40)

        def lavora():
            try:
                d = driver.leggi()
                self.after(0, lambda: self._mostra(d))
            except Exception as exc:
                logging.exception("driver")
                self.app.stato(f"Non riesco a leggere i driver: {exc}")
            finally:
                self.after(0, lambda: self.b.configure(state="normal", text="⟳  Controlla driver"))
        in_thread(lavora)

    def _mostra(self, d):
        svuota(self.area)
        r = 0
        sezione(self.area, "Scheda video").grid(row=r, column=0, sticky="w", pady=(0, 4))
        r += 1
        for v in d["video"]:
            mesi = v.get("mesi")
            c = ACC if mesi is not None and mesi < 6 else WARN if mesi is not None and mesi < 18 else BAD if mesi else DIM
            quando = f"del {v['data']}" + (f" ({mesi} mesi fa)" if mesi is not None else "") if v.get("data") else ""
            consiglio = "Aggiornato." if c == ACC else "Conviene aggiornarlo: i driver nuovi migliorano prestazioni e stabilità nei giochi."
            f, dx = riga_esito(self.area, c, v["nome"], f"Driver {v.get('versione', '?')} {quando}. {consiglio}")
            f.grid(row=r, column=0, sticky="ew", pady=3)
            r += 1
            if v.get("url"):
                bottone(dx, f"Pagina driver {v['marca']}", lambda u=v["url"]: webbrowser.open(u), primario=c != ACC,
                        width=170).pack()
        sezione(self.area, "Dispositivi con problemi").grid(row=r, column=0, sticky="w", pady=(14, 4))
        r += 1
        if not d["problemi"]:
            f, _ = riga_esito(self.area, ACC, "Nessun dispositivo con problemi", "Gestione dispositivi non segnala errori.")
            f.grid(row=r, column=0, sticky="ew", pady=3)
            r += 1
        for p in d["problemi"]:
            f, dx = riga_esito(self.area, BAD, p["nome"], f"Windows dice: {p['spiegazione']} (codice {p['codice']}).")
            f.grid(row=r, column=0, sticky="ew", pady=3)
            r += 1
            bottone(dx, "Gestione dispositivi", lambda: self._apri("devmgmt.msc"), primario=False, width=160).pack()
        vecchi = [x for x in d["driver"] if (x.get("mesi") or 0) >= 36]
        sezione(self.area, f"Driver di rete, audio e Bluetooth più vecchi di 3 anni ({len(vecchi)})").grid(
            row=r, column=0, sticky="w", pady=(14, 4))
        r += 1
        if not vecchi:
            etichetta(self.area, "Nessuno.", DIM, 12).grid(row=r, column=0, sticky="w")
            r += 1
        for x in vecchi[:15]:
            f, dx = riga_esito(self.area, WARN, x["nome"], f"{x.get('produttore', '')} · versione {x.get('versione', '?')} "
                                                           f"del {x.get('data', '?')}. Spesso un driver vecchio funziona "
                                                           "benissimo: aggiornalo solo se hai problemi.")
            f.grid(row=r, column=0, sticky="ew", pady=3)
            r += 1
            if x.get("url"):
                bottone(dx, "Pagina driver", lambda u=x["url"]: webbrowser.open(u), primario=False, width=130).pack()
        self.app.stato("Controllo dei driver completato.")


# =========================================================================== spazio
class VistaSpazio(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.stop = threading.Event()
        self.storia = []
        self.grid_columnconfigure(0, weight=3)
        self.grid_columnconfigure(1, weight=2)
        self.grid_rowconfigure(2, weight=1)
        az = ctk.CTkFrame(self, fg_color="transparent")
        az.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        self.unita = ctk.StringVar(value=self._unita()[0] if self._unita() else "")
        for u in self._unita():
            bottone(az, f"{u[:2]}", lambda u=u: self.analizza(u), primario=False, width=54).pack(side="left", padx=(0, 6))
        bottone(az, "📁  Scegli cartella…", self._scegli, primario=False, width=170).pack(side="left", padx=(6, 0))
        self.b_stop = bottone(az, "■  Ferma", self.stop.set, primario=False, width=90, state="disabled")
        self.b_stop.pack(side="right")
        self.b_su = bottone(az, "↑  Su", self._su, primario=False, width=70, state="disabled")
        self.b_su.pack(side="right", padx=6)
        self.percorso = etichetta(self, "Scegli un'unità o una cartella: ti mostro cosa occupa più spazio.", DIM, 12, anchor="w")
        self.percorso.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        self.sx = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.sx.grid(row=2, column=0, sticky="nsew", padx=(0, 10))
        self.sx.grid_columnconfigure(0, weight=1)
        self.dx = card(self)
        self.dx.grid(row=2, column=1, sticky="nsew")
        sezione(self.dx, "File più grandi").pack(anchor="w", padx=16, pady=(14, 4))
        self.lista_grandi = ctk.CTkScrollableFrame(self.dx, fg_color="transparent")
        self.lista_grandi.pack(fill="both", expand=True, padx=6, pady=(0, 8))

    @staticmethod
    def _unita():
        try:
            import psutil
            return [p.mountpoint for p in psutil.disk_partitions(all=False) if "cdrom" not in p.opts]
        except Exception:
            return [f"{c}:\\" for c in "CDEFGH" if os.path.exists(f"{c}:\\")]

    def _scegli(self):
        c = filedialog.askdirectory(title="Quale cartella analizzo?")
        if c:
            self.analizza(c)

    def _su(self):
        if len(self.storia) > 1:
            self.storia.pop()
            self.analizza(self.storia.pop())

    def analizza(self, cartella):
        self.stop.clear()
        self.storia.append(cartella)
        self.b_su.configure(state="normal" if len(self.storia) > 1 else "disabled")
        self.b_stop.configure(state="normal")
        self.percorso.configure(text=f"Analizzo {cartella}…", text_color=DIM)
        svuota(self.sx)
        svuota(self.lista_grandi)

        def lavora():
            try:
                ris = dischi.mappa_spazio(cartella, self.stop,
                                          lambda n: self.app.stato(f"Spazio: {n:,} file contati…".replace(",", ".")))
                self.after(0, lambda: self._mostra(cartella, ris))
            except Exception as exc:
                logging.exception("spazio")
                self.app.stato(f"Errore: {exc}")
            finally:
                self.after(0, lambda: self.b_stop.configure(state="disabled"))
        in_thread(lavora)

    def _mostra(self, cartella, ris):
        svuota(self.sx)
        tot = ris["totale"] or 1
        self.percorso.configure(text=f"{cartella}  ·  {diagnosi.gb(ris['totale'])} in {ris['file']:,} file".replace(",", ".")
                                + ("  (interrotto)" if self.stop.is_set() else ""), text_color=TXT)
        massimo = ris["voci"][0][2] if ris["voci"] else 1
        for i, (nome, percorso, byte, cart) in enumerate(ris["voci"][:60]):
            f = ctk.CTkFrame(self.sx, fg_color="transparent", corner_radius=8)
            f.grid(row=i, column=0, sticky="ew", pady=1)
            f.grid_columnconfigure(1, weight=1)
            etichetta(f, ("📁 " if cart else "📄 ") + nome, TXT, 12, width=260, anchor="w").grid(row=0, column=0, sticky="w", padx=8)
            barra(f, byte / massimo, PRIM if cart else DIM, altezza=10).grid(row=0, column=1, sticky="ew", padx=8)
            etichetta(f, f"{diagnosi.gb(byte)}  ·  {byte / tot * 100:.0f}%", DIM, 12, width=130, anchor="e").grid(
                row=0, column=2, padx=8)
            for w in (f,) + tuple(f.winfo_children()):
                try:
                    w.configure(cursor="hand2")
                except Exception:
                    pass
                w.bind("<Button-1>", lambda e, p=percorso, c=cart: self.analizza(p) if c else apri_in_esplora(p))
                w.bind("<Enter>", lambda e, f=f: f.configure(fg_color=CARD2), add="+")
                w.bind("<Leave>", lambda e, f=f: f.configure(fg_color="transparent"), add="+")
        svuota(self.lista_grandi)
        for byte, p in ris["grandi"]:
            r = ctk.CTkFrame(self.lista_grandi, fg_color="transparent")
            r.pack(fill="x", pady=1)
            etichetta(r, diagnosi.gb(byte), TXT, 12, True, width=72, anchor="w").pack(side="left", padx=(8, 4))
            l = etichetta(r, os.path.basename(p), DIM, 12, anchor="w", cursor="hand2")
            l.pack(side="left", fill="x", expand=True)
            l.bind("<Button-1>", lambda e, p=p: apri_in_esplora(p))
        self.app.stato("Clicca una cartella per entrarci, un file per aprirne la posizione.")


# =========================================================================== riepilogo
class PaginaRiepilogo(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.acceso = False
        self.grid_columnconfigure((0, 1), weight=1, uniform="r")
        self.grid_rowconfigure(2, weight=1)
        ora = datetime.datetime.now().hour
        saluto = "Buongiorno" if 5 <= ora < 13 else "Buon pomeriggio" if ora < 18 else "Buonasera"
        tema.intestazione(self, saluto, "Ecco come stanno il tuo PC e i tuoi telefoni.").grid(
            row=0, column=0, columnspan=2, sticky="ew", pady=(0, 16))

        # --- PC
        self.pc = card(self)
        self.pc.grid(row=1, column=0, sticky="nsew", padx=(0, 8))
        testa = ctk.CTkFrame(self.pc, fg_color="transparent")
        testa.pack(fill="x", padx=18, pady=(16, 8))
        etichetta(testa, "🖥  Questo PC", bold=True, dim=15).pack(side="left")
        bottone(testa, "Diagnosi completa", lambda: self.app.vai("pc"), primario=False, width=150, height=30).pack(side="right")
        valori = ctk.CTkFrame(self.pc, fg_color="transparent")
        valori.pack(fill="x", padx=12)
        self.v = {}
        for i, (k, t) in enumerate((("cpu", "CPU"), ("ram", "RAM"), ("gpu_temp", "Scheda video"))):
            valori.grid_columnconfigure(i, weight=1, uniform="v")
            f = ctk.CTkFrame(valori, fg_color=CARD2, corner_radius=12)
            f.grid(row=0, column=i, sticky="ew", padx=6)
            etichetta(f, t, DIM, 11).pack(anchor="w", padx=12, pady=(8, 0))
            self.v[k] = etichetta(f, "–", TXT, 19, True)
            self.v[k].pack(anchor="w", padx=12, pady=(0, 8))
        self.dischi = ctk.CTkFrame(self.pc, fg_color="transparent")
        self.dischi.pack(fill="x", padx=18, pady=(12, 16))

        # --- telefoni
        self.tel = card(self)
        self.tel.grid(row=1, column=1, sticky="nsew", padx=(8, 0))
        testa = ctk.CTkFrame(self.tel, fg_color="transparent")
        testa.pack(fill="x", padx=18, pady=(16, 8))
        etichetta(testa, "📱  Telefoni", bold=True, dim=15).pack(side="left")
        bottone(testa, "Apri", lambda: self.app.vai("telefoni"), primario=False, width=80, height=30).pack(side="right")
        self.l_tel = ctk.CTkFrame(self.tel, fg_color="transparent")
        self.l_tel.pack(fill="x", padx=18)
        self.l_sync = etichetta(self.tel, "", DIM, 12, anchor="w", justify="left", wraplength=440)
        self.l_sync.pack(fill="x", padx=18, pady=(10, 16))

        # --- consigli
        self.cons = card(self)
        self.cons.grid(row=2, column=0, columnspan=2, sticky="nsew", pady=(16, 0))
        sezione(self.cons, "Consigli").pack(anchor="w", padx=18, pady=(14, 6))
        self.l_cons = ctk.CTkScrollableFrame(self.cons, fg_color="transparent")
        self.l_cons.pack(fill="both", expand=True, padx=8, pady=(0, 10))
        self.after(200, self.aggiorna)
        self.after(400, self._ciclo)

    def _ciclo(self):
        if not self.winfo_exists():
            return
        vis = self.winfo_viewable()
        if vis and not self.acceso:
            monitor.MONITOR.accendi()
            self.acceso = True
        elif not vis and self.acceso:
            monitor.MONITOR.spegni()
            self.acceso = False
        if vis:
            u = monitor.MONITOR.ultimo
            self.v["cpu"].configure(text=percento(u.get("cpu")))
            self.v["ram"].configure(text=percento(u.get("ram")))
            self.v["gpu_temp"].configure(text=gradi(u.get("gpu_temp")))
        self.after(2000, self._ciclo)

    def aggiorna(self):
        def lavora():
            dati = {"dischi": [], "telefoni": None, "consigli": []}
            try:
                import psutil
                for p in psutil.disk_partitions(all=False):
                    try:
                        u = psutil.disk_usage(p.mountpoint)
                        dati["dischi"].append((p.mountpoint, u.total, u.free))
                    except Exception:
                        pass
            except Exception:
                pass
            try:
                if android.percorso_adb():
                    dati["telefoni"] = android.dispositivi()
            except Exception:
                pass
            dati["consigli"] = self._consigli(dati)
            self.after(0, lambda: self._mostra(dati))
        in_thread(lavora)

    def _consigli(self, dati):
        out = []
        for m, tot, lib in dati["dischi"]:
            if tot and lib / tot < 0.1:
                out.append((BAD, f"Il disco {m[:2]} è quasi pieno ({diagnosi.gb(lib)} liberi)",
                            "Guarda in «Questo PC › Spazio» cosa occupa di più.", ("Vedi spazio", lambda m=m: self.app.vai("pc", "Spazio"))))
        try:
            n = sum(v["attivo"] for v in avvio.elenco())
            if n > 12:
                out.append((WARN, f"{n} programmi partono con Windows", "Disattivane qualcuno per un avvio più veloce.",
                            ("Gestisci", lambda: self.app.vai("pc", "Avvio"))))
        except Exception:
            pass
        try:
            da_fare = [v for v in gaming.elenco() if v["attiva"] is False and not v["bloccata"]
                       and v["chiave"] != "piano_energetico"]
            if da_fare:
                out.append((PRIM, f"{len(da_fare)} ottimizzazioni per il gaming non attive",
                            "Si applicano con un clic e si possono annullare.", ("Apri Gaming", lambda: self.app.vai("gaming"))))
        except Exception:
            pass
        imp = sincronizza.carica_impostazioni()
        if not imp.get("cartella_pc"):
            out.append((PRIM, "Sincronizza una cartella col telefono", "I film che metti nella cartella arrivano "
                        "da soli sul telefono, via cavo o Wi-Fi.", ("Configura", lambda: self.app.vai("sincronizza"))))
        if not out:
            out.append((ACC, "Tutto in ordine 👍", "Nessun problema trovato al volo. Per un controllo approfondito "
                        "usa «Diagnosi completa».", None))
        return out

    def _mostra(self, dati):
        if not self.winfo_exists():
            return
        svuota(self.dischi)
        for m, tot, lib in dati["dischi"]:
            r = ctk.CTkFrame(self.dischi, fg_color="transparent")
            r.pack(fill="x", pady=3)
            usato = 1 - lib / tot if tot else 0
            etichetta(r, m[:2], TXT, 12, True, width=32, anchor="w").pack(side="left")
            barra(r, usato, BAD if usato > .9 else WARN if usato > .8 else PRIM).pack(side="left", fill="x", expand=True, padx=8)
            etichetta(r, f"{diagnosi.gb(lib)} liberi", DIM, 12, width=110, anchor="e").pack(side="right")
        svuota(self.l_tel)
        tel = dati["telefoni"]
        if not tel:
            etichetta(self.l_tel, "Nessun telefono Android collegato ora." if tel is not None
                      else "Collega un telefono e apri «Telefoni».", DIM, 13, anchor="w").pack(anchor="w")
        for d in tel or []:
            r = ctk.CTkFrame(self.l_tel, fg_color=CARD2, corner_radius=12)
            r.pack(fill="x", pady=3)
            etichetta(r, f"🤖  {d['modello'] or d['seriale']}", TXT, 13, True).pack(side="left", padx=12, pady=10)
            pillola(r, "via Wi-Fi" if android.e_wifi(d["seriale"]) else "via cavo", PRIM).pack(side="right", padx=10)
        imp = sincronizza.carica_impostazioni()
        if imp.get("cartella_pc"):
            self.l_sync.configure(text=f"🔄  Sincronizzazione: {imp['cartella_pc']} → {imp.get('cartella_tel', '')}"
                                       f"  ·  automatica {'attiva' if imp.get('auto') else 'spenta'}")
        svuota(self.l_cons)
        for c, titolo, testo, azione in dati["consigli"]:
            f, dx = riga_esito(self.l_cons, c, titolo, testo, wrap=820)
            f.pack(fill="x", pady=3, padx=4)
            if azione:
                bottone(dx, azione[0], azione[1], primario=False, width=120, height=30).pack()
