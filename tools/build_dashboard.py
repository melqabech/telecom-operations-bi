"""Aperçu HTML interactif des 5 pages Power BI (+ page qualité réseau).

Ce fichier autonome (dashboard/telecom_bi_dashboard.html) reproduit la logique des pages
du rapport Power BI à partir des mêmes tables : il sert d'aperçu partageable et de
maquette pour construire le .pbix. Les filtres (période, région, activité, priorité)
recalculent les indicateurs à partir d'un cube agrégé embarqué dans la page.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src import config as C  # noqa: E402

P = C.PROCESSED


def cube():
    f = pd.read_csv(P / "fact_interventions.csv", parse_dates=["created_at", "completed_at", "sla_deadline"])
    s = pd.read_csv(P / "dim_site.csv")
    a = pd.read_csv(P / "dim_activity.csv")
    f = f.merge(s[["site_id", "region"]], on="site_id").merge(a[["activity_id", "activity_name"]], on="activity_id")
    f["m"] = f.created_at.dt.strftime("%Y-%m")
    f["dm"] = f.sla_deadline.dt.strftime("%Y-%m")
    closed = f.status == "Clôturée"
    f["closed"] = closed.astype(int)
    f["cancel"] = (f.status == "Annulée").astype(int)
    f["open"] = f.is_open.astype(int)
    f["odo"] = f.is_overdue_open.astype(int)
    f["ok"] = (f.sla_status == "Clôturée dans les délais").astype(int)
    f["lc"] = (f.sla_status == "Clôturée en retard").astype(int)
    f["lo"] = (f.sla_status == "Ouverte en retard").astype(int)
    f["rw"] = (f.rework_flag & closed).astype(int)
    f["xr"] = (f.cross_region & closed).astype(int)
    for c in ("resolution_h", "assignment_delay_h", "wait_before_start_h", "execution_elapsed_h", "cost"):
        f[c + "_s"] = f[c].where(closed).fillna(0)
    keys = ["m", "region", "activity_name", "priority"]
    g = f.groupby(keys).agg(n=("intervention_id", "size"), cl=("closed", "sum"), ca=("cancel", "sum"),
                            op=("open", "sum"), odo=("odo", "sum"), rw=("rw", "sum"), xr=("xr", "sum"),
                            res=("resolution_h_s", "sum"), asg=("assignment_delay_h_s", "sum"),
                            wai=("wait_before_start_h_s", "sum"), exe=("execution_elapsed_h_s", "sum"),
                            cost=("cost_s", "sum"), costn=("cost", "count")).reset_index()
    # SLA par mois de date limite
    sla = f.groupby(["dm", "region", "activity_name", "priority"]).agg(
        ok=("ok", "sum"), lc=("lc", "sum"), lo=("lo", "sum")).reset_index().rename(columns={"dm": "m"})
    # clôtures par mois de clôture
    cm = f[closed].assign(m=f.completed_at.dt.strftime("%Y-%m")).groupby(keys).size().rename("c").reset_index()
    st = f.groupby(["region", "activity_name", "priority", "status"]).size().rename("n").reset_index()
    ag = f[f.is_open].groupby(["region", "activity_name", "priority", "backlog_age_bucket"]).size().rename("n").reset_index()
    return f, g, sla, cm, st, ag


def compact(df):
    return dict(cols=list(df.columns), rows=df.round(4).values.tolist())


def build():
    f, g, sla, cm, st, ag = cube()
    snap = pd.read_csv(P / "fact_backlog_snapshot.csv")
    s = pd.read_csv(P / "dim_site.csv")
    t = pd.read_csv(P / "dim_technician.csv")
    snap = snap.merge(s[["site_id", "region"]], on="site_id")
    bd = snap.groupby(["snapshot_date", "region"])[["open_interventions", "overdue_interventions"]].sum().reset_index()
    # sites
    fs = f.copy()
    due = fs.ok + fs.lc + fs.lo
    sites = fs.assign(due=due, late=fs.lc + fs.lo).groupby("site_id").agg(
        n=("intervention_id", "size"), late=("late", "sum"), due=("due", "sum"), rw=("rw", "sum"), cl=("closed", "sum"),
        res=("resolution_h_s", "sum"), op=("open", "sum")).reset_index().merge(
        s[["site_id", "site_name", "region", "city", "site_type", "latitude", "longitude"]], on="site_id")
    td = pd.read_csv(P / "fact_technician_daily.csv").merge(t[["technician_id", "team"]], on="technician_id")
    ut = td.groupby("team").agg(work=("work_h", "sum"), cap=("capacity_h", "sum"), ot=("overtime_h", "sum"),
                                av=("available", "mean")).reset_index()
    ft = f.merge(t[["technician_id", "team", "level"]], on="technician_id", how="left")
    teams = ft[ft.closed == 1].groupby("team").agg(cl=("closed", "sum"), ok=("ok", "sum"), lc=("lc", "sum"),
                                                   rw=("rw", "sum"), res=("resolution_h_s", "sum"),
                                                   avgdur=("actual_duration", "mean")).reset_index().merge(ut, on="team")
    techp = ft[ft.closed == 1].groupby(["technician_id", "team", "level"]).agg(
        cl=("closed", "sum"), rw=("rw", "sum"), est=("estimated_duration", "sum"),
        act=("actual_duration", "sum")).reset_index()
    techp = techp.merge(td.groupby("technician_id").available.sum().rename("days").reset_index(), on="technician_id")
    # simulation
    S = P / "simulation"
    pm = pd.read_csv(S / "fact_policy_metrics.csv")
    ds = pd.read_csv(S / "fact_daily_state.csv")
    traj = ds.groupby(["scenario_id", "policy_id", "day"])[["backlog", "overdue_backlog", "cost_total"]].mean().reset_index()
    er = pd.read_csv(S / "fact_episode_result.csv")
    comp = er.groupby(["scenario_id", "policy_id"])[["late_cost", "backlog_cost", "travel_cost", "overtime_cost",
                                                     "rework_cost"]].mean().reset_index()
    scen = pd.read_csv(S / "dim_scenario.csv")
    pol = pd.read_csv(S / "dim_policy.csv")
    tests = pd.read_csv(C.TAB / "policy_paired_tests_adp_vs_best_baseline.csv")
    wf = pd.read_csv(C.TAB / "what_if_radio_fes.csv")
    # QoS
    q = pd.read_csv(P / "qos_measurements.csv")
    qk = pd.read_csv(C.TAB / "qos_kpi_by_technology.csv")
    hist = {}
    for var, mx in (("dl_mbps", 250), ("ul_mbps", 12), ("delay_ms", 400)):
        bins = np.linspace(0, mx, 41)
        hist[var] = dict(bins=bins.round(2).tolist(), **{
            tch: (lambda x: (np.histogram(x, bins=bins)[0] / max(1, len(x))).round(5).tolist())(
                q.loc[q.technology == tch, var].dropna().clip(upper=mx)) for tch in ("LTE", "5G NSA")})
    sinr = pd.read_csv(C.TAB / "qos_dl_by_sinr_class.csv")
    grid = q.groupby(["grid_lat", "grid_lon"]).agg(n=("dl_mbps", "size"), dl=("dl_mbps", "median")).reset_index()
    grid = grid[grid.n >= 20]
    opk = pd.read_csv(C.TAB / "qos_kpi_by_operator.csv")
    qsum = json.load(open(C.TAB / "qos_summary.json"))
    recs = pd.read_csv(C.TAB / "recommendations.csv")
    D = dict(asof=str(C.AS_OF), cube=compact(g), sla=compact(sla), cm=compact(cm), st=compact(st), ag=compact(ag),
             bd=compact(bd), sites=compact(sites), teams=compact(teams), techp=compact(techp),
             pm=compact(pm), traj=compact(traj), comp=compact(comp), scen=compact(scen), pol=compact(pol),
             tests=compact(tests), wf=compact(wf), qk=compact(qk), hist=hist, sinr=compact(sinr),
             grid=compact(grid), opk=compact(opk), qadj=qsum["adjusted"], recs=compact(recs))
    html = TEMPLATE.replace("__DATA__", json.dumps(D, ensure_ascii=False, default=float).replace("</", "<\\/"))
    out = ROOT / "dashboard" / "telecom_bi_dashboard.html"
    out.write_text(html, encoding="utf-8")
    print(out, round(out.stat().st_size / 1e6, 2), "Mo")


TEMPLATE = r"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Telecom Operations Performance BI</title>
<meta name="claude:search" content="Tableau de bord interactif de pilotage des interventions télécoms : volumes, respect des SLA, backlog, retards par région, équipes et sites, qualité réseau LTE/5G et comparaison de politiques d'affectation simulées (MDP-ADP). Filtres par période, région, activité et priorité ; style graphique de presse sur fond rose pâle. Aperçu d'un rapport Power BI à cinq pages.">
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Libre+Franklin:wght@400;600;800&display=swap" rel="stylesheet">
<style>
/* VOICE: graphics desk of a business daily — findings as titles, sober, dense.
   IDEA: an operations newspaper page: one lead finding, then the evidence.
   PICTURE: each page opens with its main chart (flows, delays, map, distributions, policies).
   COLOUR and TYPE: pale pink ground, near-black ink, teal/claret accents; Libre Franklin.
   LAYOUT: sticky filter row, KPI strip, 2-column chart grid collapsing to one column. */
:root{color-scheme:light dark;--bg:light-dark(#ffe3dc,#1c1512);--card:light-dark(#fff6f3,#261d19);--ink:light-dark(#1a1817,#f3ece8);--ink2:light-dark(#5d5753,#b9aea8);--grid:light-dark(#efd4cc,#3a2e29);--teal:#0d7680;--claret:#990f3d;
--s1:light-dark(#257de0,#338ced);--s2:light-dark(#f47230,#e76624);--s3:light-dark(#00b894,#00a888);--s4:light-dark(#f2a600,#d28e05);--s5:light-dark(#ee7fac,#e24d8b);--s6:light-dark(#008a17,#0aac23);--s7:light-dark(#6a4ce2,#9887ef);--s8:light-dark(#ec4647,#eb6263)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 "Libre Franklin",system-ui,sans-serif;overflow-x:clip}
header{padding:22px max(4vw,16px) 6px}h1{font-weight:800;font-size:clamp(26px,3.4vw,40px);line-height:1.05;margin:0 0 6px;text-wrap:balance}
.sub{color:var(--ink2);font-size:14px;margin:0}
nav{display:flex;flex-wrap:wrap;gap:6px;padding:10px max(4vw,16px);position:sticky;top:0;background:var(--bg);z-index:5;border-bottom:1px solid var(--grid)}
nav button,.flt select{font:inherit;font-size:14px;border:1px solid var(--grid);background:var(--card);color:var(--ink);border-radius:6px;padding:8px 12px;min-height:40px;cursor:pointer}
nav button[aria-selected=true]{background:var(--ink);color:var(--bg);border-color:var(--ink)}
.flt{display:flex;flex-wrap:wrap;gap:8px;padding:10px max(4vw,16px);align-items:center}.flt label{font-size:13px;color:var(--ink2);display:flex;flex-direction:column;gap:2px}
main{padding:0 max(4vw,16px) 40px}section[hidden]{display:none}
h2{font-size:22px;font-weight:800;line-height:1.15;margin:18px 0 4px;text-wrap:balance}.lede{color:var(--ink2);margin:0 0 12px;max-width:80ch}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:10px 0 14px}
.kpi{background:var(--card);border-radius:8px;padding:10px 14px}.kpi b{display:block;font-size:clamp(22px,2.6vw,30px);font-weight:800;line-height:1.1}.kpi span{font-size:13px;color:var(--ink2)}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,460px),1fr));gap:14px}
.card{background:var(--card);border-radius:8px;padding:12px 14px}.card h3{margin:0 0 2px;font-size:15px}.card p.n{margin:0 0 6px;font-size:12.5px;color:var(--ink2)}
.fig{position:relative;height:280px}.fig.tall{height:360px}.fig>svg{position:absolute;inset:0;width:100%;height:100%}
.legend{display:flex;flex-wrap:wrap;gap:10px;font-size:12.5px;color:var(--ink2);margin-top:4px}.legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:4px;vertical-align:-1px}
table{border-collapse:collapse;width:100%;font-size:13.5px}th,td{padding:6px 8px;border-bottom:1px solid var(--grid);text-align:left}td.r,th.r{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.scroll{overflow-x:auto}.bad{color:var(--claret);font-weight:600}.good{color:var(--teal);font-weight:600}
#tip{position:fixed;pointer-events:none;background:var(--ink);color:var(--bg);font-size:12.5px;padding:6px 8px;border-radius:4px;opacity:0;transition:opacity .1s;z-index:10;max-width:260px}
.note{font-size:12.5px;color:var(--ink2);margin-top:14px}
svg text{fill:var(--ink2);font-size:11px;font-family:inherit}svg .gl{stroke:var(--grid)}
@media(max-width:600px){.fig{height:240px}table{font-size:12.5px}}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}
</style></head><body>
<header><h1 id="lead">Pilotage des interventions télécoms</h1>
<p class="sub">Données opérationnelles synthétiques (12 mois, extraction au <span id="asof"></span>) · qualité réseau NordicDat (Finlande, Suède, Norvège) · politiques simulées. Aperçu des pages du rapport Power BI ; aucune donnée réelle d'entreprise.</p></header>
<nav role="tablist">
<button data-p="executive" aria-selected="true">1. Vue d'ensemble</button><button data-p="operations">2. Performance opérationnelle</button><button data-p="sites">3. Sites et équipes</button><button data-p="network">4. Qualité réseau</button><button data-p="policies">5. Décision dynamique</button></nav>
<div class="flt" id="flt"><label>Du<select id="fFrom"></select></label><label>Au<select id="fTo"></select></label><label>Région<select id="fReg"></select></label><label>Activité<select id="fAct"></select></label><label>Priorité<select id="fPri"></select></label></div>
<main>
<section id="executive"><h2 id="exT"></h2><p class="lede" id="exL"></p><div class="kpis" id="exK"></div>
<div class="grid2"><div class="card"><h3>Interventions créées et clôturées par mois</h3><p class="n">Clôtures comptées au mois de clôture</p><div class="fig" id="cFlow"></div><div class="legend" id="lgFlow"></div></div>
<div class="card"><h3>Backlog quotidien</h3><p class="n">Photographies de fin de journée ; filtre région appliqué</p><div class="fig" id="cBack"></div><div class="legend" id="lgBack"></div></div>
<div class="card"><h3>Respect du SLA par région</h3><p class="n">Respectées / (clôturées + ouvertes échues), période = mois de la date limite</p><div class="fig" id="cSlaReg"></div></div>
<div class="card"><h3>Répartition par catégorie d'intervention</h3><p class="n" id="stNote"></p><div class="fig" id="cStat"></div></div></div></section>
<section id="operations" hidden><h2 id="opT"></h2><p class="lede" id="opL"></p><div class="kpis" id="opK"></div>
<div class="grid2"><div class="card"><h3>Décomposition du délai total par activité</h3><p class="n">Heures moyennes, interventions clôturées</p><div class="fig" id="cDec"></div><div class="legend" id="lgDec"></div></div>
<div class="card"><h3>Interventions en retard par région et priorité</h3><p class="n">Clôturées en retard + ouvertes échues</p><div class="fig" id="cLate"></div><div class="legend" id="lgLate"></div></div>
<div class="card"><h3>Backlog actuel par ancienneté</h3><p class="n">Tranches = choix de segmentation du projet</p><div class="fig" id="cAge"></div></div>
<div class="card"><h3>Taux de reprise par activité</h3><p class="n">Part des interventions clôturées ayant nécessité une reprise</p><div class="fig" id="cRw"></div></div></div>
<div class="card" style="margin-top:14px"><h3>Indicateur → constat → analyse → recommandation</h3><div class="scroll"><table id="tRec"></table></div></div></section>
<section id="sites" hidden><h2 id="stT"></h2><p class="lede" id="stL"></p>
<div class="grid2"><div class="card"><h3>Carte des sites (taille = volume, couleur = taux de respect du SLA)</h3><p class="n">Coordonnées simulées autour des villes de rattachement</p><div class="fig tall" id="cMap"></div></div>
<div class="card"><h3>Sites les plus en retard</h3><div class="scroll"><table id="tSites"></table></div></div>
<div class="card"><h3>Matrice de performance des équipes</h3><div class="scroll"><table id="tTeams"></table></div></div>
<div class="card"><h3>Techniciens : productivité normalisée</h3><p class="n">Interventions par jour disponible ; à lire avec la difficulté des activités</p><div class="scroll"><table id="tTech"></table></div></div></div></section>
<section id="network" hidden><h2 id="nwT"></h2><p class="lede" id="nwL"></p><div class="kpis" id="nwK"></div>
<div class="grid2"><div class="card"><h3>Distribution du débit descendant</h3><p class="n">Part des mesures par classe de 6,25 Mbit/s (dernière classe : ≥ 250)</p><div class="fig" id="cDl"></div><div class="legend" id="lgDl"></div></div>
<div class="card"><h3>Distribution de la latence</h3><p class="n">Part des mesures par classe de 10 ms (dernière classe : ≥ 400 ms)</p><div class="fig" id="cLat"></div><div class="legend" id="lgLat"></div></div>
<div class="card"><h3>Débit DL médian selon le SINR</h3><div class="fig" id="cSinr"></div><div class="legend" id="lgSinr"></div></div>
<div class="card"><h3>Carte des mesures (débit DL médian par maille)</h3><div class="fig" id="cGrid"></div></div></div>
<div class="card" style="margin-top:14px"><h3>Opérateurs anonymisés</h3><div class="scroll"><table id="tOp"></table></div></div></section>
<section id="policies" hidden><h2 id="poT"></h2><p class="lede" id="poL"></p>
<div class="flt" style="padding:0 0 8px"><label>Scénario<select id="fSc"></select></label></div><div class="kpis" id="poK"></div>
<div class="grid2"><div class="card"><h3>Coût moyen par politique (IC 95 %)</h3><p class="n">40 épisodes de test de 60 jours ouvrés, M MAD</p><div class="fig" id="cPc"></div></div>
<div class="card"><h3>Trajectoire du backlog</h3><p class="n">Moyenne des 40 épisodes</p><div class="fig" id="cTraj"></div><div class="legend" id="lgTraj"></div></div>
<div class="card"><h3>Décomposition du coût</h3><div class="fig" id="cComp"></div><div class="legend" id="lgComp"></div></div>
<div class="card"><h3>Gain de la politique MDP–ADP par scénario</h3><p class="n">Différence appariée vs meilleure référence, IC 95 %</p><div class="fig" id="cGain"></div></div></div>
<div class="card" style="margin-top:14px"><h3>Comparaison détaillée</h3><div class="scroll"><table id="tPol"></table></div></div>
<p class="note" id="wfNote"></p></section>
<p class="note">Résultats issus de données simulées : ils démontrent une méthode et ne décrivent pas les performances d'une entreprise réelle. NordicDat : Miekkala, Pyykönen, Drainakis (2024), Zenodo 10964584, CC-BY-4.0.</p>
</main><div id="tip"></div>
<script id="data" type="application/json">__DATA__</script>
<script>
{
const D=JSON.parse(document.getElementById('data').textContent);
const T=o=>o.rows.map(r=>Object.fromEntries(o.cols.map((c,i)=>[c,r[i]])));
const cube=T(D.cube),sla=T(D.sla),cm=T(D.cm),st=T(D.st),ag=T(D.ag),bd=T(D.bd),sites=T(D.sites),teams=T(D.teams),techp=T(D.techp),pm=T(D.pm),traj=T(D.traj),comp=T(D.comp),scen=T(D.scen),pol=T(D.pol),tests=T(D.tests),wf=T(D.wf),qk=T(D.qk),sinr=T(D.sinr),grid=T(D.grid),opk=T(D.opk),recs=T(D.recs);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const css=v=>getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const S=i=>css('--s'+(i+1));
const fmt=(v,d=0)=>v==null||isNaN(v)?'–':Number(v).toLocaleString('fr-FR',{maximumFractionDigits:d,minimumFractionDigits:d});
const pct=(v,d=1)=>v==null||isNaN(v)?'–':(100*v).toLocaleString('fr-FR',{maximumFractionDigits:d,minimumFractionDigits:d})+' %';
const sum=(a,k)=>a.reduce((s,r)=>s+(+r[k]||0),0);
const uniq=(a,k)=>[...new Set(a.map(r=>r[k]))].sort((x,y)=>typeof x==='number'?x-y:String(x).localeCompare(String(y)));
const tip=document.getElementById('tip');
function showTip(e,h){tip.innerHTML=h;tip.style.opacity=1;const x=Math.min(e.clientX+12,innerWidth-270);tip.style.left=x+'px';tip.style.top=(e.clientY+12)+'px'}
function hideTip(){tip.style.opacity=0}
document.addEventListener('pointerover',e=>{const t=e.target.closest('[data-tip]');if(t)showTip(e,t.dataset.tip)});
document.addEventListener('pointermove',e=>{const t=e.target.closest('[data-tip]');if(t)showTip(e,t.dataset.tip);else hideTip()});
document.getElementById('asof').textContent=D.asof.slice(0,16).replace('T',' ');
// ---- filtres
const months=uniq(cube,'m'),regs=uniq(cube,'region'),acts=uniq(cube,'activity_name'),pris=uniq(cube,'priority');
const opt=(el,vals,all)=>{el.innerHTML=(all?`<option value="">${all}</option>`:'')+vals.map(v=>`<option>${esc(v)}</option>`).join('')};
opt(fFrom,months);opt(fTo,months);fTo.value=months[months.length-1];opt(fReg,regs,'Toutes');opt(fAct,acts,'Toutes');opt(fPri,pris,'Toutes');
const F=()=>({a:fFrom.value,b:fTo.value,r:fReg.value,ac:fAct.value,p:fPri.value});
const keep=(r,f,useM=true)=>(!useM||(r.m>=f.a&&r.m<=f.b))&&(!f.r||r.region===f.r)&&(!f.ac||r.activity_name===f.ac)&&(!f.p||r.priority===f.p);
// ---- graphiques SVG
function svgOf(id){const box=document.getElementById(id);let s=box.querySelector('svg');if(!s){s=document.createElementNS('http://www.w3.org/2000/svg','svg');box.appendChild(s)}return [s,box.clientWidth,box.clientHeight]}
const reg={};function chart(id,fn){reg[id]=fn;fn();if(!reg[id].ro){const ro=new ResizeObserver(()=>reg[id]());ro.observe(document.getElementById(id));reg[id].ro=ro}}
function nice(mx){if(mx<=0)return 1;const p=10**Math.floor(Math.log10(mx));const n=mx/p;return (n<=1?1:n<=2?2:n<=5?5:10)*p}
function axisY(W,H,m,mx,f=v=>fmt(v)){let h='';const top=nice(mx);for(let i=0;i<=4;i++){const v=top*i/4,y=H-m.b-(H-m.t-m.b)*i/4;h+=`<line class="gl" x1="${m.l}" x2="${W-m.r}" y1="${y}" y2="${y}"/><text x="${m.l-6}" y="${y+4}" text-anchor="end">${f(v)}</text>`}return [h,top]}
function line(id,xs,series,{yf=v=>fmt(v),xl=x=>x,tipf=null,floor=1}={}){chart(id,()=>{const [s,W,H]=svgOf(id);const m={l:46,r:12,t:10,b:26};const mx=Math.max(floor,...series.flatMap(se=>se.v.filter(v=>v!=null)));const [ax,top]=axisY(W,H,m,mx,yf);const X=i=>m.l+(W-m.l-m.r)*(xs.length<2?0.5:i/(xs.length-1)),Y=v=>H-m.b-(H-m.t-m.b)*v/top;let h=ax;const step=Math.ceil(xs.length/(W<520?4:8));xs.forEach((x,i)=>{if(i%step==0)h+=`<text x="${X(i)}" y="${H-8}" text-anchor="middle">${esc(xl(x))}</text>`});series.forEach(se=>{const pts=se.v.map((v,i)=>v==null?null:`${X(i)},${Y(v)}`).filter(Boolean).join(' ');h+=`<polyline fill="none" stroke="${se.c}" stroke-width="2" points="${pts}"/>`});const bw=(W-m.l-m.r)/Math.max(1,xs.length);xs.forEach((x,i)=>{const t=`<b>${esc(xl(x))}</b><br>`+series.map(se=>`${esc(se.n)} : ${yf(se.v[i])}`).join('<br>');h+=`<rect x="${X(i)-bw/2}" y="${m.t}" width="${bw}" height="${H-m.t-m.b}" fill="transparent" data-tip="${esc(t)}"/>`});s.innerHTML=h})}
function hbars(id,items,{f=v=>fmt(v),max=null,color=S(0),stack=null}={}){chart(id,()=>{const [s,W,H]=svgOf(id);const lw=Math.min(190,W*0.38);const m={l:lw,r:58,t:6,b:6};const n=items.length;const bh=Math.min(26,(H-m.t-m.b)/n*0.72);const gap=(H-m.t-m.b)/n;const mx=max??Math.max(1e-9,...items.map(it=>stack?it.v.reduce((a,b)=>a+b,0):it.v));let h='';items.forEach((it,i)=>{const y=m.t+gap*i+(gap-bh)/2;const mxc=Math.floor((m.l-8)/6.1);const lab=it.k.length>mxc?it.k.slice(0,mxc-1)+'…':it.k;h+=`<text x="${m.l-6}" y="${y+bh/2+4}" text-anchor="end">${esc(lab)}</text>`;if(stack){let x=m.l;it.v.forEach((v,j)=>{const w=(W-m.l-m.r)*v/mx;h+=`<rect x="${x}" y="${y}" width="${Math.max(0,w-2)}" height="${bh}" rx="3" fill="${stack[j].c}" data-tip="${esc(`<b>${it.k}</b><br>${stack[j].n} : ${f(v)}`)}"/>`;x+=w});h+=`<text x="${x+4}" y="${y+bh/2+4}">${f(it.v.reduce((a,b)=>a+b,0))}</text>`}else{const w=(W-m.l-m.r)*it.v/mx;h+=`<rect x="${m.l}" y="${y}" width="${Math.max(0,w)}" height="${bh}" rx="3" fill="${it.c||color}" data-tip="${esc(`<b>${it.k}</b><br>${it.t||f(it.v)}`)}"/><text x="${m.l+w+4}" y="${y+bh/2+4}">${f(it.v)}</text>`}});s.innerHTML=h})}
function vgroups(id,cats,series,{f=v=>fmt(v),xl=x=>x}={}){chart(id,()=>{const [s,W,H]=svgOf(id);const m={l:46,r:8,t:10,b:30};const mx=Math.max(1e-9,...series.flatMap(se=>se.v));const [ax,top]=axisY(W,H,m,mx,f);let h=ax;const gw=(W-m.l-m.r)/cats.length;const bw=Math.max(3,gw*0.8/series.length-2);cats.forEach((c,i)=>{h+=`<text x="${m.l+gw*i+gw/2}" y="${H-10}" text-anchor="middle">${esc(W<520?String(xl(c)).slice(0,8):xl(c))}</text>`;series.forEach((se,j)=>{const v=se.v[i];const bh=(H-m.t-m.b)*v/top;const x=m.l+gw*i+gw*0.1+j*(bw+2);h+=`<rect x="${x}" y="${H-m.b-bh}" width="${bw}" height="${Math.max(0,bh)}" rx="3" fill="${se.c}" data-tip="${esc(`<b>${xl(c)}</b><br>${se.n} : ${f(v)}`)}"/>`})});s.innerHTML=h})}
const legend=(id,items)=>{document.getElementById(id).innerHTML=items.map(it=>`<span><i style="background:${it.c}"></i>${esc(it.n)}</span>`).join('')};
const mlab=m=>{const [y,mo]=m.split('-');return ['janv.','févr.','mars','avr.','mai','juin','juil.','août','sept.','oct.','nov.','déc.'][+mo-1]+' '+y.slice(2)};
// ---- page 1 et 2 et 3 (filtrées)
function render(){const f=F();const c=cube.filter(r=>keep(r,f));const s=sla.filter(r=>keep(r,f));const n=sum(c,'n'),cl=sum(c,'cl'),ca=sum(c,'ca');
const ok=sum(s,'ok'),due=ok+sum(s,'lc')+sum(s,'lo');const cAll=cube.filter(r=>keep(r,f,false));const back=sum(cAll,'op'),odo=sum(cAll,'odo');
const res=sum(c,'res')/Math.max(1,cl);const slaR=ok/Math.max(1,due);
exT.textContent=`${pct(slaR)} des interventions échues respectent leur SLA, ${fmt(back)} sont encore ouvertes`;
exL.textContent=`Sur la période et le périmètre filtrés : ${fmt(n)} interventions créées, taux de clôture ${pct(cl/Math.max(1,n-ca))}, délai moyen de résolution ${fmt(res,1)} h.`;
exK.innerHTML=[[fmt(n),'Total interventions'],[pct(cl/Math.max(1,n-ca)),'Taux de clôture'],[fmt(back),'Backlog actuel'],[fmt(odo),'Backlog en retard'],[pct(slaR),'Taux de respect du SLA'],[fmt(res,1)+' h','Durée moyenne de résolution']].map(k=>`<div class="kpi"><b>${k[0]}</b><span>${k[1]}</span></div>`).join('');
const ms=months.filter(m=>m>=f.a&&m<=f.b);const cr=ms.map(m=>sum(c.filter(r=>r.m===m),'n'));const cc=ms.map(m=>sum(cm.filter(r=>r.m===m&&keep(r,f)),'c'));
line('cFlow',ms,[{n:'Créées',v:cr,c:S(0)},{n:'Clôturées',v:cc,c:S(1)}],{xl:mlab});legend('lgFlow',[{n:'Créées',c:S(0)},{n:'Clôturées',c:S(1)}]);
const days=uniq(bd,'snapshot_date').filter(d=>d.slice(0,7)>=f.a&&d.slice(0,7)<=f.b);const bsel=bd.filter(r=>!f.r||r.region===f.r);const byd={};bsel.forEach(r=>{const o=byd[r.snapshot_date]||(byd[r.snapshot_date]=[0,0]);o[0]+=r.open_interventions;o[1]+=r.overdue_interventions});
line('cBack',days,[{n:'Ouvertes',v:days.map(d=>(byd[d]||[0])[0]),c:S(0)},{n:'dont en retard',v:days.map(d=>(byd[d]||[0,0])[1]),c:S(7)}],{xl:d=>d.slice(8,10)+'/'+d.slice(5,7)});legend('lgBack',[{n:'Ouvertes',c:S(0)},{n:'dont en retard',c:S(7)}]);
const sr=regs.map(rg=>{const x=s.filter(r=>r.region===rg);const o=sum(x,'ok'),d=o+sum(x,'lc')+sum(x,'lo');return {k:rg,v:d?o/d:0,t:`${pct(d?o/d:0)} (${fmt(d)} échues)`}}).sort((a,b)=>a.v-b.v);
sr.forEach(it=>it.c=it.v<0.8?css('--claret'):css('--teal'));hbars('cSlaReg',sr,{f:v=>pct(v),max:1});
const stF=st.filter(r=>keep(r,f,false));const order=["Créée","En attente d'affectation","Affectée","En cours","Clôturée","Annulée"];
const catItems=acts.map(a=>({k:a,v:sum(c.filter(r=>r.activity_name===a),'n')})).sort((a,b)=>b.v-a.v);
const stItems=order.map((o,i)=>({k:o,v:sum(stF.filter(r=>r.status===o),'n'),c:S(i%8)}));
hbars('cStat',catItems,{f:v=>fmt(v)});stNote.textContent='Statuts à la date d’extraction : '+stItems.map(x=>`${x.k} ${fmt(x.v)}`).join(' · ');
// page 2
const ofn=x=>sum(c,x)/Math.max(1,cl);opT.textContent=`L'attente avant affectation pèse ${pct(ofn('asg')/Math.max(1e-9,ofn('res')),0)} du délai total`;
opL.textContent='Décomposition du délai, retards par région et priorité, backlog par ancienneté et reprises, sur le périmètre filtré.';
opK.innerHTML=[[fmt(ofn('asg'),1)+' h','Temps moyen d’affectation'],[fmt(ofn('wai'),1)+' h','Temps avant intervention'],[fmt(ofn('exe'),1)+' h','Durée moyenne d’intervention'],[pct(sum(c,'rw')/Math.max(1,cl)),'Taux de reprise'],[fmt(sum(c,'cost')/Math.max(1,sum(c,'costn')))+' MAD','Coût moyen'],[pct(sum(c,'xr')/Math.max(1,cl)),'Renforts hors région']].map(k=>`<div class="kpi"><b>${k[0]}</b><span>${k[1]}</span></div>`).join('');
const dec=acts.map(a=>{const x=c.filter(r=>r.activity_name===a);const k=Math.max(1,sum(x,'cl'));return {k:a,v:[sum(x,'asg')/k,sum(x,'wai')/k,sum(x,'exe')/k]}}).sort((a,b)=>b.v.reduce((p,q)=>p+q)-a.v.reduce((p,q)=>p+q));
const st3=[{n:'Création → affectation',c:S(0)},{n:'Affectation → début',c:S(1)},{n:'Début → clôture',c:S(2)}];hbars('cDec',dec,{stack:st3,f:v=>fmt(v,0)+' h'});legend('lgDec',st3);
const pc=pris.map((p,i)=>({n:p,c:S(i),v:regs.map(rg=>{const x=s.filter(r=>r.region===rg&&r.priority===p);return sum(x,'lc')+sum(x,'lo')})}));vgroups('cLate',regs,pc,{xl:x=>x.split('-')[0]});legend('lgLate',pc);
const agF=ag.filter(r=>keep(r,f,false));const bk=['0-2 j','3-7 j','8-14 j','> 14 j'];hbars('cAge',bk.map((b,i)=>({k:b,v:sum(agF.filter(r=>r.backlog_age_bucket===b),'n'),c:css('--s1')})));
hbars('cRw',acts.map(a=>{const x=c.filter(r=>r.activity_name===a);return {k:a,v:sum(x,'rw')/Math.max(1,sum(x,'cl'))}}).sort((a,b)=>b.v-a.v),{f:v=>pct(v)});
tRec.innerHTML='<tr><th>Indicateur</th><th>Constat</th><th>Analyse</th><th>Recommandation</th></tr>'+recs.map(r=>`<tr><td>${esc(r.indicateur)}</td><td>${esc(r.constat)}</td><td>${esc(r.analyse)}</td><td>${esc(r.recommandation)}</td></tr>`).join('');
// page 3
const sf=sites.filter(r=>!f.r||r.region===f.r).map(r=>({...r,sla:r.due?1-r.late/r.due:null}));const worst=[...sf].sort((a,b)=>b.late-a.late).slice(0,12);
stT.textContent=`${esc(worst[0]?.site_name||'')} concentre le plus de retards (${fmt(worst[0]?.late)})`;stL.textContent='Sites, équipes et techniciens qui demandent une attention particulière ; les sites dont le SLA est sous 80 % sont en rouge.';
tSites.innerHTML='<tr><th>Site</th><th>Région</th><th>Type</th><th class="r">Interv.</th><th class="r">Retards</th><th class="r">SLA</th><th class="r">Reprises</th></tr>'+worst.map(r=>`<tr><td>${esc(r.site_name)}</td><td>${esc(r.region.split('-')[0])}</td><td>${esc(r.site_type)}</td><td class="r">${fmt(r.n)}</td><td class="r">${fmt(r.late)}</td><td class="r ${r.sla<0.8?'bad':''}">${pct(r.sla)}</td><td class="r">${pct(r.rw/Math.max(1,r.cl))}</td></tr>`).join('');
chart('cMap',()=>{const [s,W,H]=svgOf('cMap');const lat=sf.map(r=>r.latitude),lon=sf.map(r=>r.longitude);const a0=Math.min(...lon)-0.4,a1=Math.max(...lon)+0.4,b0=Math.min(...lat)-0.3,b1=Math.max(...lat)+0.3;const k=Math.min((W-20)/(a1-a0),(H-20)/((b1-b0)*1.2));const X=v=>10+(v-a0)*k,Y=v=>H-10-(v-b0)*k*1.2;const mxn=Math.max(...sf.map(r=>r.n));let h='';sf.forEach(r=>{const col=r.sla<0.8?css('--claret'):r.sla<0.88?css('--s4'):css('--teal');h+=`<circle cx="${X(r.longitude)}" cy="${Y(r.latitude)}" r="${4+10*Math.sqrt(r.n/mxn)}" fill="${col}" fill-opacity=".75" stroke="${css('--card')}" stroke-width="2" data-tip="${esc(`<b>${r.site_name}</b> · ${r.city}<br>${r.site_type}<br>${fmt(r.n)} interventions · SLA ${pct(r.sla)}`)}"/>`});s.innerHTML=h});
}
// statiques
tTeams.innerHTML='<tr><th>Équipe</th><th class="r">Clôturées</th><th class="r">SLA</th><th class="r">Reprises</th><th class="r">Délai moyen</th><th class="r">Utilisation</th><th class="r">Heures sup.</th></tr>'+teams.map(r=>{const s_=r.ok/Math.max(1,r.ok+r.lc);return `<tr><td>${esc(r.team)}</td><td class="r">${fmt(r.cl)}</td><td class="r ${s_<0.8?'bad':''}">${pct(s_)}</td><td class="r">${pct(r.rw/r.cl)}</td><td class="r">${fmt(r.res/r.cl,1)} h</td><td class="r">${pct(r.work/r.cap)}</td><td class="r">${fmt(r.ot,0)} h</td></tr>`}).join('');
tTech.innerHTML='<tr><th>Technicien</th><th>Équipe</th><th>Niveau</th><th class="r">Interv./jour dispo</th><th class="r">Estimé/réel</th><th class="r">Reprises</th></tr>'+techp.map(r=>({...r,p:r.cl/r.days})).sort((a,b)=>b.p-a.p).map(r=>`<tr><td>${esc(r.technician_id)}</td><td>${esc(r.team)}</td><td>${esc(r.level)}</td><td class="r">${fmt(r.p,2)}</td><td class="r">${fmt(r.est/r.act,2)}</td><td class="r">${pct(r.rw/r.cl)}</td></tr>`).join('');
// page 4
{const g5=qk.find(r=>r.technology==='5G NSA'),lt=qk.find(r=>r.technology==='LTE');
nwT.textContent=`La 5G NSA offre un débit descendant médian ${fmt(g5.dl_median/lt.dl_median,1)} fois supérieur au LTE`;
nwL.textContent=`À conditions radio, vitesse, opérateur et bande comparables, le rapport ajusté est de ${fmt(D.qadj.adjusted_ratio,1)} (IC 95 % ${fmt(D.qadj.adjusted_ci[0],1)}–${fmt(D.qadj.adjusted_ci[1],1)}, erreurs groupées par trajet). Mesures nordiques indépendantes des interventions simulées.`;
nwK.innerHTML=[[fmt(g5.dl_median,1)+' / '+fmt(lt.dl_median,1),'Débit DL médian (Mbit/s) 5G / LTE'],[fmt(g5.ul_median,2)+' / '+fmt(lt.ul_median,2),'Débit UL médian (Mbit/s)'],[fmt(g5.delay_median,0)+' / '+fmt(lt.delay_median,0),'Latence médiane (ms)'],[fmt(g5.sinr_mean,1)+' / '+fmt(lt.sinr_mean,1),'SINR moyen (dB)'],[pct(g5.no_service,2)+' / '+pct(lt.no_service,2),'Mesures sans service'],[fmt(g5.measurements+lt.measurements),'Mesures']].map(k=>`<div class="kpi"><b>${k[0]}</b><span>${k[1]}</span></div>`).join('');
const H_=D.hist;const mk=(id,lg,v,u)=>{const b=H_[v].bins;const xs=b.slice(0,-1).map((x,i)=>(x+b[i+1])/2);line(id,xs,[{n:'LTE',v:H_[v]['LTE'],c:S(0)},{n:'5G NSA',v:H_[v]['5G NSA'],c:S(1)}],{yf:v=>pct(v,1),xl:x=>fmt(x,0)+' '+u,floor:0.001});legend(lg,[{n:'LTE',c:S(0)},{n:'5G NSA',c:S(1)}])};
mk('cDl','lgDl','dl_mbps','Mb/s');mk('cLat','lgLat','delay_ms','ms');
const cls=["< 0 dB (bord de cellule)","0-13 dB (moyen)","13-20 dB (bon)","≥ 20 dB (excellent)"];const se=['LTE','5G NSA'].map((t_,i)=>({n:t_,c:S(i),v:cls.map(k=>(sinr.find(r=>r.technology===t_&&r.sinr_class===k)||{}).median||0)}));vgroups('cSinr',cls,se,{f:v=>fmt(v,0),xl:x=>x.split(' (')[0]});legend('lgSinr',se);
chart('cGrid',()=>{const [s,W,H]=svgOf('cGrid');const a0=Math.min(...grid.map(r=>r.grid_lon))-0.1,a1=Math.max(...grid.map(r=>r.grid_lon))+0.1,b0=Math.min(...grid.map(r=>r.grid_lat))-0.05,b1=Math.max(...grid.map(r=>r.grid_lat))+0.05;const X=v=>10+(W-20)*(v-a0)/(a1-a0),Y=v=>H-10-(H-20)*(v-b0)/(b1-b0);const mx=Math.max(...grid.map(r=>r.dl));const ramp=['#cce3fd','#9dc8f7','#6aabf1','#338ced','#2370cd','#1757ac','#0e3d7e'];let h='';grid.forEach(r=>{const c=ramp[Math.min(6,Math.floor(7*r.dl/(mx+1e-9)))];h+=`<rect x="${X(r.grid_lon)-4}" y="${Y(r.grid_lat)-4}" width="8" height="8" rx="2" fill="${c}" data-tip="${esc(`${fmt(r.grid_lat,2)}°N ${fmt(r.grid_lon,2)}°E<br>débit DL médian ${fmt(r.dl,1)} Mbit/s<br>${fmt(r.n)} mesures`)}"/>`});s.innerHTML=h});
tOp.innerHTML='<tr><th>Opérateur</th><th>Technologie</th><th class="r">Mesures</th><th class="r">DL médian</th><th class="r">Latence médiane</th><th class="r">Sans service</th></tr>'+opk.map(r=>`<tr><td>${esc(r.operator_label)}</td><td>${esc(r.technology)}</td><td class="r">${fmt(r.n)}</td><td class="r">${fmt(r.dl_median,1)}</td><td class="r">${fmt(r.delay_median,0)}</td><td class="r">${pct(r.no_service,2)}</td></tr>`).join('')}
// page 5
const pname=Object.fromEntries(pol.map(p=>[p.policy_id,p.policy_name]));const pids=pol.map(p=>p.policy_id);const pcol=Object.fromEntries(pids.map((p,i)=>[p,S(i)]));
const scs=scen.filter(s=>!s.scenario_id.startsWith('W'));fSc.innerHTML=scs.map(s=>`<option value="${esc(s.scenario_id)}">${esc(s.scenario_name)}</option>`).join('');
function renderPol(){const sc=fSc.value;const rows=pm.filter(r=>r.scenario_id===sc);const adp=rows.find(r=>r.policy_id==='P5_ADP');const t=tests.find(r=>r.scenario_id===sc);
poT.textContent=`MDP–ADP : ${pct(-t.rel_diff)} de coût en moins que ${pname[t.best_baseline]} (${esc(scen.find(s=>s.scenario_id===sc).scenario_name.toLowerCase())})`;
poL.textContent=`${esc(scen.find(s=>s.scenario_id===sc).hypothesis)}. Même demande et mêmes aléas pour toutes les politiques (nombres aléatoires communs) ; ADP meilleure dans ${pct(t.share_episodes_adp_better,0)} des épisodes.`;
poK.innerHTML=[[fmt(adp.mean_cost/1e6,2)+' M','Coût moyen ADP (60 j)'],[pct(adp.improvement_vs_best_baseline),'Gain vs meilleure référence'],[pct(adp.mean_sla),'SLA simulé ADP'],[fmt(adp.mean_backlog,0),'Backlog moyen ADP'],[fmt(adp.cvar90_cost/1e6,2)+' M','CVaR 90 % ADP']].map(k=>`<div class="kpi"><b>${k[0]}</b><span>${k[1]}</span></div>`).join('');
hbars('cPc',pids.map(p=>{const r=rows.find(x=>x.policy_id===p);return {k:pname[p],v:r.mean_cost/1e6,c:pcol[p],t:`${fmt(r.mean_cost/1e6,2)} M MAD (IC ${fmt(r.ci95_low/1e6,2)}–${fmt(r.ci95_high/1e6,2)})`}}),{f:v=>fmt(v,2)});
const tr=traj.filter(r=>r.scenario_id===sc);const dd=uniq(tr,'day');line('cTraj',dd,pids.map(p=>({n:pname[p],c:pcol[p],v:dd.map(d=>(tr.find(r=>r.policy_id===p&&r.day===d)||{}).backlog)})),{xl:d=>'j'+d,yf:v=>fmt(v,0)});legend('lgTraj',pids.map(p=>({n:pname[p],c:pcol[p]})));
const cc=[['late_cost','Retards'],['backlog_cost','Backlog'],['travel_cost','Déplacements'],['overtime_cost','Heures sup.'],['rework_cost','Reprises']];const stc=cc.map((x,i)=>({n:x[1],c:S(i)}));
hbars('cComp',pids.map(p=>{const r=comp.find(x=>x.scenario_id===sc&&x.policy_id===p);return {k:pname[p],v:cc.map(x=>r[x[0]]/1e6)}}),{stack:stc,f:v=>fmt(v,2)+' M'});legend('lgComp',stc);
tPol.innerHTML='<tr><th>Politique</th><th class="r">Coût moyen</th><th class="r">IC 95 %</th><th class="r">CVaR 90 %</th><th class="r">SLA</th><th class="r">Backlog</th><th class="r">En retard</th><th class="r">Résolution (j)</th><th class="r">Déplacements</th><th class="r">Déséquilibre</th></tr>'+pids.map(p=>{const r=rows.find(x=>x.policy_id===p);return `<tr><td>${esc(pname[p])}</td><td class="r">${fmt(r.mean_cost/1e6,2)} M</td><td class="r">${fmt(r.ci95_low/1e6,2)}–${fmt(r.ci95_high/1e6,2)}</td><td class="r">${fmt(r.cvar90_cost/1e6,2)} M</td><td class="r">${pct(r.mean_sla)}</td><td class="r">${fmt(r.mean_backlog,0)}</td><td class="r">${fmt(r.mean_overdue,1)}</td><td class="r">${fmt(r.mean_resolution_days,2)}</td><td class="r">${fmt(r.mean_travel_cost/1e6,2)} M</td><td class="r">${fmt(r.mean_imbalance,2)}</td></tr>`}).join('')}
hbars('cGain',scs.map(s=>{const t=tests.find(r=>r.scenario_id===s.scenario_id);return {k:s.scenario_name,v:-t.rel_diff,c:css('--teal'),t:`${pct(-t.rel_diff)} vs ${pname[t.best_baseline]}<br>IC 95 % : ${fmt(-t.ci95_high/1e3,0)} à ${fmt(-t.ci95_low/1e3,0)} k MAD économisés`}}),{f:v=>pct(v)});
{const w=wf.filter(r=>r.policy_id==='P3_PRIORITY');const a=w.find(r=>r.scenario_id==='S1_normal'),b=w.find(r=>r.scenario_id!=='S1_normal');if(a&&b)wfNote.textContent=`What-if (recommandation de la page 2) : former un technicien de Fès-Meknès à la compétence Radio réduit le coût simulé de la règle Priorité de ${pct(1-b.total_cost/a.total_cost)} et fait passer son SLA de ${pct(a.sla_compliance)} à ${pct(b.sla_compliance)} (scénario normal, 40 épisodes appariés).`}
fSc.addEventListener('change',renderPol);
[fFrom,fTo,fReg,fAct,fPri].forEach(el=>el.addEventListener('change',()=>{if(fFrom.value>fTo.value)fTo.value=fFrom.value;render()}));
// navigation par hash
const pages=['executive','operations','sites','network','policies'];
function go(p){if(!pages.includes(p))p='executive';pages.forEach(x=>document.getElementById(x).hidden=x!==p);document.querySelectorAll('nav button').forEach(b=>b.setAttribute('aria-selected',b.dataset.p===p));document.getElementById('flt').style.display=['executive','operations','sites'].includes(p)?'flex':'none';Object.values(reg).forEach(fn=>fn())}
document.querySelectorAll('nav button').forEach(b=>b.addEventListener('click',()=>{location.hash=b.dataset.p}));
addEventListener('hashchange',()=>go(location.hash.slice(1)));
render();renderPol();go(location.hash.slice(1));
}
</script></body></html>"""

def main():
    build()


if __name__ == "__main__":
    main()
