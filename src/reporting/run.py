"""Automatisation des reportings : point d'entrée (CLI) appelé par le planificateur.

Exemples :
    python -m src.reporting.run                              # rapports hebdo + mensuel de la dernière période complète
    python -m src.reporting.run --frequency weekly
    python -m src.reporting.run --frequency monthly --period 2026-06-15
    python -m src.reporting.run --frequency monthly --backfill 2025-12-01 2026-11-30
    python -m src.reporting.run --source postgres --to-db    # lit PostgreSQL, historise les KPI dans le schéma reporting
    python -m src.reporting.run --send                       # envoi SMTP réel (variables TOB_SMTP_*), sinon .eml de test

Chaque exécution :
1. charge les données (CSV ou PostgreSQL) ;
2. exécute le contrôle qualité ; s'il échoue, le rapport n'est adressé qu'à l'équipe data ;
3. calcule les KPI « à date » de la période et de la précédente, puis les alertes ;
4. produit le classeur Excel, la synthèse HTML et le PDF dans reports/automated/<fréquence>/<période>/ ;
5. prépare l'e-mail (.eml) et l'envoie seulement avec --send ;
6. historise les KPI (kpi_history.csv, et PostgreSQL avec --to-db) et journalise l'exécution (run_log.csv).
Une période déjà produite est régénérée à l'identique (calcul à date) : l'exécution est rejouable.
"""
from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
import socket
import sys
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
import yaml

from .. import config as C
from . import alerts as AL
from . import data_access, distribution, excel_report, html_report, kpis, quality_gate
from .periods import Period, last_complete_period, make_period, periods_between

GENERATOR = "src/reporting/run.py"
HISTORY_N = {"weekly": 8, "monthly": 12}
HISTORY_COLS = ["period", "created", "closed", "sla_rate", "sla_p1", "open_end", "overdue_end", "rework_rate",
                "utilisation"]


def load_config(path: Path | None = None) -> dict:
    return yaml.safe_load(open(path or C.ROOT / "config" / "reporting.yaml", encoding="utf-8"))


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16]


def _upsert_csv(path: Path, df: pd.DataFrame, keys: list[str]):
    if path.exists():
        old = pd.read_csv(path)
        df = pd.concat([old[~old.set_index(keys).index.isin(df.set_index(keys).index)], df])
    df.sort_values(keys).to_csv(path, index=False)


def _obs(t: pd.Timestamp) -> str:
    if t == t.normalize():
        return f"{t - pd.Timedelta(days=1):%d/%m/%Y} en fin de journée"
    return f"{t:%d/%m/%Y %H:%M}"


def kpi_long(res: dict, p: Period) -> pd.DataFrame:
    """KPI au format long (période × périmètre × indicateur), pour Power BI ou un suivi dans le temps."""
    rows = [dict(frequency=p.frequency, period=p.label, period_start=p.start.date(), scope="Global", kpi=k, value=v)
            for k, v in res["kpi"].items() if isinstance(v, (int, float)) and not isinstance(v, bool)]
    for r in res["regions"].to_dict("records"):
        rows += [dict(frequency=p.frequency, period=p.label, period_start=p.start.date(), scope=r["region"], kpi=k,
                      value=v) for k, v in r.items() if k != "region"]
    return pd.DataFrame(rows)


