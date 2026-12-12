"""Report stampabili per il laboratorio: scheda di riparazione con test prima/dopo, controllo dell'usato,
certificato di cancellazione dati, report del PC.

Scrivo una pagina HTML chiara (pensata per la stampa) e la trasformo in PDF con Microsoft Edge,
che c'è su ogni Windows. Se Edge manca resta l'HTML, che si può stampare in PDF dal browser.
"""

import base64
import datetime as dt
import html
import io
import os
import shutil
import subprocess

from core import impostazioni, test_tel

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
COLORI = {"ok": "#11865b", "ko": "#c62f35", "nt": "#8a91a2", "OK": "#11865b", "ATTENZIONE": "#b86a0c",
          "PROBLEMA": "#c62f35"}

STILE = """
@page{size:A4;margin:14mm}
body{font:12.5px 'Segoe UI',system-ui,sans-serif;color:#1b1f27;margin:0}
h1{font-size:21px;margin:0}h2{font-size:14px;margin:18px 0 6px;padding-bottom:4px;border-bottom:2px solid #e3e6ec}
.top{display:flex;justify-content:space-between;gap:20px;align-items:flex-start}
.lab{white-space:pre-line;color:#4a5160;text-align:right;font-size:12px}
.dim{color:#6a7181}.num{font-size:15px;font-weight:700;color:#4b5cf0}
table{border-collapse:collapse;width:100%}td,th{padding:5px 7px;border-bottom:1px solid #e3e6ec;text-align:left;vertical-align:top}
th{font-size:11px;text-transform:uppercase;color:#6a7181;letter-spacing:.03em}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:4px 24px}.grid div b{display:inline-block;min-width:120px;color:#4a5160;font-weight:600}
.esito{font-weight:700}.box{border:1px solid #e3e6ec;border-radius:8px;padding:8px 10px;white-space:pre-wrap}
.foto{display:flex;flex-wrap:wrap;gap:8px}.foto img{height:120px;border-radius:6px;border:1px solid #e3e6ec}
.firme{display:flex;gap:40px;margin-top:34px}.firme div{flex:1;border-top:1px solid #1b1f27;padding-top:4px;color:#4a5160}
.piede{margin-top:22px;font-size:10.5px;color:#6a7181}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px}
"""


def e(x):
    return html.escape(str(x if x is not None else ""))


def intestazione_lab():
    return impostazioni.carica().get("laboratorio", "").strip()


def _pagina(titolo, corpo):
    lab = intestazione_lab()
    return (f"<!DOCTYPE html><html lang='it'><meta charset='utf-8'><title>{e(titolo)}</title><style>{STILE}</style>"
            f"<body><div class='top'><div><h1>{e(titolo)}</h1><div class='dim'>{dt.datetime.now():%d/%m/%Y %H:%M}"
            f"</div></div><div class='lab'>{e(lab)}</div></div>{corpo}"
            "<div class='piede'>Documento creato con DeviceDesk.</div></body></html>")


def _miniatura_b64(percorso, lato=360):
    try:
        from PIL import Image, ImageOps
        with Image.open(percorso) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((lato, lato))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=80)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception:
        return None


def _griglia(coppie):
    return "<div class='grid'>" + "".join(f"<div><b>{e(k)}</b> {e(v)}</div>" for k, v in coppie if v not in (None, "")) \
        + "</div>"


def _tabella_test(prima, dopo):
    righe = []
    for k, nome, *_ in test_tel.TEST:
        p, d = (prima or {}).get(k, {}), (dopo or {}).get(k, {})
        if p.get("esito", "nt") == "nt" and d.get("esito", "nt") == "nt" and not p.get("nota") and not d.get("nota"):
            continue

        def cella(r):
            es = r.get("esito", "nt")
            nota = f"<div class='dim'>{e(r['nota'])}</div>" if r.get("nota") else ""
            return f"<td><span class='esito' style='color:{COLORI[es]}'>{test_tel.NOMI_ESITO[es]}</span>{nota}</td>"
        righe.append(f"<tr><td>{e(nome)}</td>{cella(p)}{cella(d)}</tr>")
    if not righe:
        return "<p class='dim'>Nessun test eseguito.</p>"
    return "<table><tr><th>Test</th><th>All'arrivo</th><th>Alla consegna</th></tr>" + "".join(righe) + "</table>"


