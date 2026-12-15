"""Tests de cohérence du projet (à lancer après run_pipeline.py) : ``pytest -q``.

Les tests PostgreSQL sont ignorés si TOB_PG_DSN n'est pas défini ou si la base est injoignable.
"""
from __future__ import annotations

import json
import os

import numpy as np
import pandas as pd
import pytest

from src import config as C

P = C.PROCESSED


@pytest.fixture(scope="module")
def fact():
    return pd.read_csv(P / "fact_interventions.csv", parse_dates=["created_at", "assigned_at", "started_at",
                                                                     "completed_at", "sla_deadline"])


# ---------- données et nettoyage ----------
def test_cleaning_recovers_truth():
    """Après nettoyage, une ligne par intervention réelle (doublons et lignes futures retirés)."""
    raw = pd.read_csv(C.SYNTH / "raw_interventions.csv", usecols=["intervention_id"])
    clean = pd.read_csv(P / "interventions_clean.csv")
    rep = pd.read_csv(C.TAB / "data_quality_report.csv", index_col=0).iloc[:, 0]
    assert clean.intervention_id.is_unique
    assert set(clean.intervention_id) <= set(raw.intervention_id)
    assert len(clean) == rep["rows_final"] < rep["rows_initial"]


def test_all_injected_defects_detected():
    inj = pd.read_csv(C.TAB / "injected_defects.csv", index_col=0).iloc[:, 0]
    rep = pd.read_csv(C.TAB / "data_quality_report.csv", index_col=0).iloc[:, 0]
    assert inj.sum() > 0
    assert rep["remaining_temporal_order_issues"] == 0
    assert rep["missing_values_final_key_columns"] == 0
    mapping = {  # défaut injecté -> compteur du rapport de qualité
        "closed_missing_completed_at": "missing_completed_at_on_closed",
        "completed_before_created": "incoherent_completed_before_created",
        "unknown_technician": "unknown_technician_id", "negative_duration": "negative_duration",
        "stale_status_with_completed_at": "status_inconsistent_open_with_completed_at",
        "open_with_future_completed_at": "invalid_future_completed_at", "missing_cost": "missing_cost_on_closed",
        "status_spelling_variants": "status_relabelled", "exact_duplicates": "duplicates_exact",
        "outdated_versions": "duplicates_outdated_version", "created_in_future": "dropped_created_in_future",
        "site_region_spelling": "sites_region_normalised"}
    for d, n in inj.items():
        assert rep[mapping[d]] >= n, (d, n, rep[mapping[d]])


def test_temporal_coherence(fact):
    closed = fact[fact.status == "Clôturée"]
    assert closed.completed_at.notna().all()
    assert (closed.completed_at >= closed.created_at).all()
    assert (fact.created_at <= pd.Timestamp(C.AS_OF)).all()
    assert (fact.actual_duration.dropna() >= 0).all()
    open_ = fact[~fact.status.isin(["Clôturée", "Annulée"])]
    assert open_.completed_at.isna().all()


def test_backlog_snapshot_matches_open_interventions(fact):
    snap = pd.read_csv(P / "fact_backlog_snapshot.csv", parse_dates=["snapshot_date"])
    last = snap[snap.snapshot_date == snap.snapshot_date.max()]
    assert last.open_interventions.sum() == fact.is_open.sum()
    age = last[["age_0_2", "age_3_7", "age_8_14", "age_15_plus"]].sum().sum()
    assert age == last.open_interventions.sum()


def test_foreign_keys(fact):
    sites = pd.read_csv(P / "dim_site.csv")
    techs = pd.read_csv(P / "dim_technician.csv")
    assert fact.site_id.isin(sites.site_id).all()
    assert fact.technician_id.dropna().isin(techs.technician_id).all()


# ---------- SQL ----------
def test_sql_quality_checks_are_zero():
    qc = pd.read_csv(C.TAB / "sql_R_controle_qualite_sql.csv")
    assert (qc.anomalies == 0).all(), qc


@pytest.mark.skipif(not os.environ.get("TOB_PG_DSN"), reason="TOB_PG_DSN non défini")
def test_database_counts_match_csv(fact):
    psycopg = pytest.importorskip("psycopg")
    try:
        con = psycopg.connect(os.environ["TOB_PG_DSN"])
    except Exception as e:  # pragma: no cover
        pytest.skip(f"base injoignable : {e}")
    with con, con.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM core.fact_interventions")
        assert cur.fetchone()[0] == len(fact)
        cur.execute("SELECT total_interventions FROM analytics.v_kpi_global")
        assert cur.fetchone()[0] == len(fact)


# ---------- MDP ----------
def test_value_iteration_equals_policy_iteration():
    s = json.load(open(C.TAB / "dp_small_instance_summary.json"))
    assert s["policies_identical_states"] == s["n_states"]
    assert s["max_abs_value_diff"] < 1e-3
    pol = pd.read_csv(C.TAB / "dp_small_instance_policies.csv")
    opt = pol.loc[pol.policy.str.startswith("Optimal"), "avg_daily_cost"].iloc[0]
    assert (pol.avg_daily_cost >= opt - 1e-6).all()      # aucune politique ne bat l'optimum


def test_plans_respect_constraints():
    """Chaque plan journalier (Priorité, Myopic, ADP) respecte compétences, absences, capacité."""
    from src.mdp.actions import ADPPolicy, baseline_policies
    from src.mdp.approximate_dynamic_programming import load_value_function
    from src.optimization.constraints import check_plan
    from src.simulation.scenario_generator import SCENARIOS
    from src.simulation.simulation_engine import Simulator, load_params, load_techs

    params, techs, vf = load_params(), load_techs(), load_value_function()
    pols = baseline_policies()
    pols["P5_ADP"] = ADPPolicy(vf["theta"], vf["mu"], vf["sd"], vf["gamma"])
    for pid in ("P3_PRIORITY", "P4_MYOPIC", "P5_ADP"):
        sim = Simulator(params, techs, SCENARIOS["S6_combine"],
                        seed=4242, warmup=3, horizon=8)
        errors = []
        sim.run(pols[pid], callback=lambda s, plan, p: errors.extend(check_plan(s, plan)))
        assert not errors, (pid, errors[:5])


def test_seed_sets_are_disjoint():
    from src.simulation.scenario_generator import TEST_SEEDS, TRAIN_SEEDS, VALID_SEEDS
    a, b, c = set(TRAIN_SEEDS), set(VALID_SEEDS), set(TEST_SEEDS)
    assert not (a & b) and not (a & c) and not (b & c)


def test_policy_results_consistent():
    m = pd.read_csv(C.TAB / "policy_metrics_test.csv")
    assert set(m.policy_id) >= {"P1_FCFS", "P2_EDD", "P3_PRIORITY", "P4_MYOPIC", "P5_ADP"}
    assert (m.ci95_low <= m.mean_cost).all() and (m.mean_cost <= m.ci95_high).all()
    assert (m.cvar90_cost >= m.mean_cost).all()
    assert m.mean_sla.between(0, 1).all()


# ---------- QoS ----------
def test_qos_units_and_flags():
    q = pd.read_csv(P / "qos_measurements.csv", usecols=["dl_mbps", "delay_ms", "delay_outlier", "technology"])
    assert q.dl_mbps.dropna().ge(0).all()
    assert q.delay_ms.dropna().ge(0).all()          # code -1 converti en manquant
    assert ((q.delay_ms > 2000) == q.delay_outlier).all()
    assert set(q.technology.dropna()) <= {"LTE", "5G NSA"}
