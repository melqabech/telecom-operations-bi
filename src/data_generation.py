"""Bloc A + Bloc C : génération du jeu de données opérationnelles synthétique.

Le générateur ne tire pas les lignes « au hasard » : il simule l'activité
d'une entreprise de déploiement / maintenance télécom jour après jour.

* les demandes arrivent selon un processus de Poisson (jour de semaine, saison, région) ;
* une tournée d'affectation par heure ouvrée (8 h-16 h) répartit la file
  d'attente entre les techniciens compétents de la région (règle « métier
  actuelle » : priorité puis ancienneté) ; après 72 h d'attente, un technicien
  d'une autre région peut être mobilisé ;
* la durée réelle dépend de l'activité, de la complexité du site et du niveau
  du technicien ; une intervention peut déborder sur le jour ouvré suivant ;
* certaines interventions déclenchent une reprise (nouvelle intervention liée) ;
* des absences imprévues réduisent la capacité ; il n'y a pas d'astreinte le week-end.

Les règles de cohérence du plan (création < affectation < début < clôture,
dates absentes pour les interventions non clôturées, SLA plus courts pour les
priorités élevées...) sont donc respectées par construction. Des défauts de
qualité sont ensuite injectés dans l'export brut pour tester le pipeline de
nettoyage (voir ``inject_quality_defects``).

Toutes les valeurs sont des hypothèses de simulation (voir ``config.py``).
"""
from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import config as C

FIRST_NAMES = ["Youssef", "Mohamed", "Hamza", "Omar", "Anas", "Ayoub", "Mehdi", "Karim", "Rachid",
               "Soufiane", "Ilyas", "Hicham", "Zakaria", "Adil", "Nabil", "Salma", "Imane", "Khadija",
               "Sara", "Fatima-Zahra", "Hajar", "Meryem", "Othmane", "Reda", "Amine", "Badr", "Taha"]
LAST_NAMES = ["Alaoui", "Bennani", "El Idrissi", "Tazi", "Berrada", "Chraibi", "Fassi", "Benjelloun",
              "El Amrani", "Ouazzani", "Lahlou", "Sqalli", "Kettani", "Bouzidi", "Naciri", "Zouhair",
              "El Mansouri", "Haddad", "Rami", "Saidi", "Belkadi", "Moussaoui", "Ziani", "Hilali"]

# Compatibilité type de site -> poids des activités (ACT01..ACT05)
SITE_ACTIVITY = {
    "Macro site 4G/5G": [0.24, 0.26, 0.32, 0.00, 0.18],
    "Small cell": [0.28, 0.20, 0.34, 0.00, 0.18],
    "NRO fibre": [0.06, 0.22, 0.22, 0.38, 0.12],
    "Armoire PM fibre": [0.02, 0.18, 0.24, 0.46, 0.10],
    "POP / salle technique": [0.20, 0.30, 0.26, 0.04, 0.20],
}


def haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def road_km(lat1, lon1, lat2, lon2):
    """Distance routière approchée = distance à vol d'oiseau x 1,3 (+2 km de desserte)."""
    return 1.3 * haversine_km(lat1, lon1, lat2, lon2) + 2.0


# --------------------------------------------------------------------------
# Dimensions
# --------------------------------------------------------------------------

