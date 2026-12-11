"""Monitor in tempo reale: carico CPU, RAM, temperature e ventola della scheda video.

- CPU e RAM: psutil.
- Scheda video NVIDIA: nvidia-smi (installato con il driver) → temperatura, uso, ventola, consumo.
- Temperatura «di sistema»: contatori di Windows «Thermal Zone Information» (sensore ACPI della scheda madre),
  letti con le API PDH senza permessi di amministratore. Non è la temperatura interna della CPU: su molti
  PC fissi è un valore fisso (27,8 °C) e lo segnaliamo come non affidabile.
"""

import collections
import os
import shutil
import subprocess
import threading
import time

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
STORIA = 150          # campioni tenuti (con un campione ogni 2 s = 5 minuti)
INTERVALLO = 2.0


# --------------------------------------------------------------------------- scheda video
def _exe_nvidia():
    return shutil.which("nvidia-smi") or (r"C:\Windows\System32\nvidia-smi.exe"
                                          if os.path.exists(r"C:\Windows\System32\nvidia-smi.exe") else None)


def leggi_nvidia():
    exe = _exe_nvidia()
    if not exe:
        return []
    try:
        r = subprocess.run([exe, "--query-gpu=name,temperature.gpu,utilization.gpu,fan.speed,power.draw,"
                                 "memory.used,memory.total,clocks.gr",
                            "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=8,
                           creationflags=NO_WINDOW)
    except Exception:
        return []
    return [parse_riga_nvidia(r) for r in r.stdout.splitlines() if r.strip()]


def parse_riga_nvidia(riga):
    campi = [c.strip() for c in riga.split(",")]

    def num(i):
        try:
            return float(campi[i])
        except (IndexError, ValueError):
            return None   # "[N/A]" o "[Not Supported]"
    return {"nome": campi[0] if campi else "GPU", "temp": num(1), "uso": num(2), "ventola": num(3),
            "watt": num(4), "vram_usata": num(5), "vram_tot": num(6), "mhz": num(7)}


# --------------------------------------------------------------------------- zone termiche (PDH)
class ZoneTermiche:
    CONTATORE = r"\Thermal Zone Information(*)\High Precision Temperature"

    def __init__(self):
        self.ok = False
        if os.name != "nt":
            return
        try:
            import ctypes
            from ctypes import wintypes
            self.ct, self.wt = ctypes, wintypes
            self.pdh = ctypes.windll.pdh
            self.query, self.counter = ctypes.c_void_p(), ctypes.c_void_p()
            if self.pdh.PdhOpenQueryW(None, 0, ctypes.byref(self.query)) != 0:
                return
            if self.pdh.PdhAddEnglishCounterW(self.query, self.CONTATORE, 0, ctypes.byref(self.counter)) != 0:
                return
            self.pdh.PdhCollectQueryData(self.query)
            self.ok = True
        except Exception:
            self.ok = False

    def leggi(self):
        """{nome_zona: gradi_celsius}"""
        if not self.ok:
            return {}
        ct = self.ct

        class VALORE(ct.Structure):
            _fields_ = [("stato", ct.c_ulong), ("pad", ct.c_ulong), ("double", ct.c_double)]

        class ELEMENTO(ct.Structure):
            _fields_ = [("nome", ct.c_wchar_p), ("valore", VALORE)]
        try:
            if self.pdh.PdhCollectQueryData(self.query) != 0:
                return {}
            dim, n = ct.c_ulong(0), ct.c_ulong(0)
            PDH_FMT_DOUBLE = 0x00000200
            self.pdh.PdhGetFormattedCounterArrayW(self.counter, PDH_FMT_DOUBLE, ct.byref(dim), ct.byref(n), None)
            if not dim.value:
                return {}
            buf = (ct.c_byte * dim.value)()
            if self.pdh.PdhGetFormattedCounterArrayW(self.counter, PDH_FMT_DOUBLE, ct.byref(dim), ct.byref(n), buf) != 0:
                return {}
            elementi = ct.cast(buf, ct.POINTER(ELEMENTO))
            out = {}
            for i in range(n.value):
                e = elementi[i]
                if e.valore.stato == 0 and e.valore.double > 0:
                    out[e.nome or f"zona{i}"] = round(e.valore.double / 10 - 273.15, 1)  # decimi di Kelvin
            return out
        except Exception:
            return {}


def zona_affidabile(valori):
    """Un valore che non cambia mai, o è il classico 27,8 °C dei BIOS, non è una temperatura reale."""
    v = [x for x in valori if x is not None]
    if len(v) < 5:
        return True
    if max(v) - min(v) < 0.05:
        return False
    return not all(abs(x - 27.85) < 0.2 for x in v)


# --------------------------------------------------------------------------- monitor
class Monitor:
    """Raccoglie un campione ogni 2 secondi mentre è acceso. Leggero: si accende solo quando serve."""

    def __init__(self):
        self.storia = collections.defaultdict(lambda: collections.deque(maxlen=STORIA))
        self.ultimo = {}
        self._utenti = 0
        self._lock = threading.Lock()
        self._thread = None
        self._zone = None

    def accendi(self):
        with self._lock:
            self._utenti += 1
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._ciclo, daemon=True)
                self._thread.start()

    def spegni(self):
        with self._lock:
            self._utenti = max(0, self._utenti - 1)

    def _ciclo(self):
        try:
            import psutil
        except Exception:
            psutil = None
        if self._zone is None:
            self._zone = ZoneTermiche()
        if psutil:
            psutil.cpu_percent(None)
        while True:
            with self._lock:
                if self._utenti == 0:
                    self._thread = None
                    return
            inizio = time.time()
            c = {"ora": inizio}
            if psutil:
                c["cpu"] = psutil.cpu_percent(None)
                vm = psutil.virtual_memory()
                c["ram"], c["ram_usata"], c["ram_tot"] = vm.percent, vm.used, vm.total
            gpu = leggi_nvidia()
            if gpu:
                g = gpu[0]
                c.update({"gpu_nome": g["nome"], "gpu_temp": g["temp"], "gpu_uso": g["uso"],
                          "gpu_ventola": g["ventola"], "gpu_watt": g["watt"], "gpu_mhz": g["mhz"],
                          "vram": (g["vram_usata"] / g["vram_tot"] * 100) if g["vram_tot"] else None})
            zone = self._zone.leggi()
            if zone:
                c["zone"] = zone
                c["sistema_temp"] = max(zone.values())
            for k, v in c.items():
                if isinstance(v, (int, float)) or v is None:
                    self.storia[k].append(v)
            self.ultimo = c
            time.sleep(max(0.2, INTERVALLO - (time.time() - inizio)))

    def serie(self, chiave):
        return list(self.storia.get(chiave, ()))


MONITOR = Monitor()
