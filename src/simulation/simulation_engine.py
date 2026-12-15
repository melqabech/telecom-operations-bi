"""Moteur de simulation opérationnelle dynamique (une période = un jour ouvré).

Cycle quotidien (plan Extension §8 bis.2) :
1. observation du backlog visible et des techniciens disponibles (absences tirées le matin) ;
2. décision : plan d'affectation fourni par la politique (``policy.plan(sim)``) ;
3. réalisation : durées réelles aléatoires, débordement éventuel sur le lendemain (job en cours),
   heures supplémentaires limitées ;
4. arrivées de la journée : les P1 arrivées en cours de journée sont prises en charge par un
   technicien compétent de la région s'il lui reste de la capacité (règle réactive commune à
   toutes les politiques) ; les autres demandes rejoignent le backlog du lendemain ;
5. reprises : une intervention terminée peut générer une nouvelle intervention quelques jours plus tard ;
6. coûts de fin de journée et passage au jour suivant.

Reproductibilité et comparaison équitable : chaque intervention reçoit, à sa création, sa
durée réelle, sa variable de reprise et son temps de trajet (nombres aléatoires communs) ;
les arrivées et les absences sont tirées dans des flux séparés. Deux politiques testées
avec la même graine voient donc exactement la même demande et les mêmes aléas.
"""
from __future__ import annotations

import json
import math

import numpy as np

from .. import config as C
from ..mdp.cost_function import BASE, CostWeights
from .scenario_generator import HORIZON_DAYS, WARMUP_DAYS, Scenario

PRIO_IDX = {"P1": 0, "P2": 1, "P3": 2, "P4": 3}
SKILLS = ["Radio", "Énergie", "Fibre", "Transmission"]
SKILL_IDX = {s: i for i, s in enumerate(SKILLS)}
from .. import config as _cfg
WORK_H = _cfg.SIM_DAY_HOURS
OT_MAX = (2.0, 1.5, 0.5, 0.5)   # heures sup. tolérées pour finir une intervention, par priorité
INTRADAY_SHARE = 0.55           # part des demandes arrivant pendant la journée ouvrée
SPEED_KMH = 55.0
INTRA_KM_PER_H = 50.0


class Job:
    __slots__ = ("jid", "region", "skill", "act", "prio", "planned", "arr", "deadline", "est", "true",
                 "rework_u", "travel", "breached", "remaining", "parent", "done_day", "intraday")

    def __init__(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)
        self.breached = False
        self.remaining = None   # heures restantes (temps technicien) si commencée
        self.done_day = None


class Tech:
    __slots__ = ("idx", "tid", "region", "skills", "mult", "level", "carry", "absent", "used", "loc")

    def __init__(self, idx, tid, region, skills, mult, level):
        self.idx, self.tid, self.region, self.skills, self.mult, self.level = idx, tid, region, skills, mult, level
        self.carry = None
        self.absent = False
        self.used = 0.0
        self.loc = region          # région où se trouve le technicien (il peut enchaîner sur place)


def load_params():
    return json.load(open(C.PROCESSED / "sim_parameters.json", encoding="utf-8"))


def load_techs():
    import pandas as pd
    return pd.read_csv(C.PROCESSED / "dim_technician.csv")


