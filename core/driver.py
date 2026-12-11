"""Driver: scheda video, driver vecchi dei componenti principali e dispositivi con problemi."""

import datetime
import json
import subprocess

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

SCRIPT = r"""
$ErrorActionPreference='SilentlyContinue'
$video = Get-CimInstance Win32_VideoController | % { [pscustomobject]@{
  nome=$_.Name; versione=$_.DriverVersion; data=$(if($_.DriverDate){$_.DriverDate.ToString('yyyy-MM-dd')}else{''}) } }
$driver = Get-CimInstance Win32_PnPSignedDriver | ? { $_.DeviceClass -in 'DISPLAY','NET','MEDIA','BLUETOOTH' -and $_.DriverProviderName -and $_.DriverProviderName -notmatch 'Microsoft' -and $_.DeviceName } | % {
  [pscustomobject]@{ nome=$_.DeviceName; classe=$_.DeviceClass; produttore=$_.DriverProviderName; versione=$_.DriverVersion;
                     data=$(if($_.DriverDate){$_.DriverDate.ToString('yyyy-MM-dd')}else{''}) } }
$problemi = Get-CimInstance Win32_PnPEntity | ? { $_.ConfigManagerErrorCode -ne 0 -and $_.ConfigManagerErrorCode -ne 22 -and $_.ConfigManagerErrorCode -ne 45 } | % {
  [pscustomobject]@{ nome=$(if($_.Name){$_.Name}else{$_.DeviceID}); codice=$_.ConfigManagerErrorCode; classe=$_.PNPClass } }
ConvertTo-Json -Compress -Depth 4 -InputObject ([pscustomobject]@{ video=@($video); driver=@($driver); problemi=@($problemi) })
"""

CODICI = {
    1: "non configurato correttamente", 3: "driver danneggiato o memoria insufficiente", 10: "non si avvia",
    12: "risorse in conflitto", 14: "serve riavviare il PC", 18: "driver da reinstallare",
    19: "configurazione danneggiata nel registro", 21: "Windows lo sta rimuovendo", 24: "non presente o non funzionante",
    28: "driver non installato", 31: "driver non caricato", 39: "driver mancante o danneggiato",
    43: "il dispositivo ha segnalato un errore", 48: "driver bloccato perché incompatibile", 52: "firma del driver non valida",
}

PAGINE = [("nvidia", "NVIDIA", "https://www.nvidia.com/it-it/drivers/"),
          ("geforce", "NVIDIA", "https://www.nvidia.com/it-it/drivers/"),
          ("radeon", "AMD", "https://www.amd.com/it/support/download/drivers.html"),
          ("amd", "AMD", "https://www.amd.com/it/support/download/drivers.html"),
          ("intel", "Intel", "https://www.intel.it/content/www/it/it/support/detect.html"),
          ("realtek", "Realtek", "https://www.realtek.com/Download/Overview")]


def pagina_download(nome):
    n = (nome or "").lower()
    return next(((marca, url) for chiave, marca, url in PAGINE if chiave in n), (None, None))


def eta_mesi(data, oggi=None):
    try:
        d = datetime.date.fromisoformat(data)
    except (TypeError, ValueError):
        return None
    oggi = oggi or datetime.date.today()
    return (oggi.year - d.year) * 12 + oggi.month - d.month


def leggi():
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", SCRIPT],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
                       creationflags=NO_WINDOW)
    dati = json.loads(r.stdout.strip() or "{}")
    for chiave in ("video", "driver", "problemi"):
        v = dati.get(chiave) or []
        dati[chiave] = v if isinstance(v, list) else [v]
    return analizza(dati)


def analizza(dati, oggi=None):
    """Aggiunge età, link di download e una spiegazione dei codici di errore."""
    for v in dati["video"] + dati["driver"]:
        v["mesi"] = eta_mesi(v.get("data"), oggi)
        v["marca"], v["url"] = pagina_download(v.get("nome", "") + " " + v.get("produttore", ""))
    for p in dati["problemi"]:
        p["spiegazione"] = CODICI.get(p.get("codice"), f"errore {p.get('codice')}")
    # stesso driver per più dispositivi (es. più schede di rete virtuali): ne tengo uno
    visti, unici = set(), []
    for d in sorted(dati["driver"], key=lambda d: -(d["mesi"] or 0)):
        k = (d["nome"], d.get("versione"))
        if k not in visti:
            visti.add(k)
            unici.append(d)
    dati["driver"] = unici
    dati["video"] = [v for v in dati["video"] if "microsoft" not in (v.get("nome") or "").lower()
                     and "parsec" not in (v.get("nome") or "").lower()]
    return dati
