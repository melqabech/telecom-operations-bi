"""Génère le kit Power BI : modèle sémantique TMDL (PostgreSQL et variante CSV),
requêtes Power Query (M) et fichier de mesures DAX documenté.

Usage : python -m tools.build_powerbi   (depuis la racine du projet)

Le script TMDL produit (``powerbi/semantic_model_postgresql_v2.tmdl``) se colle dans la
vue TMDL de Power BI Desktop (onglet « Vue TMDL », bouton « Appliquer ») pour créer
d'un coup les tables, colonnes, relations (dont les relations inactives des rôles de date)
et toutes les mesures. Les pages du rapport se construisent ensuite selon BUILD_GUIDE.md.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src import config as C  # noqa: E402

PB = ROOT / "powerbi"
PQ = PB / "power_query"
PB.mkdir(exist_ok=True)
PQ.mkdir(exist_ok=True)

# table Power BI -> (schéma, table PostgreSQL, fichier CSV, colonnes gardées ou None = toutes)
TABLES = {
    "Dim_Date": ("core", "dim_date", "dim_date.csv", None),
    "Dim_Site": ("core", "dim_site", "dim_site.csv", None),
    "Dim_Technician": ("core", "dim_technician", "dim_technician.csv",
                       ["technician_id", "technician_name", "team", "region", "base_city", "level",
                        "skill_primary", "skill_secondary", "daily_capacity_h", "hourly_cost_mad"]),
    "Dim_Activity": ("core", "dim_activity", "dim_activity.csv", None),
    "Dim_Priority": ("core", "dim_priority", "dim_priority.csv", None),
    "Dim_Status": ("core", "dim_status", "dim_status.csv", None),
    "Fact_Interventions": ("core", "fact_interventions", "fact_interventions.csv",
                           ["intervention_id", "site_id", "technician_id", "activity_id", "priority", "status",
                            "created_at", "assigned_at", "started_at", "completed_at", "sla_deadline",
                            "created_date", "completed_date", "deadline_date", "estimated_duration",
                            "actual_duration", "travel_km", "overtime_h", "cost", "rework_flag", "is_rework",
                            "cross_region", "is_planned_work", "assignment_delay_h", "wait_before_start_h",
                            "execution_elapsed_h", "resolution_h", "lateness_h", "is_open", "is_overdue_open",
                            "sla_status", "backlog_age_days", "backlog_age_bucket", "created_hour",
                            "created_out_of_hours", "region_workload_at_creation", "dq_flags"]),
    "Fact_Backlog_Snapshot": ("core", "fact_backlog_snapshot", "fact_backlog_snapshot.csv", None),
    "Fact_Technician_Daily": ("core", "fact_technician_daily", "fact_technician_daily.csv", None),
    "Dim_Scenario": ("sim", "dim_scenario", "simulation/dim_scenario.csv", None),
    "Dim_Policy": ("sim", "dim_policy", "simulation/dim_policy.csv", None),
    "Fact_Daily_State": ("sim", "fact_daily_state", "simulation/fact_daily_state.csv", None),
    "Fact_Episode_Result": ("sim", "fact_episode_result", "simulation/fact_episode_result.csv", None),
    "Fact_Policy_Metrics": ("sim", "fact_policy_metrics", "simulation/fact_policy_metrics.csv", None),
    "Fact_Decision": ("sim", "fact_decision", "simulation/fact_decision.csv", None),
    "Fact_QoS": ("qos", "fact_qos_measurement", "qos_measurements.csv",
                 ["measurement_id", "measured_at", "date", "hour", "run_id", "latitude", "longitude", "grid_lat",
                  "grid_lon", "speed_kmh", "speed_class", "rsrp", "rsrq", "rssi", "sinr", "rsrp_class",
                  "sinr_class", "band", "technology", "operator_label", "no_service", "delay_ms",
                  "delay_outlier", "dl_mbps", "ul_mbps"]),
}

DATE_COLS = {"date", "created_date", "completed_date", "deadline_date", "snapshot_date", "hire_date"}
DATETIME_COLS = {"created_at", "assigned_at", "started_at", "completed_at", "sla_deadline", "measured_at",
                 "cancelled_at", "planned_start", "updated_at"}
KEY_HINTS = ("_id", "_key", "date", "year", "month", "quarter", "week", "day", "hour", "episode", "order",
             "latitude", "longitude", "lat", "lon", "_sort")

RELATIONSHIPS = [
    # (de, vers, actif)
    ("Fact_Interventions.site_id", "Dim_Site.site_id", True),
    ("Fact_Interventions.technician_id", "Dim_Technician.technician_id", True),
    ("Fact_Interventions.activity_id", "Dim_Activity.activity_id", True),
    ("Fact_Interventions.priority", "Dim_Priority.priority", True),
    ("Fact_Interventions.status", "Dim_Status.status", True),
    ("Fact_Interventions.created_date", "Dim_Date.date", True),       # rôle actif : date de création
    ("Fact_Interventions.completed_date", "Dim_Date.date", False),    # rôle inactif : date de clôture
    ("Fact_Interventions.deadline_date", "Dim_Date.date", False),     # rôle inactif : date limite (SLA)
    ("Fact_Backlog_Snapshot.snapshot_date", "Dim_Date.date", True),
    ("Fact_Backlog_Snapshot.site_id", "Dim_Site.site_id", True),
    ("Fact_Technician_Daily.date", "Dim_Date.date", True),
    ("Fact_Technician_Daily.technician_id", "Dim_Technician.technician_id", True),
    ("Fact_Daily_State.policy_id", "Dim_Policy.policy_id", True),
    ("Fact_Daily_State.scenario_id", "Dim_Scenario.scenario_id", True),
    ("Fact_Episode_Result.policy_id", "Dim_Policy.policy_id", True),
    ("Fact_Episode_Result.scenario_id", "Dim_Scenario.scenario_id", True),
    ("Fact_Policy_Metrics.policy_id", "Dim_Policy.policy_id", True),
    ("Fact_Policy_Metrics.scenario_id", "Dim_Scenario.scenario_id", True),
    ("Fact_Decision.policy_id", "Dim_Policy.policy_id", True),
    ("Fact_Decision.scenario_id", "Dim_Scenario.scenario_id", True),
]

SORT_BY = {("Dim_Date", "month_label"): "month_sort", ("Dim_Date", "day_name"): "day_of_week",
           ("Dim_Priority", "priority_label"): "priority_order", ("Dim_Status", "status"): "status_order",
           ("Dim_Policy", "policy_name"): "policy_order", ("Dim_Scenario", "scenario_name"): "scenario_order"}

# --------------------------------------------------------------------------
# Mesures DAX : (table, nom, dossier, format, expression, description)
# --------------------------------------------------------------------------
FI = "Fact_Interventions"
MEASURES = [
    # Volume et activité
    (FI, "Total Interventions", "1. Volume", "#,0", f"DISTINCTCOUNT({FI}[intervention_id])",
     "Nombre d'interventions distinctes (période = date de création)"),
    (FI, "Interventions Cloturees", "1. Volume", "#,0",
     f'CALCULATE([Total Interventions], {FI}[status] = "Clôturée")', "Interventions terminées"),
    (FI, "Interventions Annulees", "1. Volume", "#,0",
     f'CALCULATE([Total Interventions], {FI}[status] = "Annulée")', "Interventions annulées"),
    (FI, "Taux de Cloture", "1. Volume", "0.0%",
     "DIVIDE([Interventions Cloturees], [Total Interventions] - [Interventions Annulees])",
     "Clôturées / créées hors annulées"),
    (FI, "Nouveaux Ordres", "1. Volume", "#,0", "[Total Interventions]",
     "Interventions créées pendant la période sélectionnée"),
    (FI, "Cloturees (date de cloture)", "1. Volume", "#,0",
     f"CALCULATE([Interventions Cloturees], USERELATIONSHIP({FI}[completed_date], Dim_Date[date]))",
     "Interventions clôturées pendant la période (relation inactive sur la date de clôture)"),
    (FI, "Backlog Actuel", "1. Volume", "#,0",
     f"CALCULATE([Total Interventions], {FI}[is_open] = TRUE(), REMOVEFILTERS(Dim_Date))",
     "Interventions non clôturées et non annulées à la date d'extraction (ignore le filtre de période)"),
    (FI, "Overdue Backlog Actuel", "1. Volume", "#,0",
     f"CALCULATE([Total Interventions], {FI}[is_overdue_open] = TRUE(), REMOVEFILTERS(Dim_Date))",
     "Interventions ouvertes dont la date limite est dépassée"),
    # Délais
    (FI, "Duree Moyenne Resolution (h)", "2. Délais", "#,0.0",
     f"""AVERAGEX(
    FILTER({FI}, {FI}[status] = "Clôturée" && NOT ISBLANK({FI}[completed_at])),
    DIVIDE(DATEDIFF({FI}[created_at], {FI}[completed_at], MINUTE), 60)
)""", "Création -> clôture, interventions clôturées"),
    (FI, "Temps Moyen Affectation (h)", "2. Délais", "#,0.0",
     f"AVERAGE({FI}[assignment_delay_h])", "Création -> affectation"),
    (FI, "Temps Moyen Avant Intervention (h)", "2. Délais", "#,0.0",
     f"AVERAGE({FI}[wait_before_start_h])", "Affectation -> début"),
    (FI, "Duree Moyenne Intervention (h)", "2. Délais", "#,0.0",
     f'CALCULATE(AVERAGE({FI}[execution_elapsed_h]), {FI}[status] = "Clôturée")', "Début -> clôture"),
    (FI, "Duree Travail Moyenne (h)", "2. Délais", "#,0.00",
     f'CALCULATE(AVERAGE({FI}[actual_duration]), {FI}[status] = "Clôturée")', "Heures de travail réelles"),
    (FI, "Retard Moyen (h)", "2. Délais", "#,0.0",
     f'CALCULATE(AVERAGE({FI}[lateness_h]), {FI}[sla_status] = "Clôturée en retard")',
     "Dépassement moyen de la date limite (clôturées en retard)"),
    # SLA (période = date limite, relation inactive activée)
    (FI, "SLA Respectees", "3. SLA", "#,0",
     f'CALCULATE(COUNTROWS({FI}), {FI}[sla_status] = "Clôturée dans les délais", '
     f"USERELATIONSHIP({FI}[deadline_date], Dim_Date[date]))", "Clôturées avant ou à la date limite"),
    (FI, "SLA Cloturees en Retard", "3. SLA", "#,0",
     f'CALCULATE(COUNTROWS({FI}), {FI}[sla_status] = "Clôturée en retard", '
     f"USERELATIONSHIP({FI}[deadline_date], Dim_Date[date]))", "Clôturées après la date limite"),
    (FI, "SLA Ouvertes en Retard", "3. SLA", "#,0",
     f'CALCULATE(COUNTROWS({FI}), {FI}[sla_status] = "Ouverte en retard", '
     f"USERELATIONSHIP({FI}[deadline_date], Dim_Date[date]))", "Encore ouvertes, date limite dépassée"),
    (FI, "Taux Respect SLA", "3. SLA", "0.0%",
     """VAR ok = [SLA Respectees]