def build_dimensions(rng: np.random.Generator):
    # Sites
    regions = list(C.REGIONS)
    w = np.array([C.REGIONS[r][1] for r in regions])
    n_by_region = np.maximum(6, np.round(w * C.N_SITES)).astype(int)
    n_by_region[0] += C.N_SITES - n_by_region.sum()
    types = list(C.SITE_TYPES)
    type_p = np.array([C.SITE_TYPES[t][0] for t in types])
    rows, k = [], 1
    for reg, n in zip(regions, n_by_region):
        cities = C.REGIONS[reg][0]
        for _ in range(n):
            city, lat, lon = cities[rng.choice(len(cities), p=[0.5, 0.3, 0.2])]
            st = types[rng.choice(len(types), p=type_p)]
            rows.append(dict(
                site_id=f"S{k:03d}", site_name=f"{city[:3].upper()}-{k:03d}", region=reg, city=city,
                site_type=st, latitude=round(lat + rng.normal(0, 0.06), 5),
                longitude=round(lon + rng.normal(0, 0.06), 5),
                complexity=round(C.SITE_TYPES[st][1] * rng.uniform(0.9, 1.1), 3),
                commissioning_year=int(rng.integers(2008, 2025)),
                demand_weight=round(float(rng.gamma(4, 0.25)), 3)))
            k += 1
    sites = pd.DataFrame(rows)

    # Techniciens : chaque région couvre les 4 compétences (principale + secondaire)
    levels = list(C.LEVELS)
    lvl_p = [C.LEVELS[l][0] for l in levels]
    rows, k = [], 1
    for reg in regions:
        n = C.REGIONS[reg][2]
        city, lat, lon = C.REGIONS[reg][0][0]
        prim = (C.SKILLS * 3)[:n]
        rng.shuffle(prim)
        for i in range(n):
            p = prim[i]
            others = [s for s in C.SKILLS if s != p]
            # la fibre est une compétence rare : rarement en secondaire
            sp = np.array([0.15 if s == "Fibre" else 1.0 for s in others])
            sec = others[rng.choice(len(others), p=sp / sp.sum())]
            lvl = levels[rng.choice(3, p=lvl_p)]
            rows.append(dict(
                technician_id=f"T{k:02d}",
                technician_name=f"{FIRST_NAMES[rng.integers(len(FIRST_NAMES))]} "
                                f"{LAST_NAMES[rng.integers(len(LAST_NAMES))]}",
                team=f"Équipe {reg.split('-')[0]}", region=reg, base_city=city,
                base_lat=lat, base_lon=lon, level=lvl, skill_primary=p, skill_secondary=sec,
                daily_capacity_h=8.0, hourly_cost_mad=C.LEVELS[lvl][2],
                duration_multiplier=C.LEVELS[lvl][1],
                hire_date=(pd.Timestamp("2015-01-01") + pd.Timedelta(days=int(rng.integers(0, 3600)))).date()))
            k += 1
    techs = pd.DataFrame(rows)

    acts = pd.DataFrame([dict(activity_id=a, activity_name=v["name"], category=v["name"],
                              skill_required=v["skill"], planned_work=v["planned"],
                              mean_duration_h=v["duration_mean"], duration_cv=v["duration_cv"],
                              base_rework_probability=v["rework_p"], mean_materials_mad=v["materials"],
                              description=_ACT_DESC[a])
                         for a, v in C.ACTIVITIES.items()])
    return sites, techs, acts


_ACT_DESC = {
    "ACT01": "Pose et mise en service d'équipements radio (antennes, RRU, BBU)",
    "ACT02": "Visites planifiées : énergie, climatisation, batteries, contrôle site",
    "ACT03": "Dépannage suite à alarme ou incident client",
    "ACT04": "Tirage, raccordement et recette de liens fibre",
    "ACT05": "Remplacement de cartes, modules de transmission ou équipements défectueux",
}


# --------------------------------------------------------------------------
# Calendrier de travail
# --------------------------------------------------------------------------

def is_workday(ts: pd.Timestamp) -> bool:
    return ts.dayofweek < 5


def next_work_start(ts: pd.Timestamp) -> pd.Timestamp:
    """Premier instant ouvré >= ts."""
    d = ts.normalize()
    if is_workday(ts) and ts.hour < C.WORK_START_H:
        return d + pd.Timedelta(hours=C.WORK_START_H)
    if is_workday(ts) and ts < d + pd.Timedelta(hours=C.WORK_END_H):
        return ts
    d = d + pd.Timedelta(days=1)
    while d.dayofweek >= 5:
        d += pd.Timedelta(days=1)
    return d + pd.Timedelta(hours=C.WORK_START_H)