class Simulator:
    def __init__(self, params: dict, techs_df, scenario: Scenario, seed: int,
                 weights: CostWeights = BASE, warmup: int = WARMUP_DAYS, horizon: int = HORIZON_DAYS):
        self.p, self.sc, self.seed, self.w = params, scenario, seed, weights
        self.regions = params["regions"]
        self.R = len(self.regions)
        self.warmup, self.horizon = warmup, horizon
        self.T = warmup + horizon
        # techniciens
        self.techs = []
        for i, r in enumerate(techs_df.itertuples()):
            sk = {SKILL_IDX[r.skill_primary], SKILL_IDX[r.skill_secondary]}
            if scenario.extra_skill and scenario.extra_skill[0] == r.technician_id:
                sk.add(SKILL_IDX[scenario.extra_skill[1]])
            self.techs.append(Tech(i, r.technician_id, self.regions.index(r.region), frozenset(sk),
                                   float(r.duration_multiplier), r.level))
        self.by_region_skill = {(r, s): [t for t in self.techs if t.region == r and s in t.skills]
                                for r in range(self.R) for s in range(4)}
        self.by_skill = {s: [t for t in self.techs if s in t.skills] for s in range(4)}
        self.skilled_capacity = {(r, s): WORK_H * len(v) for (r, s), v in self.by_region_skill.items()}
        self.total_capacity = WORK_H * len(self.techs)
        # paramètres
        self.lam = np.array(params["arrival_rate"]) * scenario.arrival_mult      # [dow][region]
        self.absence_p = scenario.absence_p if scenario.absence_p is not None else params["absence_p"]
        self.cross_h = np.zeros((self.R, self.R))
        self.cross_km = np.zeros((self.R, self.R))
        for a in range(self.R):
            for b in range(self.R):
                if a != b:
                    km = params["travel_cross_km"].get(f"{self.regions[a]}|{self.regions[b]}")
                    if km is None:
                        km = params["travel_cross_km"].get(f"{self.regions[b]}|{self.regions[a]}", 350.0)
                    self.cross_km[a, b] = km
                    self.cross_h[a, b] = min(5.0, km / SPEED_KMH)
        self._mix = {}
        for r, reg in enumerate(self.regions):
            keys = list(params["mix"][reg])
            w = np.array([params["mix"][reg][k] for k in keys])
            pr = np.array([k.split("|")[1] for k in keys])
            w = np.where(np.isin(pr, ["P1", "P2"]), w * scenario.urgent_share_mult, w)
            self._mix[r] = (keys, w / w.sum())
        self.sla = {k: int(v) for k, v in params["sla_workdays"].items()}
        self.rework = params["rework"]
        # flux aléatoires séparés (nombres aléatoires communs entre politiques)
        ss = np.random.SeedSequence(seed)
        s_arr, s_abs, s_job = ss.spawn(3)
        self.rng_abs = np.random.default_rng(s_abs)
        self.job_seed = s_job
        self._pregenerate_arrivals(np.random.default_rng(s_arr))
        self.absence_draws = self.rng_abs.random((self.T + 5, len(self.techs)))
        # état
        self.day = 0
        self.backlog: list[Job] = []
        self.pending: dict[int, list[Job]] = {}      # arrivées futures (reprises)
        self.completed: list[Job] = []
        self.log: list[dict] = []
        self.decisions: list[tuple] = []
        self.next_jid = 10_000_000

    # ------------------------------------------------------------------
    def _new_job(self, rng, region, day, intraday, act=None, prio=None, parent=None, jid=None):
        keys, w = self._mix[region]
        if act is None:
            act, prio = keys[rng.choice(len(keys), p=w)].split("|")
        planned = bool(self.p["planned"][act])
        e = self.p["estimate"][act]
        est = max(0.5, round(rng.normal(e["mean"], e["std"]) * 2) / 2)
        d = self.p["duration"][act]
        sigma = d["sigma"] * self.sc.duration_cv_mult
        ratio = d["scale"] * math.exp(sigma * rng.standard_normal()) * \
            math.exp(0.5 * (d["sigma"] ** 2 - sigma ** 2))          # même moyenne, variance accrue
        true = max(0.25, est * ratio * self.sc.duration_mult)
        sla = self.sla[f"{int(planned)}|{prio}"]
        deadline = day + sla - (0 if intraday else 1)
        travel = float(np.clip(rng.lognormal(math.log(0.5), 0.6), 0.1, 3.0))
        return Job(jid=jid if jid is not None else -1, region=region, skill=SKILL_IDX[self.p["skill"][act]],
                   act=act, prio=PRIO_IDX[prio], planned=planned, arr=day, deadline=deadline, est=est,
                   true=true, rework_u=float(rng.random()), travel=travel, parent=parent, intraday=intraday)

    def _pregenerate_arrivals(self, rng):
        self.arrivals_overnight = {}
        self.arrivals_intraday = {}
        jid = 0
        disp = self.p["arrival_dispersion"]
        for t in range(self.T + 2):
            dow = t % 5
            on, intra = [], []
            for r, reg in enumerate(self.regions):
                lam = self.lam[dow][r]
                v = max(0.0, (disp[reg] - 1.0) / max(lam, 1e-6))   # mélange Gamma-Poisson (surdispersion)
                mult = rng.gamma(1 / v, v) if v > 1e-6 else 1.0
                for _ in range(rng.poisson(lam * mult)):
                    intraday = rng.random() < INTRADAY_SHARE
                    j = self._new_job(rng, r, t, intraday, jid=jid)
                    jid += 1
                    (intra if intraday else on).append(j)
            self.arrivals_overnight[t] = on
            self.arrivals_intraday[t] = intra

    # ------------------------------------------------------------------
    def need_hours(self, job: Job, tech: Tech, loc: int | None = None) -> float:
        loc = tech.loc if loc is None else loc
        tr = job.travel if loc == job.region else self.cross_h[job.region, loc]
        work = job.remaining if job.remaining is not None else job.est * tech.mult
        return tr + work

    def available_techs(self):
        return [t for t in self.techs if not t.absent]

    def slack(self, job: Job) -> int:
        return job.deadline - self.day

    # ------------------------------------------------------------------
    def start_day(self):
        t = self.day
        self.backlog.extend(self.arrivals_overnight.get(t, []))
        self.backlog.extend(self.pending.pop(t, []))
        for k, tech in enumerate(self.techs):
            tech.absent = self.absence_draws[t, k] < self.absence_p
            tech.used = 0.0
            tech.loc = tech.carry.region if tech.carry is not None else tech.region
            if tech.absent and tech.carry is not None:     # le job en cours retourne au backlog
                self.backlog.append(tech.carry)
                tech.carry = None

    def _travel_cost(self, job, tech, loc: int | None = None):
        loc = tech.loc if loc is None else loc
        if loc == job.region:
            h, km = job.travel, job.travel * INTRA_KM_PER_H
        else:
            h, km = self.cross_h[job.region, loc], self.cross_km[job.region, loc]
        return h, h * self.w.hourly_cost + km * self.w.cost_per_km

    def _work(self, tech: Tech, job: Job, costs: dict, started_today: bool = True) -> bool:
        """Réalise (ou commence) ``job`` avec ``tech``. Retourne True si l'intervention est terminée."""
        if started_today:
            h, c = self._travel_cost(job, tech)
            tech.used += h
            costs["travel"] += c
            tech.loc = job.region
        actual = job.remaining if job.remaining is not None else job.true * tech.mult
        left = WORK_H - tech.used
        if actual <= left + OT_MAX[job.prio]:
            ot = max(0.0, actual - left)
            tech.used += actual
            costs["overtime"] += ot * self.w.hourly_cost * self.w.overtime_premium
            costs["overtime_h"] += ot
            job.remaining = None
            self._complete(job, tech, costs)
            return True
        done = max(0.0, left)
        job.remaining = actual - done
        tech.used = WORK_H
        tech.carry = job
        return False

    def _complete(self, job: Job, tech: Tech, costs: dict):
        job.done_day = self.day
        self.completed.append(job)
        costs["completed"] += 1
        p = self.rework.get(f"{job.act}|{tech.level}", 0.08)
        overrun = job.true * tech.mult > 1.4 * job.est * tech.mult
        if job.rework_u < min(0.6, p * (1.3 if overrun else 1.0)):
            costs["rework"] += self.w.rework_fixed
            costs["reworks"] += 1
            rng = np.random.default_rng([self.seed, 7, abs(job.jid) % (2 ** 31)])
            delay = 1 + int(rng.geometric(0.45))
            act = job.act if job.act in ("ACT03", "ACT05") else "ACT03"
            self.next_jid += 1
            nj = self._new_job(rng, job.region, self.day + delay, False, act=act, prio="P2",
                               parent=job.jid, jid=self.next_jid)
            self.pending.setdefault(self.day + delay, []).append(nj)

    def step(self, plan: dict, record_decisions: bool = False):
        """Exécute la journée ``self.day`` avec ``plan`` : {indice technicien: [jobs dans l'ordre]}."""
        t = self.day
        costs = dict(travel=0.0, overtime=0.0, overtime_h=0.0, rework=0.0, reworks=0, completed=0,
                     late=0.0, backlog=0.0, breaches=0)
        planned_ids = set()
        for jobs in plan.values():
            for j in jobs:
                planned_ids.add(id(j))
        self.backlog = [j for j in self.backlog if id(j) not in planned_ids]
        returned = []
        for tech in self.techs:
            if tech.absent:
                continue
            if tech.carry is not None:
                job, tech.carry = tech.carry, None
                self._work(tech, job, costs, started_today=False)
            for j in plan.get(tech.idx, []):
                if tech.carry is not None or WORK_H - tech.used < 0.5:
                    returned.append(j)          # non commencée : retour au backlog
                    continue
                if record_decisions:
                    self.decisions.append((t, j.jid, tech.tid, j.act, j.prio, self.regions[j.region],
                                           self.regions[tech.region], j.deadline - t,
                                           round(self.need_hours(j, tech), 2)))
                self._work(tech, j, costs)
        self.backlog.extend(returned)
        # arrivées en cours de journée : prise en charge réactive des P1
        intraday = self.arrivals_intraday.get(t, [])
        for j in intraday:
            served = False
            if j.prio == 0:
                cands = [k for k in self.by_region_skill[(j.region, j.skill)]
                         if not k.absent and k.carry is None and WORK_H - k.used >= self.need_hours(j, k)]
                if cands:
                    k = max(cands, key=lambda x: WORK_H - x.used)
                    self._work(k, j, costs)
                    served = True
            if not served:
                self.pending.setdefault(t + 1, []).append(j)
        # coûts de fin de journée sur les interventions ouvertes
        open_jobs = self.backlog + [k.carry for k in self.techs if k.carry is not None] + \
            [j for j in self.pending.get(t + 1, []) if j.arr == t and j.intraday]
        overdue = 0
        for j in open_jobs:
            costs["backlog"] += self.w.holding_per_day
            if t >= j.deadline + 1 or (t > j.deadline):
                overdue += 1
                costs["late"] += self.w.late_per_day[j.prio]
                if not j.breached:
                    j.breached = True
                    costs["late"] += self.w.breach[j.prio]
                    costs["breaches"] += 1
        avail = [k for k in self.techs if not k.absent]
        used = np.array([k.used for k in avail]) if avail else np.zeros(1)
        total = costs["travel"] + costs["overtime"] + costs["rework"] + costs["late"] + costs["backlog"]
        self.log.append(dict(
            day=t, backlog=len(open_jobs), urgent_backlog=sum(j.prio <= 1 for j in open_jobs),
            overdue_backlog=overdue, near_deadline=sum(0 <= j.deadline - t - 1 <= 1 for j in open_jobs),
            available_techs=len(avail),
            arrivals=len(self.arrivals_overnight.get(t, [])) + len(intraday),
            completed=costs["completed"], utilisation=float(used.sum() / (WORK_H * max(1, len(avail)))),
            imbalance=float(used.std() / max(used.mean(), 1e-6)), cost_total=total, cost_late=costs["late"],
            cost_backlog=costs["backlog"], cost_travel=costs["travel"], cost_overtime=costs["overtime"],
            cost_rework=costs["rework"], overtime_h=costs["overtime_h"], breaches=costs["breaches"]))
        self.day += 1
        return total

    # ------------------------------------------------------------------
    def expected_arrivals(self, day: int) -> float:
        return float(self.lam[day % 5].sum())

    def run(self, policy, warmup_policy=None, record_decisions: bool = False, callback=None):
        """Simule un épisode complet. ``callback(sim, plan, cost)`` permet de collecter
        les transitions (utilisé par l'apprentissage ADP)."""
        for _ in range(self.T):
            self.start_day()
            pol = warmup_policy if (self.day < self.warmup and warmup_policy is not None) else policy
            plan = pol.plan(self)
            if callback is not None:
                callback(self, plan, pol)
            self.step(plan, record_decisions=record_decisions and self.day >= self.warmup)
        return self.metrics()

    def metrics(self) -> dict:
        ev = [r for r in self.log if r["day"] >= self.warmup]
        done = [j for j in self.completed if j.done_day >= self.warmup]
        # SLA : interventions dont l'échéance tombe dans la fenêtre évaluée
        due = [j for j in self.completed if self.warmup <= j.deadline < self.T]
        open_due = [j for j in self.backlog + [k.carry for k in self.techs if k.carry is not None]
                    if self.warmup <= j.deadline < self.T - 1]
        on_time = sum(j.done_day <= j.deadline for j in due)
        n_due = len(due) + len(open_due)
        urg = [j for j in due if j.prio == 0]
        urg_open = [j for j in open_due if j.prio == 0]
        g = 0.0
        disc = 0.0
        for i, r in enumerate(ev):
            g += r["cost_total"]
            disc += (0.95 ** i) * r["cost_total"]
        res = dict(
            total_cost=g, discounted_cost=disc,
            sla_compliance=on_time / max(1, n_due),
            urgent_sla=sum(j.done_day <= j.deadline for j in urg) / max(1, len(urg) + len(urg_open)),
            avg_backlog=float(np.mean([r["backlog"] for r in ev])),
            avg_overdue_backlog=float(np.mean([r["overdue_backlog"] for r in ev])),
            avg_resolution_days=float(np.mean([j.done_day - j.arr + (0 if not j.intraday else 0) for j in done])) if done else np.nan,
            travel_cost=sum(r["cost_travel"] for r in ev), overtime_cost=sum(r["cost_overtime"] for r in ev),
            late_cost=sum(r["cost_late"] for r in ev), backlog_cost=sum(r["cost_backlog"] for r in ev),
            rework_cost=sum(r["cost_rework"] for r in ev),
            workload_imbalance=float(np.mean([r["imbalance"] for r in ev])),
            utilisation=float(np.mean([r["utilisation"] for r in ev])))
        return res
