"""Diagnostica del PC Windows: legge i dati con PowerShell (una sola chiamata) e li valuta.

Alcuni dati dei dischi (temperatura, usura) richiedono i permessi di amministratore:
senza, vengono semplicemente omessi.
"""

import datetime as dt
import json
import os
import shutil
import subprocess
import time

from .diagnosi import ATTENZIONE, OK, PROBLEMA, gb

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

SCRIPT = r"""
$ErrorActionPreference = 'SilentlyContinue'
$o = [ordered]@{}
$os = Get-CimInstance Win32_OperatingSystem
$cv = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
$o.os = @{ nome = $os.Caption; versione = $cv.DisplayVersion; build = "$($os.BuildNumber).$($cv.UBR)";
           avvio = $os.LastBootUpTime.ToString('o'); ram_tot = [int64]$os.TotalVisibleMemorySize * 1024;
           ram_lib = [int64]$os.FreePhysicalMemory * 1024; pc = $env:COMPUTERNAME }
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$o.cpu = @{ nome = "$($cpu.Name)".Trim(); core = $cpu.NumberOfCores; thread = $cpu.NumberOfLogicalProcessors;
            carico = $cpu.LoadPercentage; mhz = $cpu.MaxClockSpeed }
$o.gpu = @(Get-CimInstance Win32_VideoController | ForEach-Object {
    @{ nome = $_.Name; driver = $_.DriverVersion; data = $(if ($_.DriverDate) { $_.DriverDate.ToString('yyyy-MM-dd') }) } })
$bb = Get-CimInstance Win32_BaseBoard; $bios = Get-CimInstance Win32_BIOS
$o.scheda = @{ produttore = $bb.Manufacturer; modello = $bb.Product; bios = $bios.SMBIOSBIOSVersion;
               bios_data = $(if ($bios.ReleaseDate) { $bios.ReleaseDate.ToString('yyyy-MM-dd') }) }
$o.dischi = @(Get-PhysicalDisk | ForEach-Object {
    $r = $_ | Get-StorageReliabilityCounter
    @{ nome = $_.FriendlyName; tipo = "$($_.MediaType)"; bus = "$($_.BusType)"; salute = "$($_.HealthStatus)";
       dim = [int64]$_.Size; temp = $r.Temperature; usura = $r.Wear; errori = $r.ReadErrorsTotal; ore = $r.PowerOnHours } })
$o.volumi = @(Get-Volume | Where-Object { $_.DriveLetter } | ForEach-Object {
    @{ lettera = "$($_.DriveLetter)"; etichetta = $_.FileSystemLabel; tot = [int64]$_.Size;
       libero = [int64]$_.SizeRemaining; tipo = "$($_.DriveType)" } })
$o.avvio = @(Get-CimInstance Win32_StartupCommand | ForEach-Object { @{ nome = $_.Name; comando = $_.Command } })
$hf = Get-HotFix | Where-Object { $_.InstalledOn } | Sort-Object InstalledOn -Descending | Select-Object -First 1
$o.ultimo_update = $(if ($hf) { $hf.InstalledOn.ToString('yyyy-MM-dd') })
$mp = Get-MpComputerStatus
$o.defender = @{ attivo = $mp.AntivirusEnabled; tempo_reale = $mp.RealTimeProtectionEnabled; firme_giorni = $mp.AntivirusSignatureAge }
$da = (Get-Date).AddDays(-14)
$o.eventi = @{
    spegnimenti = @(Get-WinEvent -FilterHashtable @{ LogName = 'System'; Id = 41; StartTime = $da } -MaxEvents 200).Count
    hardware = @(Get-WinEvent -FilterHashtable @{ LogName = 'System'; ProviderName = 'Microsoft-Windows-WHEA-Logger'; StartTime = $da } -MaxEvents 200).Count
    critici = @(Get-WinEvent -FilterHashtable @{ LogName = 'System'; Level = 1, 2; StartTime = $da } -MaxEvents 1000).Count }
$o.energia = (powercfg /getactivescheme) -join ' '
$p = Test-Connection 1.1.1.1 -Count 3
$o.ping = $(if ($p) { [math]::Round((($p | ForEach-Object { if ($null -ne $_.ResponseTime) { $_.ResponseTime } else { $_.Latency } }) | Measure-Object -Average).Average) })
$o | ConvertTo-Json -Depth 5 -Compress
"""


def _powershell(script, timeout=120):
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout, creationflags=NO_WINDOW)
    return r.stdout.strip()


def _nvidia():
    """Temperatura e uso della scheda video NVIDIA (se presente)."""
    exe = shutil.which("nvidia-smi") or r"C:\Windows\System32\nvidia-smi.exe"
    try:
        r = subprocess.run([exe, "--query-gpu=temperature.gpu,utilization.gpu,driver_version",
                            "--format=csv,noheader,nounits"], capture_output=True, text=True,
                           timeout=10, creationflags=NO_WINDOW)
        t, u, v = [x.strip() for x in r.stdout.splitlines()[0].split(",")]
        return {"temp": int(t), "uso": int(u), "driver": v}
    except Exception:
        return {}