def add_work_hours(start: pd.Timestamp, hours: float, overtime_ok: float = 0.0):
    """Ajoute ``hours`` heures de travail à partir de ``start`` (8 h-17 h, lun-ven).

    Si le travail peut se terminer avant 17 h + ``overtime_ok``, il se termine le jour même
    (les heures après 17 h sont des heures supplémentaires) ; sinon il déborde sur le
    jour ouvré suivant. Retourne (fin, liste de segments (date, heures, heures_sup)).
    """
    segs = []
    t = start
    remaining = hours
    while True:
        day_end = t.normalize() + pd.Timedelta(hours=C.WORK_END_H)
        avail = max(0.0, (day_end - t).total_seconds() / 3600)
        if remaining <= avail + overtime_ok + 1e-9:
            ot = max(0.0, remaining - avail)
            segs.append((t.normalize(), remaining, ot))
            return t + pd.Timedelta(hours=remaining), segs
        segs.append((t.normalize(), avail, 0.0))
        remaining -= avail
        overtime_ok = 0.0
        t = next_work_start(day_end + pd.Timedelta(minutes=1))


# --------------------------------------------------------------------------
# Simulation de l'historique
# --------------------------------------------------------------------------

@dataclass(order=True)
class Arrival:
    created_at: pd.Timestamp
    seq: int
    info: dict = field(compare=False)


def _priority_for(rng, planned: bool) -> str:
    keys = list(C.PRIORITIES)
    p = np.array([C.PRIORITIES[k][3 if planned else 2] for k in keys])
    return keys[rng.choice(len(keys), p=p / p.sum())]


def _created_time(rng, day: pd.Timestamp, planned: bool) -> pd.Timestamp:
    if planned:
        h = rng.uniform(8, 18)
    else:  # profil horaire des incidents : plus fréquent en journée
        h = rng.choice(24, p=_HOURLY) + rng.uniform(0, 1)
    return day + pd.Timedelta(hours=float(h))


_h = np.array([1, 1, 1, 1, 1, 1.5, 2, 3, 4, 5, 5, 5, 4.5, 4.5, 5, 5, 4.5, 4, 3.5, 3, 2.5, 2, 1.5, 1.2])
_HOURLY = _h / _h.sum()


