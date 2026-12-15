"""Chargement PostgreSQL : staging brut -> core nettoyé -> vues analytiques.

DSN configurable : variable d'environnement ``TOB_PG_DSN``
(défaut : ``postgresql://postgres@localhost:5432/telecom_operations_db``).
La base est créée si elle n'existe pas.
"""
from __future__ import annotations

import io
import os
from urllib.parse import urlparse, urlunparse

import pandas as pd
import psycopg

from . import config as C

DB = "telecom_operations_db"
DSN = os.environ.get("TOB_PG_DSN", f"postgresql://postgres@localhost:5432/{DB}")
SQL = C.ROOT / "sql"


def _admin_dsn(dsn: str) -> str:
    u = urlparse(dsn)
    return urlunparse(u._replace(path="/postgres"))


def ensure_database(dsn: str = DSN):
    with psycopg.connect(_admin_dsn(dsn), autocommit=True) as con:
        exists = con.execute("SELECT 1 FROM pg_database WHERE datname = %s", (DB,)).fetchone()
        if not exists:
            con.execute(f"CREATE DATABASE {DB} ENCODING 'UTF8' TEMPLATE template0")


def run_sql_file(con, path):
    con.execute(open(path, encoding="utf-8").read())


def copy_df(con, df: pd.DataFrame, table: str):
    """COPY rapide d'un DataFrame (colonnes dans l'ordre de la table)."""
    cols = ", ".join(df.columns)
    buf = io.StringIO()
    df.to_csv(buf, index=False, header=False, na_rep="")
    buf.seek(0)
    with con.cursor() as cur:
        with cur.copy(f"COPY {table} ({cols}) FROM STDIN WITH (FORMAT csv, NULL '')") as cp:
            while chunk := buf.read(1 << 20):
                cp.write(chunk)


def load_core(con):
    P = C.PROCESSED
    con.execute("INSERT INTO core.dim_parameter VALUES "
                "('as_of', %s, 'Date d''extraction des données (remplace CURRENT_TIMESTAMP)'),"
                "('period_start', %s, 'Début de la période simulée'),"
                "('period_end', %s, 'Fin de la période simulée')",
                (str(C.AS_OF), str(C.START.date()), str(C.END.date())))
    copy_df(con, pd.read_csv(P / "dim_date.csv"), "core.dim_date")
    copy_df(con, pd.read_csv(P / "dim_site.csv"), "core.dim_site")
    copy_df(con, pd.read_csv(P / "dim_technician.csv"), "core.dim_technician")
    copy_df(con, pd.read_csv(P / "dim_activity.csv"), "core.dim_activity")
    copy_df(con, pd.read_csv(P / "dim_priority.csv"), "core.dim_priority")
    copy_df(con, pd.read_csv(P / "dim_status.csv"), "core.dim_status")
    f = pd.read_csv(P / "fact_interventions.csv")
    for c in ("n_rework_children", "created_hour", "created_dow"):
        f[c] = f[c].astype("Int64")
    f["sla_met"] = f.sla_met.map({1.0: True, 0.0: False, True: True, False: False})
    copy_df(con, f, "core.fact_interventions")
    copy_df(con, pd.read_csv(P / "fact_backlog_snapshot.csv"), "core.fact_backlog_snapshot")
    copy_df(con, pd.read_csv(P / "fact_technician_daily.csv"), "core.fact_technician_daily")
    sp = P / "sim_parameters.csv"
    if sp.exists():
        copy_df(con, pd.read_csv(sp), "core.sim_parameters")


def load_staging(con):
    raw = pd.read_csv(C.SYNTH / "raw_interventions.csv", dtype=str)
    copy_df(con, raw, "staging.raw_interventions")
    sites = pd.read_csv(C.SYNTH / "raw_sites.csv", dtype=str)
    copy_df(con, sites, "staging.raw_sites")


def load_qos(con):
    """Bloc B (NordicDat) : schéma qos indépendant, jamais relié aux sites simulés."""
    path = C.PROCESSED / "qos_measurements.csv"
    if not path.exists():
        print("qos_measurements.csv absent : bloc B non chargé")
        return
    run_sql_file(con, SQL / "qos_tables.sql")
    copy_df(con, pd.read_csv(path), "qos.fact_qos_measurement")
    run_sql_file(con, SQL / "qos_views.sql")


def load_simulation_results(con):
    S = C.PROCESSED / "simulation"
    if not S.exists():
        print("résultats de simulation absents : schéma sim laissé vide")
        return
    for t in ("dim_scenario", "dim_policy", "fact_daily_state", "fact_decision",
              "fact_episode_result", "fact_policy_metrics"):
        p = S / f"{t}.csv"
        if p.exists():
            con.execute(f"TRUNCATE sim.{t} CASCADE")
            copy_df(con, pd.read_csv(p), f"sim.{t}")
    run_sql_file(con, SQL / "sim_views.sql")


def main(dsn: str = DSN, with_sim: bool = True):
    ensure_database(dsn)
    with psycopg.connect(dsn) as con:
        run_sql_file(con, SQL / "create_tables.sql")
        load_staging(con)
        load_core(con)
        run_sql_file(con, SQL / "views.sql")
        load_qos(con)
        if with_sim:
            load_simulation_results(con)
        con.commit()
        counts = con.execute("""
            SELECT table_schema || '.' || table_name, (xpath('/row/c/text()',
                   query_to_xml(format('select count(*) as c from %I.%I', table_schema, table_name),
                                false, true, '')))[1]::text::int
            FROM information_schema.tables
            WHERE table_schema IN ('staging','core','sim','qos') AND table_type = 'BASE TABLE'
            ORDER BY 1""").fetchall()
    out = pd.DataFrame(counts, columns=["table", "rows"])
    out.to_csv(C.TAB / "database_row_counts.csv", index=False)
    print(out.to_string(index=False))


if __name__ == "__main__":
    main()
