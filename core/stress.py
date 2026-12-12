"""Prove sotto sforzo del PC: processore, scheda video e memoria RAM, con temperature.

- Processore: calcoli pesanti su tutti i core (moltiplicazioni di matrici, che sfruttano ogni core).
- Scheda video: calcoli con OpenCL tramite OpenCV (quasi tutte le schede video lo supportano).
- RAM: riempie una parte della memoria libera con schemi di bit e controlla che si rileggano uguali.
Per un test completo della RAM c'è anche la «Diagnostica memoria Windows» (al riavvio).
"""

import os
import subprocess
import threading
import time

from core.diagnosi import ATTENZIONE, OK, PROBLEMA


def _brucia_cpu(fino, stop):
    import numpy as np
    a = np.random.rand(384, 384)
    b = np.random.rand(384, 384)
    while time.time() < fino and not stop.is_set():
        a = (a @ b) / 384.0   # la moltiplicazione libera il GIL: ogni thread usa un core


def _brucia_gpu(fino, stop, esito):
    try:
        import cv2
        import numpy as np
        if not cv2.ocl.haveOpenCL():
            esito["gpu"] = "OpenCL non disponibile"
            return
        cv2.ocl.setUseOpenCL(True)
        try:
            esito["gpu_nome"] = cv2.ocl.Device.getDefault().name()
        except Exception:
            pass
        img = cv2.UMat(np.random.randint(0, 255, (2160, 3840, 3), dtype=np.uint8))
        giri = 0
        while time.time() < fino and not stop.is_set():
            img = cv2.GaussianBlur(img, (31, 31), 0)
            img = cv2.resize(cv2.resize(img, (1920, 1080)), (3840, 2160))
            giri += 1
            if giri % 10 == 0:
                img.get()  # aspetta che la scheda finisca
        esito["gpu"] = f"{giri} giri completati"
    except Exception as exc:
        esito["gpu"] = f"non riuscita: {exc}"


def prova_ram(quota=0.25, massimo=4 * 1024 ** 3, stop=None, avanzamento=None):
    """Scrive e rilegge schemi di bit in una parte della RAM libera. (byte provati, errori)."""
    import numpy as np
    import psutil
    n = int(min(psutil.virtual_memory().available * quota, massimo)) // 8
    if n <= 0:
        return 0, 0
    errori = 0
    blocco = 16 * 1024 * 1024  # 128 MB per volta
    mem = np.empty(n, dtype=np.uint64)
    schemi = [0x5555555555555555, 0xAAAAAAAAAAAAAAAA, 0xFFFFFFFFFFFFFFFF, 0]
    totale = len(schemi) + 1
    for i, s in enumerate(schemi):
        if stop is not None and stop.is_set():
            break
        mem.fill(s)
        for inizio in range(0, n, blocco):
            errori += int(np.count_nonzero(mem[inizio:inizio + blocco] != np.uint64(s)))
        if avanzamento:
            avanzamento(i + 1, totale)
    if not (stop is not None and stop.is_set()):
        k = np.uint64(0x9E3779B97F4A7C15)   # ogni cella con un valore diverso: trova indirizzi scambiati
        for inizio in range(0, n, blocco):
            fine = min(n, inizio + blocco)
            mem[inizio:fine] = np.arange(inizio, fine, dtype=np.uint64) * k
        for inizio in range(0, n, blocco):
            fine = min(n, inizio + blocco)
            errori += int(np.count_nonzero(mem[inizio:fine] != np.arange(inizio, fine, dtype=np.uint64) * k))
        if avanzamento:
            avanzamento(totale, totale)
    del mem
    return n * 8, errori


