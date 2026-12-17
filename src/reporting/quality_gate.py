"""Contrôle qualité avant diffusion : un rapport n'est envoyé aux métiers que si les données sont fiables.

Si un contrôle bloquant échoue, le rapport est quand même produit (pour diagnostic) mais il n'est
adressé qu'à l'équipe data, avec la liste des contrôles en échec.
"""
from __future__ import annotations

import pandas as pd

from .data_access import Dataset
from .periods import Period


def run(ds: Dataset, p: Period, cfg: dict, previous_rows: int | None = None) -> pd.DataFrame:
    f, qg = ds.interventions, cfg["quality_gate"]
    checks = []

    def add(name, ok, detail, blocking=True):
        checks.append(dict(controle=name, statut="OK" if ok else ("ÉCHEC" if blocking else "AVERTISSEMENT"),
                           bloquant=blocking, detail=detail))

    last = f.created_at.max()
    stale = (p.end - last.normalize()).days
    add("Fraîcheur des données", stale <= qg["max_staleness_days"],
        f"dernière création le {last:%d/%m/%Y %H:%M} ({max(stale, 0)} j avant la fin de période)")
    add("Identifiants uniques", f.intervention_id.is_unique, f"{f.intervention_id.duplicated().sum()} doublon(s)")
    bad_order = (f.completed_at.notna() & (f.completed_at < f.created_at)).sum()
    add("Clôture après création", bad_order == 0, f"{bad_order} incohérence(s)")
    closed_no_date = ((f.status == "Clôturée") & f.completed_at.isna()).sum()
    add("Clôturées avec date de clôture", closed_no_date == 0, f"{closed_no_date} ligne(s)")
    orphan = (~f.site_id.isin(ds.sites.site_id)).sum() + (
        f.technician_id.notna() & ~f.technician_id.isin(ds.techs.technician_id)).sum()
    add("Clés étrangères (sites, techniciens)", orphan == 0, f"{orphan} référence(s) inconnue(s)")
    snap = ds.backlog.snapshot_date
    add("Instantané de backlog disponible", (snap <= p.end).any() and snap.max() >= p.end - pd.Timedelta(days=1),
        f"dernier instantané le {snap.max():%d/%m/%Y}")
    if previous_rows:
        ratio = len(f) / previous_rows
        add("Volume vs exécution précédente", ratio >= qg["min_rows_ratio_vs_previous"],
            f"{len(f)} lignes contre {previous_rows} ({ratio:.0%})", blocking=False)
    miss_cost = (f.status.eq("Clôturée") & f.cost.isna()).mean()
    add("Coûts renseignés", miss_cost < 0.02, f"{miss_cost:.1%} des clôturées sans coût (exclues des KPI de coût)",
        blocking=False)
    return pd.DataFrame(checks)


def passed(checks: pd.DataFrame) -> bool:
    return not ((checks.statut == "ÉCHEC") & checks.bloquant).any()
