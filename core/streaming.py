"""TV e streaming: Jellyfin sul PC per guardare la libreria sulla TV, risveglio del PC dal riposo
quando la TV lo cerca (Wake on LAN) e PC tenuto sveglio mentre si guarda.

Jellyfin è gratuito e open source (jellyfin.org). Sulla TV Samsung (dal 2021) c'è l'app ufficiale nello store.
"""

import ctypes
import json
import os
import secrets
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

from core import impostazioni

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PORTA = 8096
INDIRIZZO = f"http://127.0.0.1:{PORTA}"
CLIENTE = 'MediaBrowser Client="DeviceDesk", Device="PC", DeviceId="devicedesk-pc", Version="1.0"'
RILASCI = "https://api.github.com/repos/jellyfin/jellyfin-server-windows/releases/latest"


# --------------------------------------------------------------------------- utilità
def _ps(script, timeout=60):
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                       creationflags=NO_WINDOW)
    return r.stdout.strip()


def ip_locale():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


def esegui_come_amministratore(script_ps, timeout=900):
    """Esegue uno script PowerShell con i permessi di amministratore (Windows chiede conferma una volta).
    Restituisce il testo che lo script scrive nel file dei risultati."""
    cartella = tempfile.mkdtemp(prefix="dd_admin_")
    file_script = os.path.join(cartella, "script.ps1")
    file_esito = os.path.join(cartella, "esito.txt")
    with open(file_script, "w", encoding="utf-8-sig") as f:
        f.write(f'$ESITO = "{file_esito}"\n' + script_ps)
    comando = (f"$p = Start-Process powershell -Verb RunAs -PassThru -WindowStyle Hidden -ArgumentList "
               f"'-NoProfile','-ExecutionPolicy','Bypass','-File','\"{file_script}\"'; $p.WaitForExit({timeout * 1000})")
    _ps(comando, timeout=timeout + 30)
    try:
        with open(file_esito, encoding="utf-8-sig") as f:
            return f.read()
    except OSError:
        raise RuntimeError("Operazione annullata: serve confermare la richiesta di Windows (amministratore).")


# --------------------------------------------------------------------------- Jellyfin: installazione
def percorso_jellyfin():
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", ""),
                 os.environ.get("LOCALAPPDATA", "")):
        for rel in (r"Jellyfin\Server\jellyfin.exe", r"Jellyfin\jellyfin.exe"):
            p = os.path.join(base, rel)
            if base and os.path.exists(p):
                return p
    return None


def in_esecuzione():
    try:
        with urllib.request.urlopen(INDIRIZZO + "/System/Info/Public", timeout=3) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


REPO = "https://repo.jellyfin.org/files/server/windows/latest-stable/amd64/"