VAR due = ok + [SLA Cloturees en Retard] + [SLA Ouvertes en Retard]
RETURN DIVIDE(ok, due)""",
     "Respectées / (clôturées + ouvertes échues) ; annulées exclues ; période = date limite"),
    (FI, "Interventions en Retard", "3. SLA", "#,0", "[SLA Cloturees en Retard] + [SLA Ouvertes en Retard]",
     "Clôturées en retard + ouvertes échues"),
    (FI, "Ecart SLA vs Objectif", "3. SLA", "+0.0%;-0.0%", "[Taux Respect SLA] - 0.90",
     "Écart à un objectif illustratif de 90 % (hypothèse)"),
    # Qualité opérationnelle
    (FI, "Rework Rate", "4. Qualité", "0.0%",
     f'DIVIDE(CALCULATE(COUNTROWS({FI}), {FI}[rework_flag] = TRUE(), {FI}[status] = "Clôturée"), '
     "[Interventions Cloturees])", "Part des interventions clôturées ayant nécessité une reprise"),
    (FI, "Taux de Reouverture", "4. Qualité", "0.0%",
     f"DIVIDE(CALCULATE(COUNTROWS({FI}), {FI}[is_rework] = TRUE()), [Total Interventions])",
     "Part des interventions qui sont des reprises (réouvertures) d'une intervention clôturée"),
    (FI, "Cout Moyen (MAD)", "4. Qualité", "#,0", f'CALCULATE(AVERAGE({FI}[cost]), {FI}[status] = "Clôturée")',
     "Coût moyen par intervention clôturée (main-d'œuvre, trajet, matériel)"),
    (FI, "Cout Total (MAD)", "4. Qualité", "#,0", f"SUM({FI}[cost])", "Somme des coûts"),
    (FI, "Part Renforts Hors Region", "4. Qualité", "0.0%",
     f'DIVIDE(CALCULATE(COUNTROWS({FI}), {FI}[cross_region] = TRUE(), {FI}[status] = "Clôturée"), '
     "[Interventions Cloturees])", "Part réalisée par un technicien d'une autre région"),
    (FI, "Part Creees Hors Heures", "4. Qualité", "0.0%",
     f"DIVIDE(CALCULATE(COUNTROWS({FI}), {FI}[created_out_of_hours] = TRUE()), [Total Interventions])",
     "Créées le soir, la nuit ou le week-end"),
    # Backlog historique
    ("Fact_Backlog_Snapshot", "Backlog Fin de Periode", "5. Backlog", "#,0",
     """VAR d = LASTNONBLANK(Dim_Date[date], CALCULATE(SUM(Fact_Backlog_Snapshot[open_interventions])))
