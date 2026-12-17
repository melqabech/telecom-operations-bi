"""Règles d'alerte : chaque règle compare un KPI à un seuil de config/reporting.yaml et propose une action."""
from __future__ import annotations

import pandas as pd

LEVELS = {"critique": 0, "à surveiller": 1}


def _a(niveau, indicateur, perimetre, valeur, seuil, action, responsable):
    return dict(niveau=niveau, indicateur=indicateur, perimetre=perimetre, valeur=valeur, seuil=seuil,
                action=action, responsable=responsable)


def evaluate(res: dict, prev: dict | None, th: dict) -> pd.DataFrame:
    k, out = res["kpi"], []
    n_min = th["min_due_for_rate"]
    pct = lambda v: f"{v:.0%}".replace("%", " %")

    if k["due"] >= n_min and k["sla_rate"] < th["sla_target"]:
        out.append(_a("à surveiller", "SLA global", "Toutes régions", pct(k["sla_rate"]), pct(th["sla_target"]),
                      "Revoir la priorisation du backlog en revue hebdomadaire", "Direction des opérations"))
    p1_due = res["priorities"].set_index("priority").loc["P1", "due"]
    if p1_due >= 5 and k["sla_p1"] < th["sla_p1_warning"]:
        out.append(_a("critique", "SLA des P1", "Toutes régions", pct(k["sla_p1"]), pct(th["sla_p1_warning"]),
                      "Vérifier la couverture hors heures ouvrées (astreinte week-end)", "Direction des opérations"))
    for r in res["regions"].itertuples():
        if r.due >= n_min and r.sla_rate < th["sla_region_warning"]:
            lvl = "critique" if r.sla_rate < th["sla_region_critical"] else "à surveiller"
            out.append(_a(lvl, "SLA régional", r.region, pct(r.sla_rate), pct(th["sla_region_warning"]),
                          "Demander un renfort de compétence ou réaffecter les interventions échues",
                          "Responsable régional"))
        if r.backlog_per_tech > th["backlog_per_tech_warning"]:
            out.append(_a("à surveiller", "Charge par technicien", r.region, f"{r.backlog_per_tech:.1f}".replace(".", ","),
                          f"{th['backlog_per_tech_warning']:.1f}".replace(".", ","),
                          "Déclencher un renfort inter-régions avant 72 h d'attente", "Planification"))
        if pd.notna(r.utilisation) and r.utilisation > th["utilisation_high"]:
            out.append(_a("à surveiller", "Utilisation des techniciens", r.region, pct(r.utilisation),
                          pct(th["utilisation_high"]), "Risque de saturation : lisser la charge planifiée",
                          "Responsable régional"))
    if k["overdue_end"] >= th["overdue_backlog_warning"]:
        grow = prev and prev["overdue_end"] and (k["overdue_end"] / prev["overdue_end"] - 1) > th["overdue_growth_warning"]
        out.append(_a("critique" if grow else "à surveiller", "Backlog en retard", "Toutes régions",
                      str(k["overdue_end"]), str(th["overdue_backlog_warning"]),
                      "Traiter en priorité la liste d'action jointe (onglet « À traiter »)", "Planification"))
    if k["aged_14_end"] > 0:
        out.append(_a("à surveiller", f"Ouvertes depuis plus de {th['aged_days']} j", "Toutes régions",
                      str(k["aged_14_end"]), "0", "Analyser le blocage (matériel, accès site, compétence)",
                      "Planification"))
    if k["closed"] >= 20 and k["rework_rate"] > th["rework_warning"]:
        out.append(_a("à surveiller", "Taux de reprise", "Toutes régions", pct(k["rework_rate"]),
                      pct(th["rework_warning"]), "Contrôle de recette avant clôture, binômes junior / senior",
                      "Chefs d'équipe"))
    if pd.notna(k["utilisation"]) and k["utilisation"] < th["utilisation_low"]:
        out.append(_a("à surveiller", "Sous-utilisation", "Toutes régions", pct(k["utilisation"]),
                      pct(th["utilisation_low"]), "Avancer des travaux planifiés (préventif)", "Planification"))
    df = pd.DataFrame(out, columns=["niveau", "indicateur", "perimetre", "valeur", "seuil", "action", "responsable"])
    return df.sort_values("niveau", key=lambda s: s.map(LEVELS), kind="stable").reset_index(drop=True)