def scheda_html(s, cartella_scheda):
    d, c = s["dispositivo"], s["cliente"]
    ingresso = s.get("ingresso", "")
    try:
        ingresso = dt.datetime.fromisoformat(ingresso).strftime("%d/%m/%Y %H:%M")
    except ValueError:
        pass
    corpo = [f"<p class='num'>Scheda n. {e(s['numero'])} · {e(s.get('stato', ''))}</p>",
             "<h2>Cliente</h2>", _griglia([("Nome", c.get("nome")), ("Telefono", c.get("telefono")),
                                          ("Email", c.get("email")), ("Ingresso", ingresso)]),
             "<h2>Dispositivo</h2>",
             _griglia([("Modello", f"{d.get('marca', '')} {d.get('modello', '')}".strip()), ("Codice", d.get("codice_modello")),
                       ("IMEI", d.get("imei")), ("Seriale", d.get("seriale")), ("Sistema", d.get("sistema")),
                       ("Colore", d.get("colore")),
                       ("Batteria", f"{d['batteria_pct']}%" if d.get("batteria_pct") else ""),
                       ("Cicli batteria", d.get("cicli")), ("Accessori", s.get("accessori"))]),
             "<h2>Difetto dichiarato</h2>", f"<div class='box'>{e(s.get('difetto')) or '—'}</div>"]
    if s.get("estetica") or s.get("foto"):
        corpo.append("<h2>Stato all'arrivo</h2>")
        if s.get("estetica"):
            corpo.append(f"<div class='box'>{e(s['estetica'])}</div>")
        imgs = [_miniatura_b64(os.path.join(cartella_scheda, "foto", n)) for n in s.get("foto", [])]
        if any(imgs):
            corpo.append("<div class='foto' style='margin-top:8px'>" + "".join(f"<img src='{i}'>" for i in imgs if i)
                         + "</div>")
    corpo += ["<h2>Test di funzionamento</h2>", _tabella_test(s.get("test_prima"), s.get("test_dopo"))]
    if s.get("lavori"):
        corpo += ["<h2>Lavori eseguiti</h2>", f"<div class='box'>{e(s['lavori'])}</div>"]
    soldi = [("Preventivo", f"€ {s['preventivo']}" if s.get("preventivo") else ""),
             ("Acconto", f"€ {s['acconto']}" if s.get("acconto") else "")]
    if any(v for _, v in soldi):
        corpo += ["<h2>Importi</h2>", _griglia(soldi)]
    corpo.append("<div class='firme'><div>Firma del cliente</div><div>Firma del tecnico</div></div>")
    return _pagina(f"Scheda di riparazione — {d.get('marca', '')} {d.get('modello', '')}".strip(" —"), "".join(corpo))


def _righe_controlli(controlli):
    return "<table>" + "".join(
        f"<tr><td style='width:34%'><span class='dot' style='background:{COLORI.get(es, '#8a91a2')}'></span>"
        f"<b>{e(t)}</b></td><td><b>{e(v)}</b><div class='dim'>{e(cons)}</div></td></tr>"
        for t, v, es, cons in controlli) + "</table>"