def url_installer():
    """Indirizzo dell'installer ufficiale più recente: dal sito di Jellyfin, oppure dalle release su GitHub."""
    import re
    try:
        req = urllib.request.Request(REPO, headers={"User-Agent": "DeviceDesk"})
        with urllib.request.urlopen(req, timeout=20) as r:
            pagina = r.read().decode("utf-8", "replace")
        trovati = re.findall(r'href="([^"]*jellyfin_[^"/]*windows-x64\.exe)"', pagina)
        if trovati:
            nome = sorted(set(trovati))[-1]
            return urllib.parse.urljoin(REPO, nome), os.path.basename(nome)
    except Exception:
        pass
    req = urllib.request.Request(RILASCI.replace("/latest", "?per_page=10"),
                                 headers={"User-Agent": "DeviceDesk", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        rilasci = json.loads(r.read().decode("utf-8"))
    for ril in rilasci:
        for a in ril.get("assets", []):
            n = a.get("name", "").lower()
            if n.endswith(".exe") and ("x64" in n or "amd64" in n):
                return a["browser_download_url"], ril.get("tag_name", "")
    return None, None


def scarica_installer(log=print):
    """Scarica l'installer; se non si trova, None (si userà winget)."""
    url, versione = url_installer()
    if not url:
        return None
    log(f"Scarico Jellyfin {versione}…")
    p = os.path.join(tempfile.mkdtemp(prefix="dd_jf_"), os.path.basename(urllib.parse.urlparse(url).path))
    req = urllib.request.Request(url, headers={"User-Agent": "DeviceDesk"})
    with urllib.request.urlopen(req, timeout=60) as r, open(p, "wb") as f:
        while True:
            pezzo = r.read(1 << 20)
            if not pezzo:
                break
            f.write(pezzo)
    return p


def script_preparazione(installer=None, scheda=None, cartella_media=None):
    """Script da amministratore: installa Jellyfin, apre il firewall, attiva il risveglio dalla scheda di rete
    e dà a Jellyfin (che gira come servizio, con un account suo) il permesso di LEGGERE la cartella dei film."""
    righe = ["$out = @()"]
    if installer:
        righe += [f'$i = Start-Process "{installer}" -ArgumentList "/S" -PassThru -Wait',
                  '$out += "jellyfin=" + $i.ExitCode']
    elif installer is None and not percorso_jellyfin():   # riserva: winget, l'installatore di Windows
        righe += ['$w = Start-Process winget -ArgumentList "install","--id","Jellyfin.Server","-e","--silent",'
                  '"--accept-package-agreements","--accept-source-agreements" -PassThru -Wait -WindowStyle Hidden',
                  '$out += "winget=" + $w.ExitCode']
    righe += [
        'netsh advfirewall firewall delete rule name="Jellyfin (DeviceDesk)" | Out-Null',
        f'netsh advfirewall firewall add rule name="Jellyfin (DeviceDesk)" dir=in action=allow protocol=TCP '
        f'localport={PORTA} profile=private,domain | Out-Null',
        'netsh advfirewall firewall delete rule name="Jellyfin ricerca (DeviceDesk)" | Out-Null',
        'netsh advfirewall firewall add rule name="Jellyfin ricerca (DeviceDesk)" dir=in action=allow protocol=UDP '
        'localport=7359 profile=private,domain | Out-Null',
        '$out += "firewall=ok"',
        '# la rete di casa deve essere «privata», se no Windows blocca la TV',
        "Get-NetConnectionProfile | Where-Object { $_.NetworkCategory -eq 'Public' } | ForEach-Object { "
        "try { Set-NetConnectionProfile -InterfaceIndex $_.InterfaceIndex -NetworkCategory Private -ErrorAction Stop; "
        '$out += "rete=privata" } catch {} }',
    ]
    if cartella_media:
        righe += [
            f'$c = "{cartella_media}"',
            'New-Item -ItemType Directory -Force -Path (Join-Path $c "Serie TV"),(Join-Path $c "Anime"),'
            '(Join-Path $c "Film") | Out-Null',
            '$s = Get-CimInstance Win32_Service | Where-Object { $_.Name -like "*jellyfin*" } | Select-Object -First 1',
            '$acc = if ($s -and $s.StartName) { $s.StartName } else { "" }',
            '$out += "servizio=" + $acc',
            '# solo lettura (RX), per la cartella e tutto quello che contiene',
            'foreach ($sid in "*S-1-5-18","*S-1-5-19","*S-1-5-20") { icacls "$c" /grant "${sid}:(OI)(CI)RX" /T /C /Q '
            '| Out-Null }',
            'if ($acc -and $acc -notmatch "LocalSystem|LocalService|NetworkService") { icacls "$c" /grant '
            '"${acc}:(OI)(CI)RX" /T /C /Q | Out-Null }',
            '$out += "permessi=ok"',
        ]
    if scheda:
        righe += [
            f'$n = "{scheda}"',
            '# solo il «pacchetto magico» sveglia il PC: con il risveglio da traffico qualsiasi si riaccende da solo',
            'try { Set-NetAdapterPowerManagement -Name $n -WakeOnMagicPacket Enabled -WakeOnPattern Disabled '
            '-ErrorAction Stop; $out += "pm=ok" } catch { $out += "pm=" + $_.Exception.Message }',
            'try { Set-NetAdapterAdvancedProperty -Name $n -RegistryKeyword "*WakeOnMagicPacket" -RegistryValue 1 '
            '-ErrorAction Stop } catch {}',
            'try { Set-NetAdapterAdvancedProperty -Name $n -RegistryKeyword "*WakeOnPattern" -RegistryValue 0 '
            '-ErrorAction Stop } catch {}',
            '$d = (Get-NetAdapter -Name $n).InterfaceDescription',
            'powercfg /deviceenablewake "$d" | Out-Null',
            '$out += "wake=" + ((powercfg /devicequery wake_armed) -contains $d)',
        ]
    righe.append('$out -join "`n" | Out-File -FilePath $ESITO -Encoding utf8')
    return "\n".join(righe)


def avvia_server():
    """Avvia Jellyfin se è installato ma spento (con l'app vicino all'orologio, se c'è)."""
    if in_esecuzione():
        return True
    exe = percorso_jellyfin()
    if not exe:
        return False
    cartella = os.path.dirname(exe)
    tray = None
    for base, _, files in os.walk(cartella):
        for f in files:
            if f.lower() == "jellyfin.windows.tray.exe":
                tray = os.path.join(base, f)
    subprocess.Popen([tray] if tray else [exe], cwd=cartella, creationflags=NO_WINDOW | 0x00000008)  # DETACHED
    for _ in range(60):
        time.sleep(2)
        if in_esecuzione():
            return True
    return False


# --------------------------------------------------------------------------- Jellyfin: API
def _richiesta(metodo, percorso, corpo=None, token=None, timeout=30):
    intest = {"Content-Type": "application/json",
              "Authorization": CLIENTE + (f', Token="{token}"' if token else "")}
    dati = json.dumps(corpo).encode("utf-8") if corpo is not None else None
    req = urllib.request.Request(INDIRIZZO + percorso, data=dati, method=metodo, headers=intest)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            testo = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        dettaglio = exc.read().decode("utf-8", "replace")[:300]
        raise RuntimeError(f"Jellyfin ha risposto {exc.code} a {percorso.split('?')[0]}: {dettaglio}") from exc
    return json.loads(testo) if testo.strip().startswith(("{", "[")) else None


def configurato():
    info = in_esecuzione()
    return bool(info and info.get("StartupWizardCompleted"))


def configura(cartella_media, log=print):
    """Completa la prima configurazione (in italiano), crea l'utente e le librerie Serie TV, Anime e Film.
    Restituisce {utente, password, token}."""
    imp = impostazioni.carica()
    utente = imp.get("jellyfin_utente") or "casa"
    password = imp.get("jellyfin_password") or secrets.token_urlsafe(9)
    info = in_esecuzione() or {}
    if not info.get("StartupWizardCompleted"):
        log("Prima configurazione di Jellyfin (in italiano)…")
        for _ in range(10):   # appena installato il server può non essere ancora pronto
            try:
                _richiesta("GET", "/Startup/User")
                break
            except Exception:
                time.sleep(3)
        try:
            _richiesta("POST", "/Startup/Configuration", {"UICulture": "it", "MetadataCountryCode": "IT",
                                                         "PreferredMetadataLanguage": "it", "ServerName": "PC di casa"})
        except Exception:
            pass
        _richiesta("POST", "/Startup/User", {"Name": utente, "Password": password})
        try:
            _richiesta("POST", "/Startup/RemoteAccess", {"EnableRemoteAccess": True})
        except Exception:
            pass
        _richiesta("POST", "/Startup/Complete")
        impostazioni.imposta("jellyfin_utente", utente)
        impostazioni.imposta("jellyfin_password", password)
    accesso = _richiesta("POST", "/Users/AuthenticateByName", {"Username": utente, "Pw": password})
    token = accesso["AccessToken"]
    impostazioni.imposta("jellyfin_token", token)
    librerie(cartella_media, token, log)
    return {"utente": utente, "password": password, "token": token}


def librerie(cartella_media, token, log=print):
    """Crea (se mancano) le librerie per le cartelle Serie TV, Anime e Film ordinate da DeviceDesk."""
    esistenti = _richiesta("GET", "/Library/VirtualFolders", token=token) or []
    percorsi_usati = {os.path.normcase(p) for v in esistenti for p in v.get("Locations", [])}
    nomi_usati = {v.get("Name") for v in esistenti}
    for nome, sottocartella, tipo in (("Serie TV", "Serie TV", "tvshows"), ("Anime", "Anime", "tvshows"),
                                      ("Film", "Film", "movies")):
        p = os.path.join(cartella_media, sottocartella)
        os.makedirs(p, exist_ok=True)
        if os.path.normcase(p) in percorsi_usati or nome in nomi_usati:
            continue
        log(f"Creo la libreria «{nome}»…")
        opzioni = {"PreferredMetadataLanguage": "it", "MetadataCountryCode": "IT"}
        tentativi = [   # le versioni di Jellyfin vogliono la richiesta in modi un po' diversi
            (urllib.parse.urlencode({"name": nome, "collectionType": tipo, "refreshLibrary": "true"}),
             {"LibraryOptions": {**opzioni, "PathInfos": [{"Path": p}]}}),
            (urllib.parse.urlencode({"name": nome, "collectionType": tipo, "paths": p, "refreshLibrary": "true"}),
             {"LibraryOptions": opzioni}),
            (urllib.parse.urlencode({"name": nome, "collectionType": tipo, "paths": p, "refreshLibrary": "true"}), {}),
        ]
        errori = []
        for q, corpo in tentativi:
            try:
                _richiesta("POST", f"/Library/VirtualFolders?{q}", corpo, token=token)
                break
            except RuntimeError as exc:
                errori.append(str(exc))
        else:
            raise RuntimeError(f"Libreria «{nome}» non creata: {errori[-1]}{registro_jellyfin()}")


def registro_jellyfin(righe=25):
    """Le ultime righe del registro di Jellyfin che parlano di errori (per capire cosa non va)."""
    for base in (os.environ.get("LOCALAPPDATA", ""), os.environ.get("ProgramData", "")):
        for rel in (r"jellyfin\log", r"Jellyfin\Server\log"):
            cartella = os.path.join(base, rel)
            if not os.path.isdir(cartella):
                continue
            files = sorted((os.path.join(cartella, f) for f in os.listdir(cartella)), key=os.path.getmtime)
            if not files:
                continue
            try:
                with open(files[-1], encoding="utf-8", errors="replace") as f:
                    testo = f.readlines()
            except OSError:
                continue
            utili = [r.rstrip() for r in testo if "ERR" in r or "Exception" in r or "VirtualFolder" in r]
            return "\n--- registro Jellyfin ---\n" + "\n".join(utili[-righe:])
    return ""


def aggiorna_librerie():
    token = impostazioni.carica().get("jellyfin_token")
    if token and in_esecuzione():
        try:
            _richiesta("POST", "/Library/Refresh", token=token)
        except Exception:
            pass


def sta_guardando():
    """True se qualcuno sta guardando qualcosa da Jellyfin (anche in pausa)."""
    token = impostazioni.carica().get("jellyfin_token")
    if not token:
        return False
    try:
        sessioni = _richiesta("GET", "/Sessions?activeWithinSeconds=600", token=token, timeout=5) or []
    except Exception:
        return False
    return any(s.get("NowPlayingItem") for s in sessioni)


# --------------------------------------------------------------------------- risveglio e riposo
def scheda_di_rete():
    """La scheda di rete via cavo collegata: {nome, descrizione, mac, velocita, bus, wol_magic, wol_pattern}."""
    script = ("$a = Get-NetAdapter -Physical | Where-Object { $_.Status -eq 'Up' -and $_.MediaType -eq '802.3' } | "
              "Sort-Object -Property LinkSpeed -Descending | Select-Object -First 1; if ($a) { "
              "$p = Get-NetAdapterPowerManagement -Name $a.Name -ErrorAction SilentlyContinue; "
              "$h = Get-NetAdapterHardwareInfo -Name $a.Name -ErrorAction SilentlyContinue; "
              "[pscustomobject]@{nome=$a.Name; descrizione=$a.InterfaceDescription; mac=$a.MacAddress; "
              "velocita=$a.LinkSpeed; bus=$(if ($h) { $h.BusNumber } else { $null }); "
              "pnp=$a.PnPDeviceID; wol_magic=\"$($p.WakeOnMagicPacket)\"; wol_pattern=\"$($p.WakeOnPattern)\"} "
              "| ConvertTo-Json }")
    try:
        out = _ps(script)
        d = json.loads(out) if out else None
    except Exception:
        return None
    if d:
        d["usb"] = str(d.get("pnp", "")).upper().startswith("USB")
        try:
            armati = subprocess.run(["powercfg", "/devicequery", "wake_armed"], capture_output=True, text=True,
                                    encoding="utf-8", errors="replace", creationflags=NO_WINDOW).stdout
            d["sveglia_attiva"] = d.get("descrizione", "") in armati
        except Exception:
            d["sveglia_attiva"] = None
    return d


def script_blocchi_sospensione():
    """Script da amministratore: trova i programmi che impediscono la sospensione (powercfg /requests, per esempio
    Logitech G HUB con la «modalità assenza») e dice a Windows di ignorarli. Il programma continua a funzionare."""
    return "\n".join([
        "$out = @()",
        "$sezione = ''",
        "foreach ($r in (powercfg /requests)) {",
        "  if ($r -match '^([A-Z]+):\\s*$') { $sezione = $Matches[1]; continue }",
        "  if ($sezione -in 'AWAYMODE','SYSTEM' -and $r -match '^\\[PROCESS\\]\\s+(.+)$') {",
        "    $exe = Split-Path $Matches[1] -Leaf",
        "    if ($exe -match 'devicedesk|jellyfin') { continue }",
        "    powercfg /requestsoverride PROCESS $exe AWAYMODE SYSTEM EXECUTION | Out-Null",
        "    $out += \"ignorato=$exe ($sezione)\"",
        "  }",
        "}",
        "if (-not $out) { $out += 'nessuno' }",
        '$out -join "`n" | Out-File -FilePath $ESITO -Encoding utf8',
    ])


def profilo_rete():
    """Tipo della rete a cui è collegato il PC: 'Public', 'Private' o 'DomainAuthenticated' (None se non si sa).
    Con una rete «pubblica» Windows blocca la TV anche se la porta di Jellyfin è aperta."""
    try:
        out = _ps("(Get-NetConnectionProfile | Where-Object { $_.IPv4Connectivity -ne 'Disconnected' } | "
                  "Select-Object -ExpandProperty NetworkCategory) -join ','")
    except Exception:
        return None
    tipi = [t.strip() for t in out.split(",") if t.strip()]
    if not tipi:
        return None
    return "Public" if "Public" in tipi else tipi[0]


def script_rete_privata():
    """Script da amministratore: segna come «privata» la rete di casa (quella usata per uscire su Internet)."""
    return "\n".join([
        "$out = @()",
        "Get-NetConnectionProfile | Where-Object { $_.NetworkCategory -eq 'Public' } | ForEach-Object { "
        "try { Set-NetConnectionProfile -InterfaceIndex $_.InterfaceIndex -NetworkCategory Private -ErrorAction Stop; "
        "$out += \"privata=\" + $_.InterfaceAlias } catch { $out += \"errore=\" + $_.Exception.Message } }",
        '$out -join "`n" | Out-File -FilePath $ESITO -Encoding utf8',
    ])


def stati_riposo():
    """Cosa supporta il PC: 'S3' (riposo classico) e/o 'S0' (Modern Standby)."""
    try:
        out = subprocess.run(["powercfg", "/a"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                             creationflags=NO_WINDOW).stdout
    except Exception:
        return []
    parte = out.split("\n\n")[0] if out else ""
    stati = []
    if "S3" in parte:
        stati.append("S3")
    if "S0" in parte:
        stati.append("S0")
    return stati


def imposta_riposo(minuti):
    """Riposo automatico dopo «minuti» senza uso (0 = mai), con il PC alla corrente."""
    subprocess.run(["powercfg", "/change", "standby-timeout-ac", str(int(minuti))], capture_output=True,
                   creationflags=NO_WINDOW)


ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001


def tieni_sveglio(si):
    """Impedisce il riposo finché si=True (es. mentre si guarda un film dalla TV)."""
    try:
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if si else 0))
    except Exception:
        pass


def secondi_inattivo():
    """Da quanti secondi nessuno tocca mouse o tastiera di questo PC."""
    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
    try:
        li = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
        ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li))
        return (ctypes.windll.kernel32.GetTickCount() - li.dwTime) / 1000
    except Exception:
        return 0