def simulate_history(sites, techs, acts, rng: np.random.Generator):
    regions = list(C.REGIONS)
    reg_w = np.array([C.REGIONS[r][1] for r in regions])
    site_by_region = {r: sites[sites.region == r].reset_index(drop=True) for r in regions}
    site_idx = sites.set_index("site_id")
    act_ids = list(C.ACTIVITIES)

    # ---- arrivées « primaires » (hors reprises) -------------------------
    heap: list[Arrival] = []
    seq = 0
    days = pd.date_range(C.START, C.END, freq="D")
    for d in days:
        lam = C.BASE_DAILY_ARRIVALS * C.DOW_FACTOR[d.dayofweek] * C.MONTH_FACTOR[d.month]
        for _ in range(rng.poisson(lam)):
            reg = regions[rng.choice(len(regions), p=reg_w)]
            ss = site_by_region[reg]
            s = ss.iloc[rng.choice(len(ss), p=(ss.demand_weight / ss.demand_weight.sum()).values)]
            a = act_ids[rng.choice(5, p=SITE_ACTIVITY[s.site_type])]
            planned = C.ACTIVITIES[a]["planned"]
            if d.dayofweek >= 5 and planned and rng.random() < 0.8:
                a, planned = "ACT03", False   # le week-end : surtout des incidents
            created = _created_time(rng, d, planned)
            heapq.heappush(heap, Arrival(created, seq, dict(site_id=s.site_id, activity_id=a,
                                                             priority=_priority_for(rng, planned),
                                                             parent=None)))
            seq += 1

    # ---- état des techniciens ---------------------------------------------
    T = techs.set_index("technician_id")
    tech_ids = list(T.index)
    busy_until = {t: C.START + pd.Timedelta(hours=C.WORK_START_H) for t in tech_ids}
    pos = {t: (T.at[t, "base_lat"], T.at[t, "base_lon"]) for t in tech_ids}
    skills = {t: {T.at[t, "skill_primary"], T.at[t, "skill_secondary"]} for t in tech_ids}
    # absences : imprévus journaliers + 2 semaines de congés par technicien
    absent = set()
    work_days = [d for d in days if d.dayofweek < 5]
    for t in tech_ids:
        for d in work_days:
            if rng.random() < C.ABSENCE_P:
                absent.add((t, d))
        k0 = rng.integers(0, len(work_days) - 10)
        for d in work_days[k0:k0 + 10]:
            absent.add((t, d))

    jobs: dict[str, dict] = {}
    queue: list[str] = []              # interventions créées non affectées
    segments = []                      # (tech, date, work_h, travel_h, overtime_h)
    job_counter = 0

    def release_arrivals(until: pd.Timestamp):
        nonlocal job_counter
        while heap and heap[0].created_at <= until:
            arr = heapq.heappop(heap)
            if arr.created_at > C.AS_OF:
                continue
            job_counter += 1
            jid = f"INT{job_counter:06d}"
            info = arr.info
            act = C.ACTIVITIES[info["activity_id"]]
            site = site_idx.loc[info["site_id"]]
            sla_h = C.PRIORITIES[info["priority"]][1] * (C.PLANNED_SLA_MULT if act["planned"] else 1)
            est = max(0.5, round(act["duration_mean"] * site.complexity * 2) / 2)
            # travaux planifiés : date de réalisation souhaitée (planning) avant laquelle on n'intervient pas
            earliest = arr.created_at
            if act["planned"] and info["priority"] in ("P3", "P4"):
                earliest = arr.created_at + pd.Timedelta(hours=float(rng.uniform(0.15, 0.6)) * sla_h)
            cancel_at = (arr.created_at + pd.Timedelta(hours=float(rng.exponential(60))))
            jobs[jid] = dict(
                intervention_id=jid, site_id=info["site_id"], activity_id=info["activity_id"],
                region=site.region, priority=info["priority"], created_at=arr.created_at,
                sla_deadline=arr.created_at + pd.Timedelta(hours=sla_h), estimated_duration=est,
                parent_intervention_id=info["parent"], planned_start=earliest, technician_id=None, assigned_at=None,
                started_at=None, completed_at=None, cancelled_at=None, actual_duration=None,
                travel_km=None, travel_h=None, overtime_h=0.0, cross_region=False,
                cancel_at=cancel_at if rng.random() < C.CANCEL_P else None)
            queue.append(jid)

    def dispatch(now: pd.Timestamp, allow_next_day: bool):
        # annulations survenues avant l'affectation
        for jid in list(queue):
            j = jobs[jid]
            if j["cancel_at"] is not None and j["cancel_at"] <= now:
                j["cancelled_at"] = j["cancel_at"]
                queue.remove(jid)
        if not is_workday(now):
            return
        day = now.normalize()
        order = sorted(queue, key=lambda q: (jobs[q]["priority"], jobs[q]["created_at"]))
        limit_same_day = day + pd.Timedelta(hours=C.WORK_END_H - 1)
        nxt = next_work_start(day + pd.Timedelta(hours=C.WORK_END_H + 0.1))
        for jid in order:
            j = jobs[jid]
            if j["planned_start"] > now + pd.Timedelta(hours=12):
                continue
            act = C.ACTIVITIES[j["activity_id"]]
            site = site_idx.loc[j["site_id"]]
            waited_h = (now - j["created_at"]).total_seconds() / 3600
            best = None
            for t in tech_ids:
                if act["skill"] not in skills[t] or (t, day) in absent:
                    continue
                same = T.at[t, "region"] == j["region"]
                if not same and waited_h < 72:
                    continue
                free = max(busy_until[t], now)
                km = road_km(pos[t][0], pos[t][1], site.latitude, site.longitude)
                th = km / C.TRAVEL_SPEED_KMH
                start = next_work_start(free + pd.Timedelta(hours=th))
                late_ok = j["priority"] == "P1"
                horizon = limit_same_day + pd.Timedelta(hours=1) if late_ok else \
                    min(limit_same_day, now + pd.Timedelta(hours=C.DISPATCH_LOOKAHEAD_H))
                if start > horizon:
                    # dernière tournée : pré-affectation pour le lendemain matin
                    if not allow_next_day or start.normalize() > nxt.normalize() \
                            or start > nxt + pd.Timedelta(hours=C.DISPATCH_LOOKAHEAD_H):
                        continue
                if (t, start.normalize()) in absent:
                    continue
                key = (start + pd.Timedelta(hours=0 if same else 4), km)
                if best is None or key < best[0]:
                    best = (key, t, start, km, th, same)
            if best is None:
                continue
            _, t, start, km, th, same = best
            dur = j["estimated_duration"] * T.at[t, "duration_multiplier"] * \
                float(rng.lognormal(-0.5 * math.log(1 + act["duration_cv"] ** 2),
                                    math.sqrt(math.log(1 + act["duration_cv"] ** 2))))
            dur = round(max(0.25, dur), 2)
            ot_ok = C.MAX_OVERTIME_H if j["priority"] == "P1" else 0.5
            end, segs = add_work_hours(start, dur, ot_ok)
            travel_day = start.normalize()
            segments.append((t, travel_day, 0.0, th, 0.0))
            for (sd, wh, ot) in segs:
                segments.append((t, sd, wh, 0.0, ot))
            j.update(technician_id=t, assigned_at=now + pd.Timedelta(minutes=float(rng.uniform(1, 25))),
                     started_at=start, completed_at=end, actual_duration=dur, travel_km=round(km, 1),
                     travel_h=round(th, 2), overtime_h=round(sum(s[2] for s in segs), 2),
                     cross_region=not same)
            if j["assigned_at"] > start:
                j["assigned_at"] = start - pd.Timedelta(minutes=5)
            busy_until[t] = end
            pos[t] = (site.latitude, site.longitude)
            queue.remove(jid)
            # reprise éventuelle
            lvl_f = {"Junior": 1.5, "Confirmé": 1.0, "Senior": 0.6}[T.at[t, "level"]]
            p_rw = min(0.6, act["rework_p"] * lvl_f * site.complexity * (1.3 if dur > 1.4 * j["estimated_duration"] else 1.0))
            j["rework_flag"] = bool(rng.random() < p_rw)
            if j["rework_flag"]:
                nonlocal_seq[0] += 1
                created = end + pd.Timedelta(hours=float(rng.gamma(2.0, 30.0)))
                a2 = j["activity_id"] if j["activity_id"] in ("ACT03", "ACT05") else "ACT03"
                heapq.heappush(heap, Arrival(created, 10**7 + nonlocal_seq[0],
                                             dict(site_id=j["site_id"], activity_id=a2, priority="P2",
                                                  parent=jid)))
        # retour des techniciens à leur base en fin de journée
        if now.hour >= 13:
            for t in tech_ids:
                pos[t] = (T.at[t, "base_lat"], T.at[t, "base_lon"])

    nonlocal_seq = [0]
    for d in pd.date_range(C.START, C.END + pd.Timedelta(days=1), freq="D"):
        for h in C.DISPATCH_HOURS:
            now = d + pd.Timedelta(hours=h)
            if now > C.AS_OF:
                break
            release_arrivals(now)
            dispatch(now, allow_next_day=(h == C.DISPATCH_HOURS[-1]))
    release_arrivals(C.AS_OF)

    df = pd.DataFrame(jobs.values())
    df["rework_flag"] = df.get("rework_flag", False)
    df["rework_flag"] = df["rework_flag"].fillna(False).astype(bool)
    seg = pd.DataFrame(segments, columns=["technician_id", "date", "work_h", "travel_h", "overtime_h"])
    return df, seg, absent


