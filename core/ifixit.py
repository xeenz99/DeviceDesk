"""Guide di riparazione di iFixit (gratuite) per il modello collegato."""

import json
import urllib.parse
import urllib.request

API = "https://www.ifixit.com/api/2.0/search/{q}?filter=guide&limit=30"
SITO = "https://www.ifixit.com/Search?query={q}"


def url_ricerca(modello):
    return SITO.format(q=urllib.parse.quote(modello))


def cerca_guide(modello, timeout=15):
    """[{titolo, url, difficolta, tempo}] oppure [] se non risponde."""
    q = urllib.parse.quote(modello.strip())
    req = urllib.request.Request(API.format(q=q), headers={"User-Agent": "DeviceDesk"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        dati = json.loads(r.read().decode("utf-8", "replace"))
    out = []
    for g in dati.get("results", []):
        if g.get("dataType", "guide") != "guide" or not g.get("url"):
            continue
        out.append({"titolo": g.get("title", ""), "url": g["url"], "difficolta": g.get("difficulty", ""),
                    "tempo": g.get("time_required", "")})
    return out
