"""Salute dei dischi (SMART tramite Windows) e mappa dello spazio occupato."""

import heapq
import json
import os
import subprocess

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
OK, ATTENZIONE, PROBLEMA = "ok", "attenzione", "problema"

SCRIPT = r"""
$ErrorActionPreference='SilentlyContinue'
$r=@()
foreach($d in Get-PhysicalDisk){
  $c=$null; try{ $c = $d | Get-StorageReliabilityCounter -ErrorAction Stop }catch{}
  $r += [pscustomobject]@{
    nome=$d.FriendlyName; tipo=[string]$d.MediaType; bus=[string]$d.BusType; salute=[string]$d.HealthStatus;
    stato=[string]($d.OperationalStatus -join ', '); dim=[int64]$d.Size; numero=[string]$d.DeviceId;
    usura=$c.Wear; temp=$c.Temperature; temp_max=$c.TemperatureMax; ore=$c.PowerOnHours;
    err_lettura=$c.ReadErrorsUncorrected; err_scrittura=$c.WriteErrorsUncorrected; accensioni=$c.StartStopCycleCount;
    lettere=((Get-Partition -DiskNumber $d.DeviceId | ? DriveLetter | % { [string]$_.DriveLetter }) -join ' ')
  }
}
ConvertTo-Json -Compress -InputObject @($r)
"""


def leggi_dischi():
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", SCRIPT],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90,
                       creationflags=NO_WINDOW)
    testo = r.stdout.strip()
    if not testo:
        return []
    dati = json.loads(testo)
    return dati if isinstance(dati, list) else [dati]


def valuta_disco(d):
    """(esito, elenco di frasi) per un disco."""
    note, esito = [], OK

    def peggiora(e):
        nonlocal esito
        if e == PROBLEMA or (e == ATTENZIONE and esito == OK):
            esito = e
    salute = (d.get("salute") or "").lower()
    if salute and salute not in ("healthy", "0"):
        peggiora(PROBLEMA)
        note.append("Windows segnala il disco come NON in salute: copia subito i dati importanti.")
    usura = d.get("usura")
    if isinstance(usura, (int, float)):
        if usura >= 90:
            peggiora(PROBLEMA)
            note.append(f"Usura {usura}%: l'SSD è a fine vita, pensa a sostituirlo.")
        elif usura >= 70:
            peggiora(ATTENZIONE)
            note.append(f"Usura {usura}%: funziona, ma tieni un backup aggiornato.")
    errori = (d.get("err_lettura") or 0) + (d.get("err_scrittura") or 0)
    if errori:
        peggiora(ATTENZIONE)
        note.append(f"{errori} errori di lettura/scrittura non corretti registrati dal disco.")
    t = d.get("temp")
    if isinstance(t, (int, float)) and t > 150:   # alcuni dischi la riportano in Kelvin
        t = d["temp"] = round(t - 273.15)
    if isinstance(t, (int, float)) and t > 0:
        if t >= 70:
            peggiora(PROBLEMA)
            note.append(f"Temperatura {t} °C: troppo alta, controlla il raffreddamento.")
        elif t >= 60:
            peggiora(ATTENZIONE)
            note.append(f"Temperatura {t} °C: un po' alta.")
    if not note:
        note.append("Nessun problema rilevato.")
    return esito, note


def vita_residua(d):
    usura = d.get("usura")
    return None if not isinstance(usura, (int, float)) else max(0, 100 - usura)


# --------------------------------------------------------------------------- mappa dello spazio
def mappa_spazio(cartella, stop=None, avanzamento=None, quanti_file=30):
    """Dimensione di ogni sottocartella (ricorsiva) e i file più grandi.

    Restituisce {"totale", "voci": [(nome, percorso, byte, è_cartella)], "grandi": [(byte, percorso)], "file"}.
    """
    voci, grandi, contati = [], [], [0]

    def dim_albero(radice):
        tot, pila = 0, [radice]
        while pila:
            if stop is not None and stop.is_set():
                break
            p = pila.pop()
            try:
                with os.scandir(p) as it:
                    for e in it:
                        try:
                            if e.is_symlink():
                                continue
                            if e.is_dir(follow_symlinks=False):
                                pila.append(e.path)
                            elif e.is_file(follow_symlinks=False):
                                s = e.stat(follow_symlinks=False).st_size
                                tot += s
                                contati[0] += 1
                                if len(grandi) < quanti_file:
                                    heapq.heappush(grandi, (s, e.path))
                                elif s > grandi[0][0]:
                                    heapq.heapreplace(grandi, (s, e.path))
                        except OSError:
                            pass
            except OSError:
                pass
            if avanzamento and contati[0] % 2000 == 0:
                avanzamento(contati[0])
        return tot

    try:
        figli = list(os.scandir(cartella))
    except OSError:
        figli = []
    for e in figli:
        if stop is not None and stop.is_set():
            break
        try:
            if e.is_symlink():
                continue
            if e.is_dir(follow_symlinks=False):
                voci.append((e.name, e.path, dim_albero(e.path), True))
            elif e.is_file(follow_symlinks=False):
                s = e.stat().st_size
                contati[0] += 1
                voci.append((e.name, e.path, s, False))
                if len(grandi) < quanti_file:
                    heapq.heappush(grandi, (s, e.path))
                elif s > grandi[0][0]:
                    heapq.heapreplace(grandi, (s, e.path))
        except OSError:
            pass
    voci.sort(key=lambda v: -v[2])
    return {"totale": sum(v[2] for v in voci), "voci": voci, "grandi": sorted(grandi, reverse=True),
            "file": contati[0]}
