"""Synthèse HTML du reporting : sert de corps d'e-mail (styles en ligne, mise en page par tableaux,
compatible avec les clients de messagerie) et de source pour la version PDF."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pandas as pd
from jinja2 import Environment

TEAL, CLARET, INK, GREY, BAND = "#0d7680", "#990f3d", "#33302e", "#66605c", "#f3ece8"


def fmt(v, kind):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "–"
    if kind == "pct":
        return f"{v:.1%}".replace(".", ",").replace("%", " %")
    if kind == "int":
        return f"{v:,.0f}".replace(",", "\u202f")
    return f"{v:,.1f}".replace(",", "\u202f").replace(".", ",")


def fmt_delta(v, kind):
    if v is None or pd.isna(v) or v == 0:
        return "="
    s = "+" if v > 0 else "−"
    if kind == "pct":
        return f"{s}{abs(v) * 100:.1f} pt".replace(".", ",")
    return s + fmt(abs(v), kind)


TEMPLATE = """<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><title>{{ title }}</title></head>
<body style="margin:0;padding:0;background:#fff6f3;font-family:Segoe UI,Arial,sans-serif;color:{{ INK }}">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#fff6f3"><tr><td align="center">
<table role="presentation" width="680" cellpadding="0" cellspacing="0" style="max-width:680px;background:#ffffff;margin:16px 0">
<tr><td style="padding:22px 26px 8px;border-top:4px solid {{ TEAL }}">
  <div style="font-size:12px;color:{{ TEAL }};font-weight:600;text-transform:uppercase;letter-spacing:.05em">{{ title }}</div>
  <div style="font-size:22px;font-weight:700;margin:4px 0 2px">{{ headline }}</div>
  <div style="font-size:13px;color:{{ GREY }}">{{ period_title }} · données observées au {{ cut }}</div>
</td></tr>
{% if not gate_ok %}<tr><td style="padding:10px 26px"><div style="background:#f6d5dd;border-left:4px solid {{ CLARET }};padding:10px 12px;font-size:13px">
<b>Diffusion bloquée par le contrôle qualité.</b> Ce rapport n'est adressé qu'à l'équipe data. Contrôles en échec :
{{ failed|join(', ') }}.</div></td></tr>{% endif %}
<tr><td style="padding:12px 26px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>
{% for t in tiles %}<td width="25%" style="padding:4px"><div style="background:{{ BAND }};padding:10px">
<div style="font-size:22px;font-weight:700">{{ t.value }}</div>
<div style="font-size:12px;color:{{ GREY }}">{{ t.label }}</div>
<div style="font-size:12px;font-weight:600;color:{{ t.color }}">{{ t.delta }} vs période préc.</div></div></td>{% endfor %}
</tr></table></td></tr>
<tr><td style="padding:8px 26px"><div style="font-size:15px;font-weight:700;color:{{ TEAL }};margin-bottom:6px">Alertes ({{ alerts|length }})</div>
{% if alerts %}<table role="presentation" width="100%" cellpadding="6" cellspacing="0" style="font-size:12.5px;border-collapse:collapse">
<tr style="background:{{ BAND }}"><th align="left">Niveau</th><th align="left">Indicateur</th><th align="left">Périmètre</th><th align="right">Valeur</th><th align="right">Seuil</th><th align="left">Action proposée</th></tr>
{% for a in alerts %}<tr style="border-bottom:1px solid #e6dcd6"><td style="color:{{ CLARET if a.niveau == 'critique' else INK }};font-weight:600">{{ a.niveau }}</td>
<td>{{ a.indicateur }}</td><td>{{ a.perimetre }}</td><td align="right" style="white-space:nowrap">{{ a.valeur }}</td><td align="right" style="white-space:nowrap">{{ a.seuil }}</td><td>{{ a.action }}</td></tr>{% endfor %}
</table>{% else %}<div style="font-size:13px">Aucune alerte : tous les indicateurs sont dans les seuils.</div>{% endif %}
</td></tr>
<tr><td style="padding:12px 26px"><div style="font-size:15px;font-weight:700;color:{{ TEAL }};margin-bottom:6px">Par région</div>
<table role="presentation" width="100%" cellpadding="6" cellspacing="0" style="font-size:12.5px;border-collapse:collapse">
<tr style="background:{{ BAND }}"><th align="left">Région</th><th align="right">Échues</th><th align="right">SLA</th><th align="right">Backlog fin</th><th align="right">Dont en retard</th><th align="right">Backlog / tech.</th></tr>
{% for r in regions %}<tr style="border-bottom:1px solid #e6dcd6"><td>{{ r.region }}</td><td align="right">{{ r.due }}</td>
<td align="right" style="font-weight:600;color:{{ CLARET if r.low else INK }}">{{ r.sla }}</td><td align="right">{{ r.open }}</td><td align="right">{{ r.overdue }}</td><td align="right">{{ r.bpt }}</td></tr>{% endfor %}
</table></td></tr>
<tr><td style="padding:12px 26px 20px;font-size:12px;color:{{ GREY }}">
Le classeur Excel joint détaille les indicateurs, la liste des interventions à traiter, les sites à risque, l'historique et les contrôles qualité.<br>
Rapport produit automatiquement ({{ generator }}) le {{ generated_at }}. Données synthétiques : démonstration de méthode, aucune donnée d'entreprise réelle.
</td></tr></table></td></tr></table></body></html>"""


def render(res, cmp, alerts, checks, meta, th) -> str:
    k = res["kpi"]
    c = cmp.set_index("kpi")
    tiles = []
    for key in ("sla_rate", "open_end", "overdue_end", "avg_resolution_h"):
        r = c.loc[key]
        color = TEAL if r.tendance == "favorable" else CLARET if r.tendance == "défavorable" else GREY
        tiles.append(dict(value=fmt(r.valeur, r.format), label=r.indicateur, delta=fmt_delta(r.variation, r.format),
                          color=color))
    headline = (f"SLA {fmt(k['sla_rate'], 'pct')} · {k['open_end']} interventions ouvertes, dont {k['overdue_end']} en retard")
    regions = [dict(region=r.region, due=r.due, sla=fmt(r.sla_rate, "pct"), open=r.open_end, overdue=r.overdue_end,
                    bpt=fmt(r.backlog_per_tech, "num"),
                    low=pd.notna(r.sla_rate) and r.due >= th["min_due_for_rate"] and r.sla_rate < th["sla_region_warning"])
               for r in res["regions"].itertuples()]
    failed = checks[(checks.statut == "ÉCHEC") & checks.bloquant].controle.tolist()
    return Environment(autoescape=True).from_string(TEMPLATE).render(
        title=meta["title"], headline=headline, period_title=meta["period_title"], cut=meta["cut"],
        gate_ok=meta["gate_ok"], failed=failed, tiles=tiles, alerts=alerts.to_dict("records"), regions=regions,
        generator=meta["generator"], generated_at=meta["generated_at"],
        TEAL=TEAL, CLARET=CLARET, INK=INK, GREY=GREY, BAND=BAND)


def to_pdf(html_path: Path, pdf_path: Path) -> bool:
    """PDF via Chrome / Chromium en mode headless ; ignoré (False) si aucun navigateur n'est installé."""
    browser = next((b for b in ("google-chrome", "chromium", "chromium-browser", "msedge") if shutil.which(b)), None)
    if browser is None:
        return False
    subprocess.run([browser, "--headless=new", "--no-sandbox", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={pdf_path}", html_path.resolve().as_uri()], check=True, capture_output=True)
    return pdf_path.exists()
