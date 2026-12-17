"""Chargement des données du reporting : CSV de data/processed ou base PostgreSQL (schéma core)."""
from __future__ import annotations

import os
from dataclasses import dataclass

import pandas as pd

from .. import config as C

DATES = ["created_at", "assigned_at", "started_at", "completed_at", "cancelled_at", "sla_deadline"]
TABLES = {
    "interventions": ("fact_interventions", "core.fact_interventions"),
    "backlog": ("fact_backlog_snapshot", "core.fact_backlog_snapshot"),
    "tech_daily": ("fact_technician_daily", "core.fact_technician_daily"),
    "sites": ("dim_site", "core.dim_site"),
    "techs": ("dim_technician", "core.dim_technician"),
    "activities": ("dim_activity", "core.dim_activity"),
}


@dataclass
class Dataset:
    interventions: pd.DataFrame
    backlog: pd.DataFrame
    tech_daily: pd.DataFrame
    sites: pd.DataFrame
    techs: pd.DataFrame
    activities: pd.DataFrame
    source: str

    @property
    def as_of(self) -> pd.Timestamp:
        """Date d'extraction : juste après le dernier horodatage présent dans les données."""
        cols = [c for c in ("created_at", "completed_at", "cancelled_at") if c in self.interventions]
        return max(self.interventions[c].max() for c in cols) + pd.Timedelta(seconds=1)


def _prepare(d: dict, source: str) -> Dataset:
    for k, df in d.items():   # PostgreSQL renvoie des Decimal pour les NUMERIC
        for c in df.columns:
            if df[c].dtype == object and len(df) and df[c].dropna().map(type).astype(str).str.contains("Decimal").any():
                df[c] = df[c].astype(float)
    f = d["interventions"]
    for c in DATES:
        f[c] = pd.to_datetime(f[c], errors="coerce")
    f = f.merge(d["sites"][["site_id", "region", "site_name", "site_type"]], on="site_id", how="left")
    f = f.merge(d["activities"][["activity_id", "activity_name"]], on="activity_id", how="left")
    d["interventions"] = f
    d["backlog"]["snapshot_date"] = pd.to_datetime(d["backlog"]["snapshot_date"])
    d["tech_daily"]["date"] = pd.to_datetime(d["tech_daily"]["date"])
    return Dataset(source=source, **d)


def load(source: str = "csv", dsn: str | None = None) -> Dataset:
    if source == "csv":
        d = {k: pd.read_csv(C.PROCESSED / f"{csv}.csv") for k, (csv, _) in TABLES.items()}
        return _prepare(d, "csv")
    if source == "postgres":
        import psycopg
        dsn = dsn or os.environ.get("TOB_PG_DSN")
        if not dsn:
            raise RuntimeError("source postgres : définir TOB_PG_DSN")
        with psycopg.connect(dsn) as con:
            d = {}
            for k, (_, table) in TABLES.items():
                with con.cursor() as cur:
                    cur.execute(f"SELECT * FROM {table}")
                    d[k] = pd.DataFrame(cur.fetchall(), columns=[c.name for c in cur.description])
        return _prepare(d, "postgres")
    raise ValueError(f"source inconnue : {source}")