RETURN CALCULATE(SUM(Fact_Backlog_Snapshot[open_interventions]), d)""",
     "Backlog photographié le dernier jour de la période"),
    ("Fact_Backlog_Snapshot", "Backlog en Retard Fin de Periode", "5. Backlog", "#,0",
     """VAR d = LASTNONBLANK(Dim_Date[date], CALCULATE(SUM(Fact_Backlog_Snapshot[open_interventions])))
RETURN CALCULATE(SUM(Fact_Backlog_Snapshot[overdue_interventions]), d)""", "Backlog en retard, dernier jour"),
    ("Fact_Backlog_Snapshot", "Backlog Moyen Quotidien", "5. Backlog", "#,0.0",
     "AVERAGEX(VALUES(Dim_Date[date]), CALCULATE(SUM(Fact_Backlog_Snapshot[open_interventions])))",
     "Moyenne des photographies quotidiennes"),
    ("Fact_Backlog_Snapshot", "Backlog 0-2 j", "5. Backlog", "#,0",
     "VAR d = LASTNONBLANK(Dim_Date[date], CALCULATE(SUM(Fact_Backlog_Snapshot[open_interventions])))\n"
     "RETURN CALCULATE(SUM(Fact_Backlog_Snapshot[age_0_2]), d)", "Ancienneté 0-2 jours (choix de segmentation)"),
    ("Fact_Backlog_Snapshot", "Backlog 3-7 j", "5. Backlog", "#,0",
     "VAR d = LASTNONBLANK(Dim_Date[date], CALCULATE(SUM(Fact_Backlog_Snapshot[open_interventions])))\n"
     "RETURN CALCULATE(SUM(Fact_Backlog_Snapshot[age_3_7]), d)", "Ancienneté 3-7 jours"),
    ("Fact_Backlog_Snapshot", "Backlog 8-14 j", "5. Backlog", "#,0",
     "VAR d = LASTNONBLANK(Dim_Date[date], CALCULATE(SUM(Fact_Backlog_Snapshot[open_interventions])))\n"
     "RETURN CALCULATE(SUM(Fact_Backlog_Snapshot[age_8_14]), d)", "Ancienneté 8-14 jours"),
    ("Fact_Backlog_Snapshot", "Backlog Plus de 14 j", "5. Backlog", "#,0",
     "VAR d = LASTNONBLANK(Dim_Date[date], CALCULATE(SUM(Fact_Backlog_Snapshot[open_interventions])))\n"
     "RETURN CALCULATE(SUM(Fact_Backlog_Snapshot[age_15_plus]), d)", "Ancienneté > 14 jours"),
    ("Fact_Backlog_Snapshot", "Charge par Technicien", "5. Backlog", "#,0.0",
     """VAR nTech = CALCULATE(COUNTROWS(Dim_Technician), TREATAS(VALUES(Dim_Site[region]), Dim_Technician[region]))
