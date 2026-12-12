"""Valuta i dati letti dal telefono: controlli, voto complessivo, consigli e report."""

import datetime as dt
import html
import os

OK, ATTENZIONE, PROBLEMA = "ok", "attenzione", "problema"


def gb(n):
    if n is None:
        return "–"
    if n >= 1024**3:
        return f"{n / 1024**3:.1f} GB"
    return f"{n / 1024**2:.0f} MB" if n >= 1024**2 else f"{max(1, round(n / 1024))} KB"


def valuta(d):
    """Restituisce (voto 0-100, lista di controlli). Ogni controllo: titolo, valore, esito, consiglio."""
    c = []
    b = d.get("batteria", {})

    if b.get("capacita_pct"):
        p = b["capacita_pct"]
        esito = OK if p >= 85 else ATTENZIONE if p >= 80 else PROBLEMA
        cons = {OK: "Batteria in buona salute.",
                ATTENZIONE: "La batteria ha perso un po' di capacità: evita di tenerla sempre al 100%.",
                PROBLEMA: "Batteria consumata: valuta la sostituzione in un centro assistenza."}[esito]
        c.append(("Salute batteria", f"{p}% della capacità originale", esito, cons))
    else:
        c.append(("Salute batteria", f"stato: {b.get('stato_salute', 'non disponibile')}",
                  OK if b.get("stato_salute") in ("buona", None) else ATTENZIONE,
                  "Questo telefono non comunica la capacità residua precisa."))

    if b.get("cicli") is not None:
        n = b["cicli"]
        esito = OK if n < 500 else ATTENZIONE if n < 800 else PROBLEMA
        c.append(("Cicli di ricarica", str(n), esito,
                  "Normale." if esito == OK else "Molti cicli: la batteria inizierà a calare più in fretta."))

    if b.get("temperatura"):
        t = b["temperatura"]
        esito = OK if t < 37 else ATTENZIONE if t < 42 else PROBLEMA
        c.append(("Temperatura batteria", f"{t:.1f} °C", esito,
                  "Normale." if esito == OK else "Batteria calda: evita di usarlo mentre carica e togli la cover."))

    sp = d.get("spazio")
    if sp and sp[0]:
        tot, usato, libero = sp
        pct = libero / tot * 100
        esito = OK if pct >= 20 else ATTENZIONE if pct >= 10 else PROBLEMA
        c.append(("Memoria libera", f"{gb(libero)} libere su {gb(tot)} ({pct:.0f}%)", esito,
                  "Spazio sufficiente." if esito == OK else
                  "Poco spazio: sposta foto e video sul PC con 'Importa' e riordinali."))

    ram_tot, ram_lib = d.get("ram", (None, None))
    if ram_tot and ram_lib:
        pct = ram_lib / ram_tot * 100
        esito = OK if pct >= 15 else ATTENZIONE
        c.append(("RAM disponibile", f"{gb(ram_lib)} su {gb(ram_tot)}", esito,
                  "Normale." if esito == OK else "Molte app aperte: un riavvio libera memoria."))

    patch = d.get("patch_sicurezza")
    if patch:
        try:
            giorni = (dt.date.today() - dt.date.fromisoformat(patch)).days
            esito = OK if giorni <= 120 else ATTENZIONE if giorni <= 365 else PROBLEMA
            c.append(("Aggiornamento sicurezza", f"{dt.date.fromisoformat(patch):%d/%m/%Y}", esito,
                      "Aggiornato." if esito == OK else
                      "Controlla gli aggiornamenti in Impostazioni > Aggiornamento software."))
        except ValueError:
            pass

    ore = d.get("acceso_da_ore")
    if ore:
        esito = OK if ore < 168 else ATTENZIONE
        c.append(("Acceso da", f"{ore / 24:.1f} giorni" if ore >= 24 else f"{ore:.0f} ore", esito,
                  "Normale." if esito == OK else "Acceso da più di una settimana: riavvialo ogni tanto."))

    temps = d.get("temperature") or {}
    if temps:
        nome, t = max(temps.items(), key=lambda x: x[1])
        esito = OK if t < 42 else ATTENZIONE if t < 48 else PROBLEMA
        c.append(("Temperatura massima", f"{t:.0f} °C ({nome})", esito,
                  "Normale." if esito == OK else "Temperatura alta: chiudi le app pesanti e lascialo raffreddare."))

    voto = 100
    for _, _, esito, _ in c:
        voto -= 12 if esito == ATTENZIONE else 30 if esito == PROBLEMA else 0
    return max(0, voto), c