def finalize_status(df: pd.DataFrame, techs: pd.DataFrame, acts: pd.DataFrame, sites: pd.DataFrame,
                    rng: np.random.Generator) -> pd.DataFrame:
    """Statut observé à la date d'extraction AS_OF et coût de l'intervention."""
    df = df.copy()
    asof = C.AS_OF
    for c in ("assigned_at", "started_at", "completed_at", "cancelled_at"):
        df[c] = pd.to_datetime(df[c])
        df.loc[df[c] > asof, c] = pd.NaT
    last_round = asof.normalize() + pd.Timedelta(hours=C.DISPATCH_HOURS[-1])
    status = np.select(
        [df.cancelled_at.notna(), df.completed_at.notna(), df.started_at.notna(),
         df.assigned_at.notna(), df.created_at > last_round],
        ["Annulée", "Clôturée", "En cours", "Affectée", "Créée"], default="En attente d'affectation")
    df["status"] = status
    open_mask = df.status.isin(["En cours", "Affectée"])
    # la durée réelle n'est connue qu'à la clôture
    df.loc[df.status != "Clôturée", ["actual_duration", "overtime_h"]] = [np.nan, 0.0]
    df.loc[df.status.isin(["Créée", "En attente d'affectation", "Annulée"]),
           ["technician_id", "travel_km", "travel_h"]] = None
    df["rework_flag"] = df.rework_flag & (df.status == "Clôturée")
    # reprises dont la nouvelle intervention n'est pas encore créée : on garde le flag (constaté par le client)
    # coût : main d'oeuvre + déplacement + matériel
    T = techs.set_index("technician_id")
    rate = df.technician_id.map(T.hourly_cost_mad)
    mat_mean = df.activity_id.map(acts.set_index("activity_id").mean_materials_mad)
    mat = mat_mean * rng.lognormal(-0.125, 0.5, len(df))
    labour = rate * (df.actual_duration + df.overtime_h * (C.OVERTIME_PREMIUM - 1))
    travel = df.travel_km * C.COST_PER_KM + rate * df.travel_h
    df["cost"] = (labour + travel + mat).round(2)
    df.loc[df.status != "Clôturée", "cost"] = np.nan
    df["updated_at"] = df[["created_at", "assigned_at", "started_at", "completed_at", "cancelled_at"]].max(axis=1)
    keep = ["intervention_id", "site_id", "technician_id", "activity_id", "created_at", "assigned_at",
            "started_at", "completed_at", "cancelled_at", "sla_deadline", "priority", "status",
            "planned_start", "estimated_duration", "actual_duration", "travel_km", "travel_h", "overtime_h", "cost",
            "rework_flag", "parent_intervention_id", "cross_region", "updated_at"]
    _ = open_mask
    return df[keep].sort_values("created_at").reset_index(drop=True)