def produce(ds, p: Period, cfg: dict, out_root: Path, send=False, pdf=True, previous_rows=None) -> dict:
    t0 = time.time()
    as_of = ds.as_of
    checks = quality_gate.run(ds, p, cfg, previous_rows)
    gate_ok = quality_gate.passed(checks)
    res = kpis.compute(ds, p)
    prev_p = p.previous(as_of)
    prev = kpis.compute(ds, prev_p)["kpi"]
    cmp = kpis.compare(res["kpi"], prev)
    al = AL.evaluate(res, prev, cfg["thresholds"])
    hist = pd.DataFrame([kpis.compute(ds, q)["kpi"] for q in
                         periods_between(p.frequency, p.start - pd.Timedelta(days=400), p.end, as_of)[-HISTORY_N[p.frequency]:]
                         ])[HISTORY_COLS]

    out = out_root / p.frequency / p.label
    out.mkdir(parents=True, exist_ok=True)
    title = cfg["reports"][p.frequency]["title"]
    meta = dict(title=title, period_title=p.title, cut=_obs(min(p.cut, as_of)), gate_ok=gate_ok,
                source=ds.source, generated_at=datetime.now().strftime("%d/%m/%Y %H:%M"), generator=GENERATOR)
    stem = f"reporting_{p.frequency}_{p.label}"
    xlsx = out / f"{stem}.xlsx"
    excel_report.build(xlsx, res, cmp, al, checks, hist, meta)
    html = html_report.render(res, cmp, al, checks, meta, cfg["thresholds"])
    html_path = out / f"{stem}.html"
    html_path.write_text(html, encoding="utf-8")
    pdf_path = out / f"{stem}.pdf"
    has_pdf = pdf and html_report.to_pdf(html_path, pdf_path)

    regions_alert = sorted(set(al.perimetre) & set(cfg["regional_managers"]))
    to = distribution.recipients(cfg, p.frequency, gate_ok, regions_alert)
    crit = int((al.niveau == "critique").sum())
    subject = (f"[{'BLOQUÉ' if not gate_ok else 'Reporting'}] {title} – {p.title}"
               + (f" – {crit} alerte(s) critique(s)" if crit else ""))
    msg = distribution.build_message(cfg, to, subject, html, [xlsx] + ([pdf_path] if has_pdf else []))
    status = distribution.deliver(msg, out / f"{stem}.eml", send=send)

    k = res["kpi"]
    manifest = dict(period=p.label, frequency=p.frequency, start=k["start"], end=k["end"], observed_at=meta["cut"],
                    source=ds.source, quality_gate="OK" if gate_ok else "BLOQUÉ", alerts=len(al), critical_alerts=crit,
                    recipients=to, delivery=status,
                    files={f.name: _sha(f) for f in sorted(out.iterdir()) if f.suffix != ".json"},
                    duration_s=round(time.time() - t0, 2))
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
    al.assign(period=p.label, frequency=p.frequency).to_csv(out / "alertes.csv", index=False)
    return dict(manifest=manifest, kpi_long=kpi_long(res, p), alerts=al.assign(period=p.label, frequency=p.frequency))


def to_database(kpi_hist: pd.DataFrame, runs: pd.DataFrame, dsn: str):
    import psycopg
    ddl = """CREATE SCHEMA IF NOT EXISTS reporting;
    CREATE TABLE IF NOT EXISTS reporting.kpi_history (frequency VARCHAR(10), period VARCHAR(10), period_start DATE,
        scope VARCHAR(40), kpi VARCHAR(40), value DOUBLE PRECISION, PRIMARY KEY (frequency, period, scope, kpi));
    CREATE TABLE IF NOT EXISTS reporting.report_runs (run_at TIMESTAMP, frequency VARCHAR(10), period VARCHAR(10),
        source VARCHAR(10), quality_gate VARCHAR(10), alerts INT, critical_alerts INT, delivery VARCHAR(60),
        recipients TEXT, duration_s DOUBLE PRECISION, run_by VARCHAR(80));"""
    with psycopg.connect(dsn) as con, con.cursor() as cur:
        cur.execute(ddl)
        cur.executemany("""INSERT INTO reporting.kpi_history VALUES (%s,%s,%s,%s,%s,%s)
            ON CONFLICT (frequency, period, scope, kpi) DO UPDATE SET value = EXCLUDED.value""",
                        [tuple(None if pd.isna(v) else v for v in r) for r in
                         kpi_hist[["frequency", "period", "period_start", "scope", "kpi", "value"]].itertuples(index=False)])
        cur.executemany("INSERT INTO reporting.report_runs VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        [tuple(r) for r in runs[["run_at", "frequency", "period", "source", "quality_gate", "alerts",
                                                 "critical_alerts", "delivery", "recipients", "duration_s",
                                                 "run_by"]].itertuples(index=False)])