def usato_html(disp, controlli, diagnosi_tel=None, note=None):
    b = (diagnosi_tel or {}).get("batteria") or {}
    corpo = ["<h2>Dispositivo</h2>",
             _griglia([("Modello", f"{disp.get('marca', '')} {disp.get('modello', '')}".strip()),
                       ("Sistema", disp.get("sistema")), ("IMEI", disp.get("imei")), ("Seriale", disp.get("seriale")),
                       ("Batteria", f"{b['capacita_pct']}% della capacità originale" if b.get("capacita_pct") else ""),
                       ("Cicli batteria", b.get("cicli")),
                       ("Spazio", (diagnosi_tel or {}).get("spazio_testo"))]),
             "<h2>Controlli</h2>", _righe_controlli(controlli)]
    if note:
        corpo += ["<h2>Note</h2>", "<ul>" + "".join(f"<li>{e(n)}</li>" for n in note) + "</ul>"]
    return _pagina(f"Controllo dispositivo usato — {disp.get('modello', '')}", "".join(corpo))


def certificato_html(disp, controlli, tecnico, metodo, passi):
    corpo = [f"<p>Si certifica che i dati del dispositivo sotto indicato sono stati cancellati con il metodo "
             f"<b>{e(metodo)}</b>.</p>", "<h2>Dispositivo</h2>",
             _griglia([("Modello", f"{disp.get('marca', '')} {disp.get('modello', '')}".strip()),
                       ("IMEI", disp.get("imei")), ("Seriale", disp.get("seriale")), ("Sistema", disp.get("sistema"))]),
             "<h2>Verifiche prima della cancellazione</h2>", _righe_controlli(controlli),
             "<h2>Procedura eseguita</h2>", "<ol>" + "".join(f"<li>{e(p)}</li>" for p in passi) + "</ol>",
             f"<p>Data: <b>{dt.datetime.now():%d/%m/%Y %H:%M}</b> · Tecnico: <b>{e(tecnico) or '—'}</b></p>",
             "<p class='dim'>La memoria di questo dispositivo è cifrata: il ripristino di fabbrica distrugge le chiavi di "
             "cifratura, per cui i dati precedenti non sono più leggibili né recuperabili.</p>",
             "<div class='firme'><div>Firma del tecnico</div><div>Firma per ricevuta</div></div>"]
    return _pagina("Certificato di cancellazione dati", "".join(corpo))


def pc_html(info, risultati, controlli):
    corpo = ["<h2>Computer</h2>", _griglia(info), "<h2>Prove sotto sforzo</h2>",
             "<table>" + "".join(f"<tr><td><b>{e(k)}</b></td><td>{e(v)}</td></tr>" for k, v in risultati) + "</table>",
             "<h2>Giudizio</h2>", _righe_controlli(controlli)]
    return _pagina("Report del computer", "".join(corpo))


# --------------------------------------------------------------------------- PDF
def percorso_edge():
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if base:
            for rel in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
                p = os.path.join(base, rel)
                if os.path.exists(p):
                    return p
    return shutil.which("msedge") or shutil.which("chrome")


def salva(pagina, cartella, nome):
    """Salva la pagina come PDF (se possibile) e HTML. Restituisce il percorso del PDF o, in mancanza, dell'HTML."""
    cartella = os.path.abspath(cartella)
    os.makedirs(cartella, exist_ok=True)
    nome = "".join(ch if ch.isalnum() or ch in "._- " else "_" for ch in nome).strip() or "report"
    p_html = os.path.join(cartella, nome + ".html")
    with open(p_html, "w", encoding="utf-8") as f:
        f.write(pagina)
    edge = percorso_edge()
    if not edge:
        return p_html
    p_pdf = os.path.join(cartella, nome + ".pdf")
    profilo = os.path.join(os.environ.get("TEMP", cartella), "devicedesk_pdf")
    try:
        subprocess.run([edge, "--headless", "--disable-gpu", "--no-first-run", f"--user-data-dir={profilo}",
                        "--no-pdf-header-footer", f"--print-to-pdf={p_pdf}", "file:///" + p_html.replace("\\", "/")],
                       capture_output=True, timeout=90, creationflags=NO_WINDOW)
    except Exception:
        return p_html
    return p_pdf if os.path.exists(p_pdf) and os.path.getsize(p_pdf) > 500 else p_html
