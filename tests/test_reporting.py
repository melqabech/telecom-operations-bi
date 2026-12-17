"""Tests du module d'automatisation des reportings : ``pytest -q tests/test_reporting.py``."""
from __future__ import annotations

import smtplib

import pandas as pd
import pytest

from src.reporting import alerts, data_access, distribution, kpis, quality_gate
from src.reporting.periods import last_complete_period, make_period, periods_between
from src.reporting.run import load_config, produce


@pytest.fixture(scope="module")
def ds():
    return data_access.load("csv")


@pytest.fixture(scope="module")
def cfg():
    return load_config()


def test_last_complete_periods(ds):
    w = last_complete_period("weekly", ds.as_of)
    m = last_complete_period("monthly", ds.as_of)
    assert w.start.weekday() == 0 and w.end.weekday() == 6 and w.end <= ds.as_of.normalize()
    assert m.start.day == 1 and m.end <= ds.as_of.normalize()


def test_point_in_time_backlog_matches_daily_snapshots(ds):
    """Le backlog reconstitué à la fin de chaque semaine = l'instantané quotidien de ce jour.
    L'instantané est pris à 23 h 59 (et non minuit) : un écart d'une intervention est toléré."""
    gaps = []
    for p in periods_between("weekly", "2025-12-01", "2026-11-29", ds.as_of):
        k = kpis.compute(ds, p)["kpi"]
        gaps.append(abs(k["open_end"] - k["snapshot_open"]))
    assert max(gaps) <= 1 and sum(g == 0 for g in gaps) / len(gaps) >= 0.9


def test_monthly_reports_reconcile_with_year(ds):
    months = periods_between("monthly", "2025-12-01", "2026-11-30", ds.as_of)
    created = sum(kpis.compute(ds, p)["kpi"]["created"] for p in months)
    assert created == len(ds.interventions)


def test_future_rows_do_not_change_a_past_report(ds):
    """Un rapport régénéré plus tard (avec des données plus récentes) donne les mêmes chiffres."""
    p = make_period("weekly", "2026-10-07", ds.as_of)
    before = kpis.compute(ds, p)["kpi"]
    f = ds.interventions.copy()
    fut = f.iloc[:50].copy()
    fut["intervention_id"] = "FUT" + fut.intervention_id
    fut["created_at"] = p.cut + pd.Timedelta(hours=3)
    for c in ("completed_at", "cancelled_at"):
        fut[c] = pd.NaT
    ds2 = data_access.Dataset(**{**ds.__dict__, "interventions": pd.concat([f, fut])})
    after = kpis.compute(ds2, p)["kpi"]
    assert {k: v for k, v in before.items()} == {k: v for k, v in after.items()}


def test_quality_gate_blocks_and_routes_to_data_team(ds, cfg):
    p = last_complete_period("weekly", ds.as_of)
    assert quality_gate.passed(quality_gate.run(ds, p, cfg))
    bad = ds.interventions.copy()
    bad = pd.concat([bad, bad.iloc[:3]])                 # doublons d'identifiant
    ds_bad = data_access.Dataset(**{**ds.__dict__, "interventions": bad})
    checks = quality_gate.run(ds_bad, p, cfg)
    assert not quality_gate.passed(checks)
    assert distribution.recipients(cfg, "weekly", False, []) == [cfg["data_team"]]


def test_alert_thresholds_are_applied(ds, cfg):
    p = last_complete_period("monthly", ds.as_of)
    res = kpis.compute(ds, p)
    strict = {**cfg["thresholds"], "sla_target": 1.0, "rework_warning": 0.0}
    a = alerts.evaluate(res, None, strict)
    assert {"SLA global", "Taux de reprise"} <= set(a.indicateur)
    lax = {**cfg["thresholds"], "sla_target": 0, "sla_p1_warning": 0, "sla_region_warning": 0,
           "overdue_backlog_warning": 10 ** 6, "backlog_per_tech_warning": 10 ** 6, "rework_warning": 1,
           "utilisation_high": 10, "utilisation_low": 0}
    a = alerts.evaluate(res, None, lax)
    assert set(a.indicateur) <= {"Ouvertes depuis plus de 14 j"}


def test_produce_writes_outputs_without_sending(ds, cfg, tmp_path, monkeypatch):
    def no_smtp(*a, **k):
        raise AssertionError("aucun envoi SMTP ne doit avoir lieu en mode test")
    monkeypatch.setattr(smtplib, "SMTP", no_smtp)
    p = last_complete_period("weekly", ds.as_of)
    r = produce(ds, p, cfg, tmp_path, send=False, pdf=False)
    out = tmp_path / "weekly" / p.label
    names = {f.suffix for f in out.iterdir()}
    assert {".xlsx", ".html", ".eml", ".json", ".csv"} <= names
    assert r["manifest"]["delivery"].startswith("test")
    sheets = pd.ExcelFile(out / f"reporting_weekly_{p.label}.xlsx").sheet_names
    assert sheets[:3] == ["Synthèse", "Alertes", "Régions"] and "À traiter" in sheets