def main(argv=None):
    ap = argparse.ArgumentParser(description="Automatisation des reportings opérationnels")
    ap.add_argument("--frequency", choices=["weekly", "monthly", "all"], default="all")
    ap.add_argument("--period", help="une date dans la période voulue (défaut : dernière période complète)")
    ap.add_argument("--backfill", nargs=2, metavar=("DEBUT", "FIN"), help="produire toutes les périodes entre deux dates")
    ap.add_argument("--source", choices=["csv", "postgres"])
    ap.add_argument("--config", type=Path)
    ap.add_argument("--send", action="store_true", help="envoi SMTP réel (sinon fichier .eml de test)")
    ap.add_argument("--no-pdf", action="store_true")
    ap.add_argument("--to-db", action="store_true", help="historiser KPI et exécutions dans PostgreSQL (TOB_PG_DSN)")
    a = ap.parse_args(argv)
    cfg = load_config(a.config)
    ds = data_access.load(a.source or cfg["source"])
    as_of = ds.as_of
    out_root = C.ROOT / cfg["output_dir"]
    out_root.mkdir(parents=True, exist_ok=True)
    log_path = out_root / "run_log.csv"
    prev_rows = None
    if log_path.exists():
        lg = pd.read_csv(log_path)
        prev_rows = int(lg.rows_source.iloc[-1]) if len(lg) else None
    freqs = ["weekly", "monthly"] if a.frequency == "all" else [a.frequency]
    todo = []
    for fq in freqs:
        if a.backfill:
            todo += [p for p in periods_between(fq, a.backfill[0], a.backfill[1], as_of) if p.end <= as_of.normalize()]
        elif a.period:
            todo.append(make_period(fq, a.period, as_of))
        else:
            todo.append(last_complete_period(fq, as_of))
    runs, hist, all_alerts = [], [], []
    for p in todo:
        r = produce(ds, p, cfg, out_root, send=a.send, pdf=not a.no_pdf, previous_rows=prev_rows)
        m = r["manifest"]
        print(f"{p.frequency:8s} {p.label:9s} contrôle={m['quality_gate']:6s} alertes={m['alerts']:2d} "
              f"(critiques {m['critical_alerts']}) diffusion={m['delivery']} [{m['duration_s']} s]")
        runs.append(dict(run_at=datetime.now().isoformat(timespec="seconds"), frequency=p.frequency, period=p.label,
                         source=ds.source, quality_gate=m["quality_gate"], alerts=m["alerts"],
                         critical_alerts=m["critical_alerts"], delivery=m["delivery"],
                         recipients=";".join(m["recipients"]), duration_s=m["duration_s"],
                         rows_source=len(ds.interventions), run_by=f"{getpass.getuser()}@{socket.gethostname()}"))
        hist.append(r["kpi_long"])
        all_alerts.append(r["alerts"])
    runs_df = pd.DataFrame(runs)
    runs_df.to_csv(log_path, mode="a", header=not log_path.exists(), index=False)
    kh = pd.concat(hist)
    _upsert_csv(out_root / "kpi_history.csv", kh, ["frequency", "period", "scope", "kpi"])
    _upsert_csv(out_root / "alert_history.csv", pd.concat(all_alerts),
                ["frequency", "period", "indicateur", "perimetre"])
    if a.to_db:
        dsn = os.environ.get("TOB_PG_DSN")
        if not dsn:
            sys.exit("--to-db : définir TOB_PG_DSN")
        to_database(kh, runs_df, dsn)
        print("KPI et journal historisés dans le schéma PostgreSQL « reporting »")


if __name__ == "__main__":
    main()
