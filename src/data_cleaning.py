"""Pipeline de nettoyage et de contrôle qualité (zone staging -> tables propres).

Chaque règle est explicite, comptée et tracée dans une colonne ``dq_flags`` :
le rapport de qualité (``reports/tables/data_quality_*.csv`` et
``reports/data_quality_report.md``) est produit à partir de ces compteurs.
"""
from __future__ import annotations

import unicodedata

import numpy as np
import pandas as pd

from . import config as C

DATE_COLS = ["created_at", "assigned_at", "started_at", "completed_at", "cancelled_at",
             "sla_deadline", "planned_start", "updated_at"]
STATUS_CANON = ["Créée", "En attente d'affectation", "Affectée", "En cours", "Clôturée", "Annulée"]
OPEN_STATUSES = ["Créée", "En attente d'affectation", "Affectée", "En cours"]


def _key(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    return " ".join(s.lower().replace("'", " ").split())


_STATUS_MAP = {_key(s): s for s in STATUS_CANON}


def normalise_status(x):
    return _STATUS_MAP.get(_key(x), np.nan) if pd.notna(x) else np.nan


def clean_sites(raw: pd.DataFrame):
    s = raw.copy()
    canon = {_key(r): r for r in C.REGIONS}
    before = s.region.copy()
    s["region"] = s.region.map(lambda r: canon.get(_key(r), np.nan))
    n_fix = int((before != s.region).sum())
    return s, {"sites_region_normalised": n_fix, "sites_region_unknown": int(s.region.isna().sum())}


def add_flag(df, mask, flag):
    df.loc[mask, "dq_flags"] = df.loc[mask, "dq_flags"].str.cat([flag] * int(mask.sum()), sep=";").str.strip(";")


def clean_interventions(raw: pd.DataFrame, techs: pd.DataFrame, sites: pd.DataFrame, acts: pd.DataFrame):
    rep = {"rows_initial": len(raw)}
    df = raw.copy()
    for c in DATE_COLS:
        df[c] = pd.to_datetime(df[c], errors="coerce")
    df["dq_flags"] = ""
    rep["missing_values_initial"] = int(df[["intervention_id", "site_id", "activity_id", "created_at",
                                            "sla_deadline", "priority", "status"]].isna().sum().sum())

    # 1. normalisation des libellés de statut
    st = df.status.map(normalise_status)
    rep["status_relabelled"] = int((st != df.status).sum())
    rep["status_unknown"] = int(st.isna().sum())
    df["status"] = st

    # 2. doublons exacts puis versions obsolètes d'une même intervention
    n0 = len(df)
    df = df.drop_duplicates()
    rep["duplicates_exact"] = n0 - len(df)
    n0 = len(df)
    df = df.sort_values("updated_at").drop_duplicates("intervention_id", keep="last")
    rep["duplicates_outdated_version"] = n0 - len(df)

    # 3. dates de création dans le futur (erreur d'horloge) : ligne non fiable
    m = df.created_at > C.AS_OF
    rep["dropped_created_in_future"] = int(m.sum())
    df = df[~m].copy()

    # 4. clôture antérieure à la création : inversion des deux champs si cela rétablit l'ordre
    m = df.completed_at.notna() & (df.completed_at < df.created_at)
    rep["incoherent_completed_before_created"] = int(m.sum())
    sw = m & (df.completed_at <= df.assigned_at) & (df.created_at >= df.started_at)
    df.loc[sw, ["created_at", "completed_at"]] = df.loc[sw, ["completed_at", "created_at"]].values
    add_flag(df, sw, "dates_swapped")
    bad = m & ~sw
    rep["fixed_swapped_dates"] = int(sw.sum())
    rep["dropped_unfixable_dates"] = int(bad.sum())
    df = df[~bad].copy()

    # 5. date de clôture postérieure à l'extraction : saisie invalide
    m = df.completed_at > C.AS_OF
    rep["invalid_future_completed_at"] = int(m.sum())
    df.loc[m, "completed_at"] = pd.NaT
    add_flag(df, m, "future_completed_at_removed")

    # 6. statut non clôturé alors qu'une date de clôture (horodatage système) existe
    m = df.status.isin(OPEN_STATUSES) & df.completed_at.notna() & df.started_at.notna()
    rep["status_inconsistent_open_with_completed_at"] = int(m.sum())
    df.loc[m, "status"] = "Clôturée"
    add_flag(df, m, "status_set_closed_from_timestamp")

    # 7. clôturée sans date de clôture : imputation début + durée réelle si possible
    m = (df.status == "Clôturée") & df.completed_at.isna()
    rep["missing_completed_at_on_closed"] = int(m.sum())
    imp = m & df.started_at.notna() & (df.actual_duration.abs() > 0)
    df.loc[imp, "completed_at"] = df.loc[imp, "started_at"] + pd.to_timedelta(df.loc[imp, "actual_duration"].abs(), unit="h")
    add_flag(df, imp, "completed_at_imputed")
    rep["imputed_completed_at"] = int(imp.sum())
    add_flag(df, m & ~imp, "completed_at_missing")

    # 8. durées négatives : erreur de signe (contrôlée par rapport aux horodatages)
    m = df.actual_duration < 0
    rep["negative_duration"] = int(m.sum())
    df.loc[m, "actual_duration"] = df.loc[m, "actual_duration"].abs()
    add_flag(df, m, "duration_sign_fixed")

    # 9. intégrité référentielle
    m = df.technician_id.notna() & ~df.technician_id.isin(techs.technician_id)
    rep["unknown_technician_id"] = int(m.sum())
    df.loc[m, "technician_id"] = np.nan
    add_flag(df, m, "technician_unknown")
    for col, ref in (("site_id", sites.site_id), ("activity_id", acts.activity_id)):
        mm = ~df[col].isin(ref)
        rep[f"unknown_{col}"] = int(mm.sum())
        df = df[~mm]

    # 10. coût manquant sur intervention clôturée : non imputé, exclu des KPI de coût
    m = (df.status == "Clôturée") & df.cost.isna()
    rep["missing_cost_on_closed"] = int(m.sum())
    add_flag(df, m, "cost_missing")

    # 11. contrôles d'ordre temporel restants (comptés, non corrigés)
    order_bad = ((df.assigned_at < df.created_at) | (df.started_at < df.assigned_at) |
                 (df.completed_at < df.started_at))
    rep["remaining_temporal_order_issues"] = int(order_bad.sum())
    add_flag(df, order_bad, "temporal_order_issue")
    # interventions non clôturées : pas de date de clôture
    df.loc[df.status != "Clôturée", ["completed_at", "actual_duration", "cost"]] = [pd.NaT, np.nan, np.nan]

    rep["incoherences_detected_total"] = sum(rep[k] for k in (
        "incoherent_completed_before_created", "invalid_future_completed_at",
        "status_inconsistent_open_with_completed_at", "missing_completed_at_on_closed",
        "negative_duration", "unknown_technician_id", "dropped_created_in_future"))
    df["rework_flag"] = df.rework_flag.astype(bool)
    df["cross_region"] = df.cross_region.astype(bool)
    df = df.sort_values("created_at").reset_index(drop=True)
    rep["rows_final"] = len(df)
    rep["rows_with_any_flag"] = int((df.dq_flags != "").sum())
    rep["missing_values_final_key_columns"] = int(df[["intervention_id", "site_id", "activity_id",
                                                     "created_at", "sla_deadline", "priority",
                                                     "status"]].isna().sum().sum())
    return df, rep


def main():
    raw = pd.read_csv(C.SYNTH / "raw_interventions.csv")
    sites_raw = pd.read_csv(C.SYNTH / "raw_sites.csv")
    techs = pd.read_csv(C.SYNTH / "raw_technicians.csv")
    acts = pd.read_csv(C.SYNTH / "raw_activities.csv")
    sites, rep_s = clean_sites(sites_raw)
    df, rep = clean_interventions(raw, techs, sites, acts)
    rep.update(rep_s)
    sites.to_csv(C.PROCESSED / "dim_site.csv", index=False)
    techs.to_csv(C.PROCESSED / "dim_technician.csv", index=False)
    acts.to_csv(C.PROCESSED / "dim_activity.csv", index=False)
    df.to_csv(C.PROCESSED / "interventions_clean.csv", index=False)
    q = pd.Series(rep, name="value")
    q.to_csv(C.TAB / "data_quality_report.csv")
    flags = df.dq_flags[df.dq_flags != ""].str.split(";").explode().value_counts()
    flags.rename("rows").to_csv(C.TAB / "data_quality_flags.csv")
    print(q.to_string())
    return df, rep


if __name__ == "__main__":
    main()