# --------------------------------------------------------------------------
# Snapshots historiques et données de ressources (bloc C)
# --------------------------------------------------------------------------

def backlog_snapshots(df: pd.DataFrame, sites: pd.DataFrame) -> pd.DataFrame:
    """Photographie quotidienne (23 h 59) du backlog par site, telle qu'un système
    de gestion l'aurait enregistrée chaque soir."""
    days = pd.date_range(C.START, C.AS_OF.normalize(), freq="D")
    created = df.created_at.values
    closed = df.completed_at.fillna(df.cancelled_at).fillna(pd.Timestamp("2100-01-01")).values
    deadline = df.sla_deadline.values
    site = df.site_id.values
    prio = df.priority.values
    unassigned_until = df.assigned_at.fillna(df.cancelled_at).fillna(pd.Timestamp("2100-01-01")).values
    out = []
    for d in days:
        eod = np.datetime64(d + pd.Timedelta(hours=23, minutes=59))
        if d == C.AS_OF.normalize():
            eod = np.datetime64(C.AS_OF)
        m = (created <= eod) & (closed > eod)
        if not m.any():
            continue
        age = (eod - created[m]) / np.timedelta64(1, "D")
        bucket = pd.cut(age, C.BACKLOG_AGE_BINS, labels=C.BACKLOG_AGE_LABELS, include_lowest=True, right=True)
        tmp = pd.DataFrame(dict(site_id=site[m], overdue=deadline[m] < eod, bucket=bucket,
                                high=np.isin(prio[m], ["P1", "P2"]), unassigned=unassigned_until[m] > eod,
                                age=age))
        g = tmp.groupby("site_id")
        agg = pd.DataFrame(dict(open_interventions=g.size(), overdue_interventions=g.overdue.sum(),
                                open_high_priority=g.high.sum(), unassigned_interventions=g.unassigned.sum(),
                                avg_age_days=g.age.mean().round(2)))
        bk = tmp.pivot_table(index="site_id", columns="bucket", values="age", aggfunc="count",
                             observed=False).reindex(columns=C.BACKLOG_AGE_LABELS).fillna(0)
        bk.columns = ["age_0_2", "age_3_7", "age_8_14", "age_15_plus"]
        agg = agg.join(bk).reset_index()
        agg.insert(0, "snapshot_date", d.date())
        out.append(agg)
    snap = pd.concat(out, ignore_index=True)
    for c in ["overdue_interventions", "open_high_priority", "unassigned_interventions",
              "age_0_2", "age_3_7", "age_8_14", "age_15_plus"]:
        snap[c] = snap[c].astype(int)
    return snap