class Prova:
    """Prova sotto sforzo in sottofondo. Legge temperature e frequenze ogni 2 secondi in self.campioni."""

    def __init__(self, secondi=180, cpu=True, gpu=True):
        self.secondi, self.cpu, self.gpu = secondi, cpu, gpu
        self.stop = threading.Event()
        self.campioni = []      # dict: t, cpu, cpu_mhz, sistema_temp, gpu_temp, gpu_uso
        self.esito = {}
        self.inizio = None
        self.finita = False

    def avvia(self):
        threading.Thread(target=self._lavora, daemon=True).start()

    def _lavora(self):
        import psutil
        from core import monitor
        monitor.MONITOR.accendi()
        self.inizio = time.time()
        fino = self.inizio + self.secondi
        thread = []
        if self.cpu:
            for _ in range(os.cpu_count() or 4):
                t = threading.Thread(target=_brucia_cpu, args=(fino, self.stop), daemon=True)
                t.start()
                thread.append(t)
        if self.gpu:
            t = threading.Thread(target=_brucia_gpu, args=(fino, self.stop, self.esito), daemon=True)
            t.start()
            thread.append(t)
        try:
            while time.time() < fino and not self.stop.is_set():
                u = dict(monitor.MONITOR.ultimo)
                f = psutil.cpu_freq()
                self.campioni.append({"t": time.time() - self.inizio, "cpu": psutil.cpu_percent(None),
                                      "cpu_mhz": f.current if f else None, "sistema_temp": u.get("sistema_temp"),
                                      "gpu_temp": u.get("gpu_temp"), "gpu_uso": u.get("gpu_uso")})
                time.sleep(2)
        finally:
            self.stop.set()
            for t in thread:
                t.join(timeout=10)
            monitor.MONITOR.spegni()
            self.finita = True

    def ferma(self):
        self.stop.set()


def _massimo(campioni, chiave):
    v = [c[chiave] for c in campioni if c.get(chiave) is not None]
    return max(v) if v else None


def valuta(campioni, esito, ram=None):
    """(righe dei risultati, controlli con giudizio)."""
    righe, c = [], []
    if not campioni:
        return righe, c
    durata = campioni[-1]["t"]
    righe.append(("Durata", f"{durata / 60:.1f} minuti"))
    uso = [x["cpu"] for x in campioni[2:] if x.get("cpu") is not None]
    if uso:
        righe.append(("Carico medio del processore", f"{sum(uso) / len(uso):.0f}%"))
    t_cpu, t_gpu = _massimo(campioni, "sistema_temp"), _massimo(campioni, "gpu_temp")
    if t_cpu is not None:
        righe.append(("Temperatura massima del sistema", f"{t_cpu:.0f} °C"))
        es = PROBLEMA if t_cpu >= 95 else ATTENZIONE if t_cpu >= 85 else OK
        c.append(("Temperatura sotto sforzo", f"{t_cpu:.0f} °C", es,
                  "Normale." if es == OK else "Alta: pulisci ventole e dissipatore, rifai la pasta termica."
                  if es == ATTENZIONE else "Troppo alta: rischio spegnimenti e rallentamenti. Pulizia e pasta termica urgenti."))
    else:
        c.append(("Temperatura sotto sforzo", "non leggibile", ATTENZIONE,
                  "Questo PC non mostra la temperatura a Windows: controlla con il software della scheda madre."))
    mhz = [x["cpu_mhz"] for x in campioni if x.get("cpu_mhz")]
    if len(mhz) > 10:
        inizio = sum(mhz[2:6]) / 4
        fine = sum(mhz[-5:]) / 5
        righe.append(("Frequenza del processore", f"{inizio:.0f} MHz all'inizio, {fine:.0f} MHz alla fine"))
        calo = (inizio - fine) / inizio if inizio else 0
        es = ATTENZIONE if calo > 0.2 else OK
        c.append(("Prestazioni nel tempo", f"calo del {max(0, calo) * 100:.0f}%", es,
                  "Stabili." if es == OK else "Il processore rallenta per il caldo (thermal throttling): pulizia e pasta termica."))
    if esito.get("gpu"):
        righe.append(("Scheda video", f"{esito.get('gpu_nome', '')}: {esito['gpu']}".strip(": ")))
    if t_gpu is not None:
        righe.append(("Temperatura massima scheda video", f"{t_gpu:.0f} °C"))
        es = PROBLEMA if t_gpu >= 92 else ATTENZIONE if t_gpu >= 84 else OK
        c.append(("Scheda video sotto sforzo", f"{t_gpu:.0f} °C", es,
                  "Normale." if es == OK else "Calda: pulisci la scheda video e controlla le ventole."))
    if ram:
        byte, errori = ram
        righe.append(("Memoria RAM provata", f"{byte / 1024 ** 3:.1f} GB, {errori} errori"))
        c.append(("Memoria RAM", "nessun errore" if not errori else f"{errori} errori", OK if not errori else PROBLEMA,
                  "Normale." if not errori else "Errori nella RAM: prova un banco per volta e sostituisci quello guasto."))
    return righe, c


def apri_diagnostica_memoria():
    """Diagnostica memoria Windows: chiede di riavviare e prova la RAM a fondo prima che parta Windows."""
    subprocess.Popen(["mdsched.exe"], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