RETURN DIVIDE([Backlog Fin de Periode], nTech)""",
     "Backlog de fin de période / techniciens de la (des) région(s) filtrée(s) : seuil d'alerte de charge"),
    # Productivité (bloc C)
    ("Fact_Technician_Daily", "Taux Utilisation", "6. Productivité", "0.0%",
     "DIVIDE(SUM(Fact_Technician_Daily[work_h]), SUM(Fact_Technician_Daily[capacity_h]))",
     "Heures de travail / capacité des jours disponibles"),
    ("Fact_Technician_Daily", "Heures Supplementaires", "6. Productivité", "#,0.0",
     "SUM(Fact_Technician_Daily[overtime_h])", "Heures au-delà de 17 h"),
    ("Fact_Technician_Daily", "Taux Absence", "6. Productivité", "0.0%",
     "1 - AVERAGE(Fact_Technician_Daily[available])", "Jours ouvrés d'absence / jours ouvrés"),
    ("Fact_Technician_Daily", "Jours Disponibles", "6. Productivité", "#,0",
     "SUM(Fact_Technician_Daily[available])", "Jours ouvrés travaillés"),
    ("Fact_Technician_Daily", "Interventions par Jour Disponible", "6. Productivité", "#,0.00",
     "DIVIDE([Interventions Cloturees], [Jours Disponibles])",
     "Productivité normalisée par la disponibilité (à lire avec la difficulté des activités)"),
    # Extension MDP-ADP
    ("Fact_Episode_Result", "Cout Moyen Politique", "7. Politiques", "#,0",
     "AVERAGE(Fact_Episode_Result[total_cost])", "Coût opérationnel moyen sur 60 jours (épisodes de test)"),
    ("Fact_Episode_Result", "SLA Compliance by Policy", "7. Politiques", "0.0%",
     "AVERAGE(Fact_Episode_Result[sla_compliance])", "Taux de respect des échéances simulé"),
    ("Fact_Episode_Result", "Backlog Moyen Politique", "7. Politiques", "#,0.0",
     "AVERAGE(Fact_Episode_Result[avg_backlog])", "Backlog moyen simulé"),
    ("Fact_Episode_Result", "Overdue Backlog Politique", "7. Politiques", "#,0.0",
     "AVERAGE(Fact_Episode_Result[avg_overdue_backlog])", "Backlog en retard moyen simulé"),
    ("Fact_Episode_Result", "Cout Deplacement Politique", "7. Politiques", "#,0",
     "AVERAGE(Fact_Episode_Result[travel_cost])", "Coût de déplacement moyen"),
    ("Fact_Episode_Result", "Desequilibre de Charge", "7. Politiques", "0.000",
     "AVERAGE(Fact_Episode_Result[workload_imbalance])", "Coefficient de variation de la charge entre techniciens"),
    ("Fact_Episode_Result", "Improvement vs Baseline", "7. Politiques", "+0.0%;-0.0%",
     """VAR base = CALCULATE([Cout Moyen Politique], REMOVEFILTERS(Dim_Policy), Dim_Policy[policy_id] = "P3_PRIORITY")