def report_html(d, cartella):
    voto, controlli = valuta(d)
    col = {OK: "#3ddc97", ATTENZIONE: "#ffb347", PROBLEMA: "#ff6b6b"}
    righe = "".join(
        f"<div class='c'><span class='dot' style='background:{col[e]}'></span><div><b>{html.escape(t)}</b>"
        f"<div class='v'>{html.escape(v)}</div><div class='s'>{html.escape(cons)}</div></div></div>"
        for t, v, e, cons in controlli)
    cat = "".join(f"<tr><td>{html.escape(k)}</td><td>{gb(v)}</td></tr>"
                  for k, v in sorted(d.get("spazio_categorie", {}).items(), key=lambda x: -x[1]))
    app = "".join(f"<tr><td>{html.escape(a['nome'])}</td><td>{gb(a['totale'])}</td><td>{gb(a['cache'])}</td></tr>"
                  for a in d.get("app_pesanti", []))
    vc = "#3ddc97" if voto >= 75 else "#ffb347" if voto >= 50 else "#ff6b6b"
    pagina = f"""<!DOCTYPE html><html lang="it"><meta charset="utf-8"><title>Diagnosi {html.escape(d['modello'])}</title>
<style>body{{font:15px system-ui,Segoe UI,sans-serif;background:#0d0f14;color:#eef0f5;margin:0;padding:32px;max-width:900px}}
.top{{display:flex;gap:24px;align-items:center}}.voto{{width:110px;height:110px;border-radius:24px;border:3px solid {vc};
display:grid;place-items:center;font-size:40px;font-weight:800;color:{vc}}}.dim{{color:#8a91a2}}
.c{{display:flex;gap:14px;background:#181c25;border-radius:12px;padding:14px;margin:8px 0}}
.dot{{width:12px;height:12px;border-radius:50%;margin-top:5px;flex:none}}.v{{margin-top:2px}}.s{{color:#8a91a2;font-size:13px;margin-top:4px}}
table{{border-collapse:collapse;width:100%}}td{{padding:6px 8px;border-bottom:1px solid #2a303c}}</style>
<div class="top"><div class="voto">{voto}</div><div><h1 style="margin:0">{html.escape(d['marca'])} {html.escape(d['modello'])}</h1>
<div class="dim">{html.escape(d['sistema'])} {html.escape(d.get('interfaccia', ''))} · diagnosi del {dt.datetime.now():%d/%m/%Y %H:%M}</div></div></div>
<h2>Controlli</h2>{righe}
{"<h2>Cosa occupa la memoria</h2><table>" + cat + "</table>" if cat else ""}
{"<h2>App più pesanti</h2><table><tr><td><b>App</b></td><td><b>Totale</b></td><td><b>Cache</b></td></tr>" + app + "</table>" if app else ""}
</html>"""
    os.makedirs(cartella, exist_ok=True)
    nome = f"Diagnosi_{d['modello'].replace(' ', '_')}_{dt.datetime.now():%Y%m%d_%H%M}.html"
    path = os.path.join(cartella, "".join(ch for ch in nome if ch.isalnum() or ch in "._-"))
    with open(path, "w", encoding="utf-8") as f:
        f.write(pagina)
    return path