def technician_daily(seg: pd.DataFrame, techs: pd.DataFrame, absent: set) -> pd.DataFrame:
    days = [d for d in pd.date_range(C.START, C.AS_OF.normalize(), freq="D") if d.dayofweek < 5]
    grid = pd.MultiIndex.from_product([techs.technician_id, days], names=["technician_id", "date"]).to_frame(index=False)
    s = seg.groupby(["technician_id", "date"]).sum().reset_index()
    out = grid.merge(s, on=["technician_id", "date"], how="left").fillna(0.0)
    out["available"] = [0 if (t, d) in absent else 1 for t, d in zip(out.technician_id, out.date)]
    out["capacity_h"] = 8.0 * out.available
    out["utilisation"] = np.where(out.capacity_h > 0, (out.work_h + out.travel_h) / out.capacity_h, np.nan)
    out["date"] = out.date.dt.date
    return out.round(3)


# --------------------------------------------------------------------------
# Défauts de qualité injectés dans l'export brut
# --------------------------------------------------------------------------

def inject_quality_defects(df: pd.DataFrame, sites: pd.DataFrame, rng: np.random.Generator):
    raw = df.copy()
    n = len(raw)
    log = {}
    idx = lambda frac, pool=None: rng.choice(pool if pool is not None else raw.index,
                                             size=max(1, int(frac * n)), replace=False)
    closed = raw.index[raw.status == "Clôturée"]
    openi = raw.index[raw.status.isin(["En cours", "Affectée", "En attente d'affectation"])]
    # 1. clôturée sans date de clôture
    i = idx(0.004, closed); raw.loc[i, "completed_at"] = pd.NaT; log["closed_missing_completed_at"] = len(i)
    # 2. dates inversées (clôture < création)
    i = idx(0.003, np.setdiff1d(closed, i))
    raw.loc[i, ["created_at", "completed_at"]] = raw.loc[i, ["completed_at", "created_at"]].values
    log["completed_before_created"] = len(i)
    # 3. technicien inexistant
    i = idx(0.002, closed); raw.loc[i, "technician_id"] = "T99"; log["unknown_technician"] = len(i)
    # 4. durée négative
    i = idx(0.002, closed); raw.loc[i, "actual_duration"] = -raw.loc[i, "actual_duration"]; log["negative_duration"] = len(i)
    # 5. statut non clôturé avec date de clôture renseignée (statut non mis à jour)
    i = idx(0.003, closed); raw.loc[i, "status"] = "En cours"; log["stale_status_with_completed_at"] = len(i)
    # 6. ouverte avec une date de clôture fantaisiste (saisie erronée future)
    i = idx(0.002, openi)
    raw.loc[i, "completed_at"] = C.AS_OF + pd.Timedelta(days=30); log["open_with_future_completed_at"] = len(i)
    # 7. coût manquant
    i = idx(0.005, closed); raw.loc[i, "cost"] = np.nan; log["missing_cost"] = len(i)
    # 8. orthographe des statuts
    variants = {"Clôturée": ["Cloturee", "clôturée", "CLOTUREE ", " Clôturée"], "Annulée": ["Annulee", "annulée"],
                "En cours": ["en cours", "EN COURS"]}
    k = 0
    for s, vs in variants.items():
        m = raw.index[raw.status == s]
        j = rng.choice(m, size=int(0.03 * len(m)), replace=False)
        raw.loc[j, "status"] = rng.choice(vs, size=len(j)); k += len(j)
    log["status_spelling_variants"] = k
    # 9. doublons exacts et doublons avec mise à jour ultérieure
    d1 = raw.loc[idx(0.010)].copy(); log["exact_duplicates"] = len(d1)
    d2 = raw.loc[idx(0.003, closed)].copy()
    d2["updated_at"] = d2["updated_at"] - pd.Timedelta(days=2)   # ancienne version de la ligne
    d2["status"] = "En cours"; d2["completed_at"] = pd.NaT; d2["actual_duration"] = np.nan; d2["cost"] = np.nan
    log["outdated_versions"] = len(d2)
    # 10. date de création dans le futur (erreur d'horloge)
    i = idx(0.0005); raw.loc[i, "created_at"] = C.AS_OF + pd.Timedelta(days=400); log["created_in_future"] = len(i)
    raw = pd.concat([raw, d1, d2], ignore_index=True).sample(frac=1.0, random_state=1).reset_index(drop=True)
    # formats texte (export CSV : dates au format ISO, booléens 0/1)
    raw["rework_flag"] = raw.rework_flag.astype(int)
    raw["cross_region"] = raw.cross_region.astype(int)

    sites_raw = sites.copy()
    j = rng.choice(sites_raw.index, size=6, replace=False)
    sites_raw.loc[j, "region"] = sites_raw.loc[j, "region"].str.lower() + " "
    log["site_region_spelling"] = len(j)
    return raw, sites_raw, log


def main():
    rng = np.random.default_rng(C.SEED)
    sites, techs, acts = build_dimensions(rng)
    hist, seg, absent = simulate_history(sites, techs, acts, rng)
    df = finalize_status(hist, techs, acts, sites, rng)
    snap = backlog_snapshots(df, sites)
    tday = technician_daily(seg, techs, absent)
    raw, sites_raw, log = inject_quality_defects(df, sites, rng)
    raw.to_csv(C.SYNTH / "raw_interventions.csv", index=False)
    sites_raw.drop(columns=["demand_weight"]).to_csv(C.SYNTH / "raw_sites.csv", index=False)
    techs.to_csv(C.SYNTH / "raw_technicians.csv", index=False)
    acts.to_csv(C.SYNTH / "raw_activities.csv", index=False)
    snap.to_csv(C.SYNTH / "raw_backlog_snapshot.csv", index=False)
    tday.to_csv(C.SYNTH / "raw_technician_daily.csv", index=False)
    pd.Series(log, name="n_injected").to_csv(C.TAB / "injected_defects.csv")
    print(f"{len(df)} interventions simulées, {len(raw)} lignes exportées ; statuts :")
    print(df.status.value_counts().to_string())
    return df


if __name__ == "__main__":
    main()