def cartelle_temporanee():
    cartelle = [os.environ.get("TEMP", ""), os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Temp")]
    return [c for c in dict.fromkeys(cartelle) if c and os.path.isdir(c)]


def dimensione_temporanei():
    tot = 0
    for c in cartelle_temporanee():
        for radice, _, nomi in os.walk(c):
            for n in nomi:
                try:
                    tot += os.path.getsize(os.path.join(radice, n))
                except OSError:
                    pass
    return tot


def pulisci_temporanei(giorni=1, log=print):
    """Elimina i file temporanei più vecchi di N giorni. I file in uso vengono saltati."""
    limite = time.time() - giorni * 86400
    liberati, file = 0, 0
    for c in cartelle_temporanee():
        for radice, cartelle, nomi in os.walk(c, topdown=False):
            for n in nomi:
                p = os.path.join(radice, n)
                try:
                    st = os.stat(p)
                    if st.st_mtime < limite:
                        os.remove(p)
                        liberati += st.st_size
                        file += 1
                except OSError:
                    pass  # in uso o protetto: si salta
            for d in cartelle:
                try:
                    os.rmdir(os.path.join(radice, d))  # solo se vuota
                except OSError:
                    pass
    log(f"Pulizia completata: {file} file eliminati, {gb(liberati)} liberati.")
    return liberati


def diagnostica(log=print):
    log("Leggo le informazioni di Windows (qualche secondo)…")
    testo = _powershell(SCRIPT)
    try:
        d = json.loads(testo)
    except json.JSONDecodeError:
        raise RuntimeError("Non riesco a leggere i dati di Windows (PowerShell).")
    log("Controllo scheda video e file temporanei…")
    d["nvidia"] = _nvidia()
    d["temporanei"] = dimensione_temporanei()
    for k in ("gpu", "dischi", "volumi", "avvio"):  # PowerShell restituisce un oggetto se è uno solo
        if isinstance(d.get(k), dict):
            d[k] = [d[k]]
        d[k] = d.get(k) or []
    log("Diagnostica del PC completata.")
    return d


# --------------------------------------------------------------------------- valutazione
def _data(s):
    try:
        return dt.date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def ore_acceso(d):
    try:
        avvio = dt.datetime.fromisoformat(d["os"]["avvio"][:19])
        return (dt.datetime.now() - avvio).total_seconds() / 3600
    except Exception:
        return None


def valuta(d):
    c = []
    oggi = dt.date.today()

    for v in d.get("volumi", []):
        if not v.get("tot") or v.get("tipo") not in ("Fixed", "", None):
            continue
        pct = v["libero"] / v["tot"] * 100
        esito = OK if pct >= 20 else ATTENZIONE if pct >= 10 else PROBLEMA
        nome = f"Disco {v['lettera']}:" + (f" ({v['etichetta']})" if v.get("etichetta") else "")
        c.append((nome, f"{gb(v['libero'])} liberi su {gb(v['tot'])} ({pct:.0f}%)", esito,
                  "Spazio sufficiente." if esito == OK else
                  "Poco spazio: pulisci i file temporanei o sposta file su un altro disco."
                  + (" Su C: sotto il 10% Windows rallenta." if v["lettera"] == "C" else "")))

    for disco in d.get("dischi", []):
        sal = disco.get("salute", "")
        esito = OK if sal in ("Healthy", "0") else PROBLEMA if sal in ("Unhealthy", "2") else ATTENZIONE
        dett = [f"stato {'buono' if esito == OK else sal or 'sconosciuto'}"]
        cons = "Nessun problema rilevato."
        if disco.get("usura") not in (None, 0):
            dett.append(f"usura {disco['usura']}%")
            if disco["usura"] >= 80:
                esito, cons = ATTENZIONE, "SSD molto usurato: fai un backup e pensa a sostituirlo."
        if disco.get("temp"):
            dett.append(f"{disco['temp']} °C")
            if disco["temp"] >= 55 and esito == OK:
                esito, cons = ATTENZIONE, "Disco caldo: controlla la ventilazione del case."
        if disco.get("errori"):
            dett.append(f"{disco['errori']} errori di lettura")
            esito, cons = PROBLEMA, "Errori di lettura: fai subito un backup dei dati di questo disco."
        if disco.get("ore"):
            dett.append(f"{disco['ore'] // 24} giorni di accensione")
        if esito == PROBLEMA and cons == "Nessun problema rilevato.":
            cons = "Windows segnala un problema: fai subito un backup e controlla il disco."
        tipo = {"SSD": "SSD", "HDD": "Hard disk"}.get(disco.get("tipo"), "Disco")
        c.append((f"{tipo} {disco.get('nome', '')}".strip(), " · ".join(dett), esito, cons))

    tot, lib = d.get("os", {}).get("ram_tot"), d.get("os", {}).get("ram_lib")
    if tot and lib is not None:
        uso = (tot - lib) / tot * 100
        esito = OK if uso < 85 else ATTENZIONE
        c.append(("RAM in uso", f"{gb(tot - lib)} su {gb(tot)} ({uso:.0f}%)", esito,
                  "Normale." if esito == OK else "Memoria quasi piena: chiudi programmi o riduci quelli all'avvio."))

    up = _data(d.get("ultimo_update"))
    if up:
        giorni = (oggi - up).days
        esito = OK if giorni <= 45 else ATTENZIONE if giorni <= 120 else PROBLEMA
        c.append(("Ultimo aggiornamento di Windows", f"{up:%d/%m/%Y} ({giorni} giorni fa)", esito,
                  "Aggiornato." if esito == OK else "Apri Windows Update e installa gli aggiornamenti."))

    df = d.get("defender") or {}
    if df:
        if df.get("attivo") is False or df.get("tempo_reale") is False:
            c.append(("Antivirus (Defender)", "protezione disattivata", PROBLEMA,
                      "Riattiva la protezione in tempo reale (a meno che tu non usi un altro antivirus)."))
        else:
            fg = df.get("firme_giorni")
            esito = OK if fg is None or fg <= 3 else ATTENZIONE
            c.append(("Antivirus (Defender)", "attivo" + (f" · definizioni di {fg} giorni fa" if fg is not None else ""),
                      esito, "Protetto." if esito == OK else "Aggiorna le definizioni da Sicurezza di Windows."))

    ev = d.get("eventi") or {}
    if ev.get("spegnimenti"):
        c.append(("Spegnimenti improvvisi (14 giorni)", str(ev["spegnimenti"]), ATTENZIONE,
                  "Il PC si è spento o riavviato senza chiudersi bene: blackout, crash o alimentatore."))
    if ev.get("hardware"):
        c.append(("Errori hardware (14 giorni)", str(ev["hardware"]), PROBLEMA if ev["hardware"] > 5 else ATTENZIONE,
                  "Windows ha registrato errori hardware (WHEA): spesso overclock/XMP instabili, RAM o CPU."))
    if ev.get("critici") is not None:
        n = ev["critici"]
        esito = OK if n < 30 else ATTENZIONE
        c.append(("Errori di sistema (14 giorni)", str(n), esito,
                  "Normale." if esito == OK else "Molti errori: se noti blocchi o crash, controlla il Visualizzatore eventi."))

    ore = ore_acceso(d)
    if ore is not None:
        esito = OK if ore < 168 else ATTENZIONE
        c.append(("Acceso da", f"{ore / 24:.1f} giorni" if ore >= 24 else f"{ore:.0f} ore", esito,
                  "Normale." if esito == OK else
                  "Non viene riavviato da più di una settimana (l'avvio rapido non conta): riavvialo."))

    n_avvio = len(d.get("avvio", []))
    esito = OK if n_avvio <= 8 else ATTENZIONE
    c.append(("Programmi all'avvio", str(n_avvio), esito,
              "Normale." if esito == OK else "Molti programmi partono con Windows: disattiva quelli inutili."))

    tmp = d.get("temporanei") or 0
    esito = OK if tmp < 2 * 1024**3 else ATTENZIONE
    c.append(("File temporanei", gb(tmp), esito, "Pochi." if esito == OK else "Puoi liberare spazio con «Pulisci temporanei»."))

    nv = d.get("nvidia") or {}
    if nv.get("temp") is not None:
        esito = OK if nv["temp"] < 80 else ATTENZIONE if nv["temp"] < 88 else PROBLEMA
        c.append(("Temperatura scheda video", f"{nv['temp']} °C (uso {nv.get('uso', '?')}%)", esito,
                  "Normale." if esito == OK else "Scheda video calda: pulisci le ventole e controlla il flusso d'aria."))
    for g in d.get("gpu", []):
        data = _data(g.get("data"))
        if data and "Microsoft" not in (g.get("nome") or ""):
            giorni = (oggi - data).days
            esito = OK if giorni <= 365 else ATTENZIONE
            c.append((f"Driver {g.get('nome', 'scheda video')}", f"del {data:%d/%m/%Y}", esito,
                      "Recente." if esito == OK else "Driver vecchio: aggiornalo dal sito del produttore (NVIDIA/AMD)."))

    # il nome del piano è tra parentesi alla fine: "... GUID ...  (Bilanciato)"
    energia = (d.get("energia") or "").strip()
    piano = energia[energia.rfind("(") + 1:energia.rfind(")")].lower() if "(" in energia else ""
    if piano in ("risparmio energia", "risparmio di energia", "power saver"):
        c.append(("Piano energetico", "Risparmio energia", ATTENZIONE,
                  "Per giocare usa «Prestazioni elevate» o «Bilanciato»."))

    if d.get("ping"):
        p = d["ping"]
        esito = OK if p < 40 else ATTENZIONE
        c.append(("Ping internet", f"{p} ms", esito, "Buono." if esito == OK else "Latenza alta: prova il cavo di rete o riavvia il modem."))

    voto = 100
    for _, _, esito, _ in c:
        voto -= 4 if esito == ATTENZIONE else 15 if esito == PROBLEMA else 0
    return max(0, voto), c