def qualcuno_su_jellyfin(secondi=180):
    """True se un'app Jellyfin (TV, telefono, browser) è aperta e collegata, anche senza guardare niente."""
    token = impostazioni.carica().get("jellyfin_token")
    if not token:
        return False
    try:
        sessioni = _richiesta("GET", f"/Sessions?activeWithinSeconds={secondi}", token=token, timeout=5) or []
    except Exception:
        return False
    return any(x.get("Client") != "DeviceDesk" for x in sessioni)


def sospendi():
    """Mette il PC in sospensione (come Start › Arresta › Sospendi)."""
    try:
        ctypes.windll.powrprof.SetSuspendState(0, 0, 0)
        return True
    except Exception:
        return False


def pacchetto_risveglio(mac, broadcast="255.255.255.255"):
    """Manda il «pacchetto magico» che accende/sveglia un PC (per provare da un altro PC)."""
    m = bytes.fromhex(mac.replace("-", "").replace(":", ""))
    dati = b"\xff" * 6 + m * 16
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.sendto(dati, (broadcast, 9))


# --------------------------------------------------------------------------- Jellyfin: cosa hai guardato
def _id_utente(token):
    """Id dell'utente di DeviceDesk su Jellyfin (lo salvo, così lo chiedo una volta sola)."""
    imp = impostazioni.carica()
    if imp.get("jellyfin_id"):
        return imp["jellyfin_id"]
    try:
        io = _richiesta("GET", "/Users/Me", token=token, timeout=10)
        uid = io.get("Id") if io else None
    except RuntimeError:
        uid = None
    if not uid:
        nome = imp.get("jellyfin_utente") or "casa"
        utenti = _richiesta("GET", "/Users", token=token, timeout=10) or []
        uid = next((u["Id"] for u in utenti if u.get("Name") == nome), utenti[0]["Id"] if utenti else None)
    if uid:
        impostazioni.imposta("jellyfin_id", uid)
    return uid