RETURN DIVIDE(base - [Cout Moyen Politique], base)""",
     "Réduction relative du coût vs la règle Priorité (règle historique)"),
    ("Fact_Episode_Result", "Improvement vs Best Baseline", "7. Politiques", "+0.0%;-0.0%",
     """VAR best =
    MINX(
        FILTER(ALL(Dim_Policy[policy_id]), Dim_Policy[policy_id] <> "P5_ADP"),
        CALCULATE([Cout Moyen Politique])
    )
RETURN DIVIDE(best - [Cout Moyen Politique], best)""", "Réduction vs la meilleure politique de référence"),
    ("Fact_Episode_Result", "Backlog Reduction vs Baseline", "7. Politiques", "+0.0%;-0.0%",
     """VAR base = CALCULATE([Backlog Moyen Politique], REMOVEFILTERS(Dim_Policy), Dim_Policy[policy_id] = "P3_PRIORITY")
RETURN DIVIDE(base - [Backlog Moyen Politique], base)""", "Réduction relative du backlog moyen vs Priorité"),
    ("Fact_Episode_Result", "Worst Scenario Cost", "7. Politiques", "#,0",
     "MAXX(VALUES(Dim_Scenario[scenario_id]), [Cout Moyen Politique])", "Coût moyen du scénario le plus défavorable"),
    ("Fact_Episode_Result", "CVaR 90 Cout", "7. Politiques", "#,0",
     """VAR n = COUNTROWS(Fact_Episode_Result)
