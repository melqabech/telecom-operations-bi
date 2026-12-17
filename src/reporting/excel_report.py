"""Classeur Excel du reporting (xlsxwriter) : mise en forme, mises en forme conditionnelles et graphiques natifs."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

TEAL, CLARET, AMBER, INK, GREY, BAND = "#0D7680", "#990F3D", "#F2A600", "#33302E", "#66605C", "#F3ECE8"
FMT = {"pct": "0.0%", "int": "#,##0", "num": "#,##0.0"}


def _table(ws, wb, df, row, col, formats=None, widths=None, autofilter=False):
    hdr = wb.add_format({"bold": True, "bg_color": BAND, "font_color": INK, "bottom": 1, "text_wrap": True,
                         "valign": "top"})
    for j, c in enumerate(df.columns):
        ws.write(row, col + j, c, hdr)
    for i, rec in enumerate(df.itertuples(index=False), 1):
        for j, v in enumerate(rec):
            name = df.columns[j]
            f = wb.add_format({"num_format": (formats or {}).get(name, "General")}) if formats and name in formats else None
            if isinstance(v, pd.Timestamp):
                ws.write_datetime(row + i, col + j, v.floor("s").to_pydatetime(), wb.add_format({"num_format": "dd/mm/yyyy hh:mm"}))
            elif v is None or (isinstance(v, float) and pd.isna(v)):
                ws.write_blank(row + i, col + j, None)
            else:
                ws.write(row + i, col + j, v, f)
    for j, w in enumerate(widths or []):
        ws.set_column(col + j, col + j, w)
    if autofilter and len(df):
        ws.autofilter(row, col, row + len(df), col + len(df.columns) - 1)
    return row + len(df) + 2


def build(path: Path, res: dict, cmp: pd.DataFrame, alerts: pd.DataFrame, checks: pd.DataFrame,
          history: pd.DataFrame, meta: dict):
    with pd.ExcelWriter(path, engine="xlsxwriter") as xw:
        wb = xw.book
        wb.set_properties({"title": meta["title"], "subject": meta["period_title"],
                           "comments": "Données synthétiques : démonstration de méthode."})
        h1 = wb.add_format({"bold": True, "font_size": 16, "font_color": INK})
        h2 = wb.add_format({"bold": True, "font_size": 12, "font_color": TEAL})
        note = wb.add_format({"italic": True, "font_color": GREY, "text_wrap": True, "valign": "top"})
        ok = wb.add_format({"bold": True, "font_color": "#FFFFFF", "bg_color": TEAL})
        ko = wb.add_format({"bold": True, "font_color": "#FFFFFF", "bg_color": CLARET})
        fav = wb.add_format({"font_color": TEAL, "bold": True})
        dfav = wb.add_format({"font_color": CLARET, "bold": True})

        # ---------------- Synthèse
        ws = wb.add_worksheet("Synthèse")
        ws.hide_gridlines(2)
        ws.write(0, 0, meta["title"], h1)
        ws.write(1, 0, f"Période : {meta['period_title']} · données observées au {meta['cut']}")
        ws.write(2, 0, "Contrôle qualité : " + ("diffusable" if meta["gate_ok"] else "BLOQUÉ, diffusion à l'équipe data seulement"),
                 ok if meta["gate_ok"] else ko)
        ws.write(3, 0, f"{len(alerts)} alerte(s) dont {int((alerts.niveau == 'critique').sum())} critique(s) : voir l'onglet « Alertes ».")
        ws.write(5, 0, "Indicateurs clés", h2)
        hdr = wb.add_format({"bold": True, "bg_color": BAND, "bottom": 1})
        for j, c in enumerate(["Indicateur", "Période", "Période précédente", "Variation", "Tendance"]):
            ws.write(6, j, c, hdr)
        for i, r in enumerate(cmp.itertuples(), 7):
            base = FMT[r.format]
            fmts = {1: wb.add_format({"num_format": base}), 2: wb.add_format({"num_format": base}),
                    3: wb.add_format({"num_format": '+0.0" pt";-0.0" pt";0' if r.format == "pct" else f"+{base};-{base};0"})}
            ws.write(i, 0, r.indicateur)
            for j, v in ((1, r.valeur), (2, r.precedent), (3, r.variation)):
                if v is None or pd.isna(v):
                    ws.write_blank(i, j, None)
                else:
                    scale = 100 if (j == 3 and r.format == "pct") else 1   # variation d'un taux en points
                    ws.write_number(i, j, float(v) * scale, fmts[j])
            ws.write(i, 4, {"favorable": "▲ favorable", "défavorable": "▼ défavorable"}.get(r.tendance, "–"),
                     fav if r.tendance == "favorable" else dfav if r.tendance == "défavorable" else None)
        ws.set_column(0, 0, 38)
        ws.set_column(1, 3, 16)
        ws.set_column(4, 4, 15)
        last = 7 + len(cmp)
        ws.write(last + 1, 0, "Données synthétiques générées pour démontrer la méthode ; elles ne décrivent aucune "
                              "entreprise réelle.", note)

        # ---------------- Alertes
        ws = wb.add_worksheet("Alertes")
        ws.write(0, 0, "Alertes de la période", h1)
        if alerts.empty:
            ws.write(2, 0, "Aucune alerte : tous les indicateurs sont dans les seuils.")
        else:
            end = _table(ws, wb, alerts.rename(columns=str.capitalize).rename(columns={"Perimetre": "Périmètre",
                                                                                      "Action": "Action proposée"}), 2, 0, widths=[13, 28, 26, 10, 10, 60, 24], autofilter=True)
            ws.conditional_format(3, 0, end - 3, 0, {"type": "text", "criteria": "containing", "value": "critique",
                                                     "format": wb.add_format({"bg_color": "#F6D5DD", "font_color": CLARET, "bold": True})})
        ws.freeze_panes(3, 0)

        # ---------------- Régions
        ws = wb.add_worksheet("Régions")
        ws.write(0, 0, "Performance par région", h1)
        reg = res["regions"].rename(columns={
            "region": "Région", "created": "Créées", "closed": "Clôturées", "due": "Échues", "sla_rate": "SLA",
            "sla_p1": "SLA P1", "open_end": "Backlog fin", "overdue_end": "Dont en retard",
            "backlog_per_tech": "Backlog / technicien", "rework_rate": "Reprises", "utilisation": "Utilisation",
            "avg_resolution_h": "Résolution moy. (h)"})
        f = {c: "0.0%" for c in ("SLA", "SLA P1", "Reprises", "Utilisation")}
        f.update({"Backlog / technicien": "0.0", "Résolution moy. (h)": "0.0"})
        end = _table(ws, wb, reg, 2, 0, formats=f, widths=[26] + [12] * 11)
        ws.conditional_format(3, 4, 2 + len(reg), 4, {"type": "3_color_scale", "min_color": "#F6D5DD",
                                                      "mid_color": "#FFF3CF", "max_color": "#D3ECEE"})
        ch = wb.add_chart({"type": "bar"})
        ch.add_series({"name": "SLA", "categories": ["Régions", 3, 0, 2 + len(reg), 0],
                       "values": ["Régions", 3, 4, 2 + len(reg), 4], "fill": {"color": TEAL}, "gap": 80,
                       "data_labels": {"value": True, "num_format": "0%"}})
        ch.set_title({"name": "Taux de respect du SLA par région", "name_font": {"size": 11}})
        ch.set_x_axis({"num_format": "0%", "min": 0, "max": 1, "major_gridlines": {"visible": True, "line": {"color": "#E6DCD6"}}})
        ch.set_legend({"none": True})
        ws.insert_chart(end, 0, ch, {"x_scale": 1.4, "y_scale": 1.0})

        # ---------------- Priorités / activités
        ws = wb.add_worksheet("Priorités et activités")
        ws.write(0, 0, "Par priorité", h1)
        pri = res["priorities"].rename(columns={"priority": "Priorité", "created": "Créées", "due": "Échues",
                                                "sla_rate": "SLA", "open_end": "Backlog fin", "overdue_end": "Dont en retard"})
        end = _table(ws, wb, pri, 2, 0, formats={"SLA": "0.0%"}, widths=[30, 12, 12, 12, 12, 14])
        ws.write(end, 0, "Interventions clôturées par activité", h2)
        act = res["activities"].rename(columns={"activity_name": "Activité", "closed": "Clôturées",
                                                "avg_duration_h": "Durée moy. (h)", "cost_mad": "Coût (MAD)"})
        _table(ws, wb, act, end + 1, 0, formats={"Durée moy. (h)": "0.0", "Coût (MAD)": "#,##0"})

        # ---------------- Sites à risque
        ws = wb.add_worksheet("Sites à risque")
        ws.write(0, 0, "Sites avec le plus d'interventions en retard", h1)
        st = res["sites"].rename(columns={"site_id": "Site", "site_name": "Nom", "region": "Région",
                                          "site_type": "Type", "due": "Échues", "late": "En retard",
                                          "open_end": "Backlog fin", "overdue_end": "Ouvertes en retard",
                                          "sla_rate": "SLA"})
        _table(ws, wb, st, 2, 0, formats={"SLA": "0.0%"}, widths=[8, 10, 26, 22, 9, 10, 11, 16, 9])

        # ---------------- Liste d'action
        ws = wb.add_worksheet("À traiter")
        ws.write(0, 0, "Interventions ouvertes en retard ou depuis plus de 14 jours, à la date d'observation", h1)
        al = res["action_list"].rename(columns={
            "intervention_id": "Intervention", "priority": "Priorité", "region": "Région", "site_name": "Site",
            "activity_name": "Activité", "technician_id": "Technicien", "created_at": "Créée le",
            "sla_deadline": "Échéance", "retard_h": "Retard (h)", "age_days_at_cut": "Âge (j)"})
        if al.empty:
            ws.write(2, 0, "Aucune intervention en retard.")
        else:
            _table(ws, wb, al, 2, 0, formats={"Retard (h)": "0.0", "Âge (j)": "0.0"},
                   widths=[13, 9, 24, 10, 34, 11, 16, 16, 10, 8], autofilter=True)
        ws.freeze_panes(3, 1)

        # ---------------- Équipes
        ws = wb.add_worksheet("Équipes")
        ws.write(0, 0, "Activité des équipes", h1)
        tm = res["teams"].rename(columns={"team": "Équipe", "work_h": "Heures travaillées", "overtime_h": "Heures sup.",
                                          "available_days": "Jours disponibles", "utilisation": "Utilisation"})
        _table(ws, wb, tm, 2, 0, formats={"Heures travaillées": "#,##0.0", "Heures sup.": "0.0", "Utilisation": "0.0%"},
               widths=[22, 16, 12, 16, 12])

        # ---------------- Backlog quotidien
        ws = wb.add_worksheet("Backlog quotidien")
        bd = res["backlog_daily"].rename(columns={"snapshot_date": "Date", "open_interventions": "Ouvertes",
                                                  "overdue_interventions": "Dont en retard"})
        _table(ws, wb, bd, 0, 0, widths=[16, 12, 14])
        if len(bd):
            ch = wb.add_chart({"type": "line"})
            for j, color in ((1, TEAL), (2, CLARET)):
                ch.add_series({"name": ["Backlog quotidien", 0, j], "categories": ["Backlog quotidien", 1, 0, len(bd), 0],
                               "values": ["Backlog quotidien", 1, j, len(bd), j], "line": {"color": color, "width": 2}})
            ch.set_title({"name": "Backlog en fin de journée", "name_font": {"size": 11}})
            ch.set_x_axis({"date_axis": True, "num_format": "dd/mm"})
            ch.set_legend({"position": "bottom"})
            ws.insert_chart(1, 4, ch, {"x_scale": 1.3})

        # ---------------- Historique
        ws = wb.add_worksheet("Historique")
        ws.write(0, 0, "Évolution sur les périodes précédentes", h1)
        hist = history.rename(columns={"period": "Période", "created": "Créées", "closed": "Clôturées",
                                       "sla_rate": "SLA", "sla_p1": "SLA P1", "open_end": "Backlog fin",
                                       "overdue_end": "Dont en retard", "rework_rate": "Reprises",
                                       "utilisation": "Utilisation"})
        _table(ws, wb, hist, 2, 0, formats={c: "0.0%" for c in ("SLA", "SLA P1", "Reprises", "Utilisation")},
               widths=[10, 9, 10, 9, 9, 11, 13, 10, 11])
        if len(hist) > 1:
            ch = wb.add_chart({"type": "line"})
            ch.add_series({"name": "SLA", "categories": ["Historique", 3, 0, 2 + len(hist), 0],
                           "values": ["Historique", 3, 3, 2 + len(hist), 3], "line": {"color": TEAL, "width": 2},
                           "marker": {"type": "circle", "size": 5, "fill": {"color": TEAL}, "border": {"color": TEAL}}})
            ch.add_series({"name": "SLA P1", "categories": ["Historique", 3, 0, 2 + len(hist), 0],
                           "values": ["Historique", 3, 4, 2 + len(hist), 4], "line": {"color": CLARET, "width": 2},
                           "marker": {"type": "circle", "size": 5, "fill": {"color": CLARET}, "border": {"color": CLARET}}})
            ch.set_y_axis({"num_format": "0%", "min": 0, "max": 1})
            ch.set_title({"name": "Taux de respect du SLA", "name_font": {"size": 11}})
            ch.set_legend({"position": "bottom"})
            ws.insert_chart(4 + len(hist), 0, ch, {"x_scale": 1.5})

        # ---------------- Contrôle qualité
        ws = wb.add_worksheet("Contrôle qualité")
        ws.write(0, 0, "Contrôles exécutés avant diffusion", h1)
        end = _table(ws, wb, checks.rename(columns={"controle": "Contrôle", "statut": "Statut", "bloquant": "Bloquant",
                                                    "detail": "Détail"}), 2, 0, widths=[36, 16, 10, 70])
        ws.conditional_format(3, 1, end - 3, 1, {"type": "text", "criteria": "containing", "value": "ÉCHEC",
                                                 "format": wb.add_format({"bg_color": "#F6D5DD", "bold": True})})
        ws.write(end, 0, f"Source : {meta['source']} · généré le {meta['generated_at']} · {meta['generator']}", note)