def _elementi(percorsi, token):
    """Prova gli indirizzi nell'ordine (cambiano tra le versioni di Jellyfin) e restituisce gli elementi."""
    errore = None
    for p in percorsi:
        try:
            r = _richiesta("GET", p, token=token, timeout=20)
        except RuntimeError as exc:
            errore = exc
            continue
        if isinstance(r, dict):
            return r.get("Items") or []
        if isinstance(r, list):
            return r
    if errore:
        raise errore
    return []


def _voce(it):
    """Un elemento di Jellyfin in forma semplice."""
    ud = it.get("UserData") or {}
    durata = it.get("RunTimeTicks") or 0
    posizione = ud.get("PlaybackPositionTicks") or 0
    return {"tipo": "episodio" if it.get("Type") == "Episode" else "film" if it.get("Type") == "Movie" else it.get("Type"),
            "serie": it.get("SeriesName") or "", "stagione": it.get("ParentIndexNumber"),
            "episodio": it.get("IndexNumber"), "titolo": it.get("Name") or "", "anno": it.get("ProductionYear"),
            "percorso": it.get("Path") or "", "visto": bool(ud.get("Played")),
            "data": (ud.get("LastPlayedDate") or "")[:10],
            "percentuale": round(ud.get("PlayedPercentage") or (100 * posizione / durata if durata else 0)),
            "minuti_restanti": round((durata - posizione) / 600_000_000) if durata else None}