VAR k = MAX(1, ROUNDUP(n * 0.1, 0))
RETURN AVERAGEX(TOPN(k, Fact_Episode_Result, Fact_Episode_Result[total_cost], DESC), Fact_Episode_Result[total_cost])""",
     "Moyenne des 10 % d'épisodes les plus coûteux"),
    ("Fact_Daily_State", "Backlog Simule Moyen", "7. Politiques", "#,0.0", "AVERAGE(Fact_Daily_State[backlog])",
     "Trajectoire de backlog (moyenne des épisodes)"),
    ("Fact_Daily_State", "Cout Journalier Moyen", "7. Politiques", "#,0", "AVERAGE(Fact_Daily_State[cost_total])",
     "Coût moyen par jour simulé"),
    # Qualité réseau (NordicDat)
    ("Fact_QoS", "Debit DL Moyen (Mbit/s)", "8. QoS", "#,0.0", "AVERAGE(Fact_QoS[dl_mbps])", "Débit descendant moyen"),
    ("Fact_QoS", "Debit DL Median (Mbit/s)", "8. QoS", "#,0.0", "MEDIAN(Fact_QoS[dl_mbps])", "Débit descendant médian"),
    ("Fact_QoS", "Debit UL Moyen (Mbit/s)", "8. QoS", "#,0.00", "AVERAGE(Fact_QoS[ul_mbps])", "Débit montant moyen"),
    ("Fact_QoS", "Debit UL Median (Mbit/s)", "8. QoS", "#,0.00", "MEDIAN(Fact_QoS[ul_mbps])", "Débit montant médian"),
    ("Fact_QoS", "Latence Moyenne (ms)", "8. QoS", "#,0",
     "CALCULATE(AVERAGE(Fact_QoS[delay_ms]), Fact_QoS[delay_outlier] = FALSE())", "Ping moyen hors valeurs > 2 s"),
    ("Fact_QoS", "Latence Mediane (ms)", "8. QoS", "#,0", "MEDIAN(Fact_QoS[delay_ms])", "Ping médian"),
    ("Fact_QoS", "SINR Moyen (dB)", "8. QoS", "#,0.0", "AVERAGE(Fact_QoS[sinr])", "Rapport signal / interférence + bruit"),
    ("Fact_QoS", "Part Sans Service", "8. QoS", "0.00%",
     "DIVIDE(CALCULATE(COUNTROWS(Fact_QoS), Fact_QoS[no_service] = TRUE()), COUNTROWS(Fact_QoS))",
     "Part des mesures sans service"),
    ("Fact_QoS", "Mesures", "8. QoS", "#,0", "COUNTROWS(Fact_QoS)", "Nombre de mesures"),
]


def _dtype(table, col, s: pd.Series) -> str:
    if col in DATE_COLS or col in DATETIME_COLS:
        return "dateTime"
    if s.dtype == bool or set(s.dropna().unique()) <= {True, False} and s.dtype == object:
        return "boolean"
    if pd.api.types.is_bool_dtype(s):
        return "boolean"
    if pd.api.types.is_integer_dtype(s):
        return "int64"
    if pd.api.types.is_float_dtype(s):
        # colonnes entières avec valeurs manquantes
        nn = s.dropna()
        if len(nn) and (nn == nn.round()).all() and any(h in col for h in ("_order", "hour", "episode", "day", "n_")):
            return "int64"
        return "double"
    return "string"


def _summarize(col, dt):
    if dt in ("string", "boolean", "dateTime") or any(h in col for h in KEY_HINTS):
        return "none"
    return "sum"


def _schema():
    out = {}
    for t, (_, _, csv, keep) in TABLES.items():
        p = C.PROCESSED / csv
        df = pd.read_csv(p)
        cols = keep or list(df.columns)
        out[t] = [(c, _dtype(t, c, df[c])) for c in cols]
    return out


def _q(name):
    return f"'{name}'" if any(ch in name for ch in " .-()/%éèàùç'") else name


def m_postgres(t, cols):
    sch, tab, _, keep = TABLES[t]
    sel = ", ".join(f'"{c}"' for c, _ in cols)
    lines = ["let",
             "    Source = PostgreSQL.Database(PG_Server, PG_Database),",
             f'    Data = Source{{[Schema="{sch}", Item="{tab}"]}}[Data],',
             f"    Selection = Table.SelectColumns(Data, {{{sel}}})"]
    extra = _m_extra(t)
    lines[-1] += "," if extra else ""
    lines += extra
    lines += ["in", f"    {'Ajout' if extra else 'Selection'}"]
    return "\n".join(lines)


def _m_type(dt):
    return {"string": "type text", "int64": "Int64.Type", "double": "type number",
            "dateTime": "type datetime", "boolean": "type logical"}[dt]


def m_csv(t, cols):
    _, _, csv, _ = TABLES[t]
    path = csv.replace("/", "\\")
    types = ", ".join(f'{{"{c}", {_m_type(dt)}}}' for c, dt in cols)
    sel = ", ".join(f'"{c}"' for c, _ in cols)
    lines = ["let",
             f'    Source = Csv.Document(File.Contents(DataFolder & "\\{path}"), '
             '[Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),',
             "    Entetes = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),",
             f"    Selection = Table.SelectColumns(Entetes, {{{sel}}}),",
             '    Vides = Table.TransformColumns(Selection, {}, each if _ = "" then null else _),',
             '    Booleens = Table.TransformColumns(Vides, List.Transform(List.Select(Table.ColumnNames(Selection), '
             f'each List.Contains({{{", ".join(chr(34) + c + chr(34) for c, dt in cols if dt == "boolean")}}}, _)), '
             'each {_, (v) => if v = null then null else if v = "True" or v = "true" or v = "1" then true else false})),',
             f'    Types = Table.TransformColumnTypes(Booleens, {{{types}}}, "en-US")']
    extra = _m_extra(t, prev="Types")
    lines[-1] += "," if extra else ""
    lines += extra
    lines += ["in", f"    {'Ajout' if extra else 'Types'}"]
    return "\n".join(lines)


def _m_extra(t, prev="Selection"):
    """Petites transformations Power Query (préparation finale, cf. plan §5.2)."""
    if t == "Fact_Interventions":
        return [f'    Ajout = Table.AddColumn({prev}, "Tranche Retard", each if [lateness_h] = null then "Non clôturée" '
                'else if [lateness_h] <= 0 then "Dans les délais" else if [lateness_h] <= 24 then "Retard ≤ 24 h" '
                'else if [lateness_h] <= 72 then "Retard 1-3 j" else "Retard > 3 j", type text)']
    if t == "Dim_Site":
        return [f'    Ajout = Table.AddColumn({prev}, "Region Courte", each Text.BeforeDelimiter([region], "-"), type text)']
    return []


def tmdl(schema, source="postgres"):
    T = "\t"
    out = ["createOrReplace", ""]
    if source == "postgres":
        out += [f'{T}expression PG_Server = "localhost" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]', "",
                f'{T}expression PG_Database = "telecom_operations_db" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]', ""]
    else:
        out += [f'{T}expression DataFolder = "C:\\\\Telecom_Operations_Performance_BI\\\\data\\\\processed" '
                'meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]', ""]
    for t, cols in schema.items():
        out.append(f"{T}table {t}")
        if t == "Dim_Date":
            out.append(f"{T*2}dataCategory: Time")      # table de dates marquée
            out.append("")
        for c, dt in cols:
            out.append(f"{T*2}column {_q(c)}")
            out.append(f"{T*3}dataType: {dt}")
            if t == "Dim_Date" and c == "date":
                out.append(f"{T*3}isKey")
            if dt == "dateTime":
                out.append(f"{T*3}formatString: {'General Date' if c in DATETIME_COLS else 'dd/mm/yyyy'}")
            out.append(f"{T*3}summarizeBy: {_summarize(c, dt)}")
            out.append(f"{T*3}sourceColumn: {c}")
            if (t, c) in SORT_BY:
                out.append(f"{T*3}sortByColumn: {SORT_BY[(t, c)]}")
            out.append("")
        for extra_col, dt in (("Tranche Retard", "string"),) if t == "Fact_Interventions" else \
                (("Region Courte", "string"),) if t == "Dim_Site" else ():
            out += [f"{T*2}column {_q(extra_col)}", f"{T*3}dataType: {dt}", f"{T*3}summarizeBy: none",
                    f"{T*3}sourceColumn: {extra_col}", ""]
        for (mt, name, folder, fmt, expr, desc) in MEASURES:
            if mt != t:
                continue
            out.append(f"{T*2}/// {desc}")
            if "\n" in expr:
                # expression multi-lignes : bloc entre triples apostrophes inverses (syntaxe TMDL),
                # indentation par tabulations (Power BI refuse le mélange espaces / tabulations)
                out.append(f"{T*2}measure {_q(name)} = ```")
                for line in expr.split("\n"):
                    n = len(line) - len(line.lstrip(" "))
                    out.append(f"{T*4}{T * (n // 4)}{line.lstrip(' ')}")
                out.append(f"{T*4}```")
            else:
                out.append(f"{T*2}measure {_q(name)} = {expr}")
            out.append(f"{T*3}formatString: {fmt}")
            out.append(f"{T*3}displayFolder: {folder}")
            out.append("")
        m = m_postgres(t, cols) if source == "postgres" else m_csv(t, cols)
        out.append(f"{T*2}partition {t} = m")
        out.append(f"{T*3}mode: import")
        out.append(f"{T*3}source =")
        out += [f"{T*4}{line}" for line in m.split("\n")]
        out.append("")
    for i, (a, b, active) in enumerate(RELATIONSHIPS, 1):
        ta, ca = a.split(".")
        tb, cb = b.split(".")
        out.append(f"{T}relationship rel_{i:02d}_{ta}_{ca}")
        if not active:
            out.append(f"{T*2}isActive: false")
        out.append(f"{T*2}fromColumn: {ta}.{_q(ca)}")
        out.append(f"{T*2}toColumn: {tb}.{_q(cb)}")
        out.append("")
    # table de dates marquée
    return "\n".join(out)


def dax_file():
    lines = ["// =====================================================================",
             "// Mesures DAX — Telecom Operations Performance & BI (+ extension MDP-ADP)",
             "// Générées par tools/build_powerbi.py ; identiques à celles du script TMDL.",
             "// =====================================================================", ""]
    folder = None
    for (t, name, f, fmt, expr, desc) in MEASURES:
        if f != folder:
            lines += ["", f"// ---------------- {f} ----------------", ""]
            folder = f
        lines += [f"// {desc}  [table : {t} ; format : {fmt}]", f"{name} =", expr, ""]
    return "\n".join(lines)


def main():
    schema = _schema()
    (PB / "semantic_model_postgresql_v2.tmdl").write_text(tmdl(schema, "postgres"), encoding="utf-8")
    (PB / "semantic_model_csv_v2.tmdl").write_text(tmdl(schema, "csv"), encoding="utf-8")
    (PB / "dax_measures.dax").write_text(dax_file(), encoding="utf-8")
    for t, cols in schema.items():
        (PQ / f"{t}.pq").write_text(m_postgres(t, cols), encoding="utf-8")
        (PQ / f"{t}_csv.pq").write_text(m_csv(t, cols), encoding="utf-8")
    rows = [dict(table=t, measure=n, folder=f, format=fmt, description=d) for t, n, f, fmt, _, d in MEASURES]
    pd.DataFrame(rows).to_csv(PB / "measures_catalog.csv", index=False)
    print(f"{len(schema)} tables, {len(RELATIONSHIPS)} relations, {len(MEASURES)} mesures")


if __name__ == "__main__":
    main()