def attivita_jellyfin():
    """Quello che hai guardato con Jellyfin (TV, telefono, browser).
    Restituisce {"visti": [...], "continua": [...], "prossimi": [...]} oppure None se Jellyfin non c'è."""
    token = impostazioni.carica().get("jellyfin_token")
    if not token or not in_esecuzione():
        return None
    uid = _id_utente(token)
    if not uid:
        return None
    campi = "Fields=Path,ProviderIds&EnableUserData=true"
    visti = _elementi([f"/Users/{uid}/Items?IncludeItemTypes=Episode,Movie&Recursive=true&IsPlayed=true&{campi}",
                       f"/Items?userId={uid}&IncludeItemTypes=Episode,Movie&Recursive=true&IsPlayed=true&{campi}"], token)
    try:
        continua = _elementi([f"/Users/{uid}/Items/Resume?MediaTypes=Video&Limit=12&{campi}",
                              f"/UserItems/Resume?userId={uid}&MediaTypes=Video&Limit=12&{campi}"], token)
    except RuntimeError:
        continua = []
    try:
        prossimi = _elementi([f"/Shows/NextUp?userId={uid}&Limit=12&{campi}"], token)
    except RuntimeError:
        prossimi = []
    return {"visti": [_voce(i) for i in visti], "continua": [_voce(i) for i in continua],
            "prossimi": [_voce(i) for i in prossimi]}
