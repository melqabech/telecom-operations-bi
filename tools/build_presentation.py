"""Présentation du projet (PDF 16:9) construite à partir des figures et des tables du pipeline."""
from __future__ import annotations

import base64
import subprocess
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
FIG, TAB, OUT = ROOT / "reports" / "figures", ROOT / "reports" / "tables", ROOT / "reports"


def img(name):
    return "data:image/png;base64," + base64.b64encode((FIG / name).read_bytes()).decode()


def slide(title, body, kicker=""):
    k = f'<div class="kicker">{kicker}</div>' if kicker else ""
    return f'<section>{k}<h2>{title}</h2>{body}<div class="foot">Données d\'interventions synthétiques · résultats de simulation · NordicDat CC-BY-4.0</div></section>'


def two(text, fig):
    return f'<div class="two"><div class="txt">{text}</div><div class="fig"><img src="{img(fig)}"></div></div>'


def main():
    t = pd.read_csv(TAB / "policy_paired_tests_adp_vs_best_baseline.csv")
    names = {"P3_PRIORITY": "Priorité", "P4_MYOPIC": "Myopic"}
    scen = {"S1_normal": "S1 normal", "S2_forte_demande": "S2 forte demande", "S3_ressources_reduites": "S3 ressources réduites",
            "S4_complexes": "S4 complexes", "S5_forte_urgence": "S5 forte urgence", "S6_combine": "S6 combiné"}
    rows = "".join(f"<tr><td>{scen[r.scenario_id]}</td><td>{names[r.best_baseline]}</td><td class='r'><b>{r.rel_diff:+.1%}</b></td>"
                   f"<td class='r'>{r.share_episodes_adp_better:.0%}</td></tr>".replace(".", ",") for r in t.itertuples())
    S = []
    S.append('<section class="cover"><div class="kicker">Projet portfolio · Data / BI / Recherche opérationnelle</div>'
             '<h1>Telecom Operations Performance<br>&amp; Dynamic Decision Support</h1>'
             '<p>Du suivi des interventions terrain à l\'aide à la décision dynamique : Python · PostgreSQL · Power BI / DAX · MDP · ADP</p>'
             '<p class="warn">Données d\'interventions synthétiques (simulation, 12 mois, 5 régions marocaines). '
             'Aucune donnée d\'entreprise. Qualité réseau : NordicDat (Finlande, Suède, Norvège), bloc indépendant.</p></section>')
    S.append(slide("Quatre niveaux d'analyse sur une même chaîne de données",
                   '<div class="cards">'
                   '<div><b>Descriptif</b><span>9 337 interventions · SLA 85,7 % · backlog 92 · résolution 88 h</span></div>'
                   '<div><b>Diagnostic</b><span>82 % du délai = attente d\'affectation ; Fès-Meknès : 1 technicien Radio pour 866 interventions</span></div>'
                   '<div><b>Prédictif</b><span>XGBoost, découpage temporel : PR-AUC test 0,87 (logistique 0,60)</span></div>'
                   '<div><b>Prescriptif</b><span>MDP–ADP : −6,6 % à −14,4 % de coût simulé vs la meilleure règle</span></div></div>'
                   '<p class="note">Génération + 12 défauts injectés → nettoyage tracé → PostgreSQL (5 schémas, 11 vues, 18 requêtes) → '
                   'Power BI (16 tables, 61 mesures, 5 pages) → simulateur calibré → MDP / ADP → retour dans Power BI.</p>',
                   "Vue d'ensemble"))
    S.append(slide("Fès-Meknès : le SLA P2 tombe à 45 % faute de compétence Radio locale",
                   two("<ul><li>1 technicien Radio pour 866 interventions Radio / an (211 à 374 ailleurs)</li>"
                       "<li>30 % des interventions de la région faites par des renforts, après 120 à 136 h d'attente</li>"
                       "<li>Logit à caractéristiques égales : odds ratio de retard <b>3,8</b> (IC 3,0–4,8)</li>"
                       "<li><b>Recommandation</b> : former un technicien local à la Radio</li></ul>", "03_sla_region_priorite.png"),
                   "Diagnostic"))
    S.append(slide("Les P1 créées le week-end ne respectent le SLA qu'une fois sur dix",
                   two("<ul><li>Week-end : 9,7 % · soir en semaine : 77,6 % · journée : 79,0 %</li>"
                       "<li>Aucune astreinte dans l'organisation simulée</li>"
                       "<li><b>Recommandation</b> : astreinte P1 le week-end, arbitrée contre les pénalités évitées (175 P1 / an)</li></ul>",
                       "05_p1_moment_creation.png"), "Diagnostic"))
    S.append(slide("Prévoir le retard dès la création de l'intervention",
                   two("<ul><li>Découpage temporel : apprentissage déc.–juil., validation août–sept., test oct.–nov.</li>"
                       "<li>XGBoost : ROC-AUC 0,968 · PR-AUC 0,874 · Brier 0,043</li>"
                       "<li>Jour et délai SLA dominent : cohérent avec l'effet week-end</li>"
                       "<li>Prudence : sur données synthétiques, le modèle retrouve en partie les règles du générateur</li></ul>",
                       "09_importance_permutation.png"), "Prédictif"))
    S.append(slide("Le MDP est d'abord vérifié là où l'optimum est calculable",
                   two("<ul><li>Petite instance : 735 états ; Value Iteration (490 it.) = Policy Iteration (3 it.) sur 735/735 états</li>"
                       "<li>L'optimum garde une <b>réserve de capacité</b> pour les urgences tant que le backlog est faible</li>"
                       "<li>ADP linéaire à +5,5 % de l'optimum ; Priorité +3,2 % ; Myopic +108 %</li></ul>",
                       "11_dp_petite_instance.png"), "Prescriptif"))
    S.append(slide("Sur le simulateur complet, l'ADP bat la meilleure règle dans les 6 scénarios",
                   f'<div class="two"><div class="txt"><table><tr><th>Scénario</th><th>Meilleure règle</th><th class="r">Gain ADP</th>'
                   f'<th class="r">Épisodes gagnés</th></tr>{rows}</table>'
                   '<p class="note">40 épisodes × 60 jours (graines de test), IC 95 % appariés excluant 0. En régime normal : moins de renforts, SLA 84 % vs 88 %.</p></div>'
                   f'<div class="fig"><img src="{img("12_cout_politiques_scenarios.png")}"></div></div>', "Prescriptif"))
    S.append(slide("La recommandation BI et la politique d'affectation se cumulent",
                   two("<ul><li>What-if « renfort Radio Fès » : −12,8 % de coût, SLA 88 % → 93 % (règle Priorité)</li>"
                       "<li>Même mesure avec l'ADP : −14,2 %</li>"
                       "<li>CVaR 90 % : l'ADP est la plus robuste dans tous les scénarios</li>"
                       "<li>Sensibilité aux pondérations (retards ×2, ×0,5, km ×2) : l'ADP reste première</li></ul>",
                       "16_cvar.png"), "Prescriptif"))
    S.append(slide("Qualité réseau : la 5G NSA triple le débit descendant médian",
                   two("<ul><li>DL médian 72 vs 24 Mbit/s · latence médiane 55 vs 103 ms · sans service 0,17 % vs 1,27 %</li>"
                       "<li>Rapport ajusté (SINR, vitesse, opérateur, bande ; erreurs groupées par trajet) : 2,65 (IC 1,43–4,89)</li>"
                       "<li>Association observée sur 29 trajets nordiques, pas un effet causal</li></ul>",
                       "18_qos_sinr.png"), "Bloc B · NordicDat"))
    S.append(slide("Limites et suite",
                   "<ul class='big'><li>Données d'interventions synthétiques : la chaîne est démontrée, pas une réalité de terrain</li>"
                   "<li>Gains MDP internes à un simulateur calibré sur ces données ; pondérations de coût = hypothèses</li>"
                   "<li>ADP = une étape d'amélioration de politique (les itérations suivantes oscillaient en validation)</li>"
                   "<li>Modèle Power BI livré en TMDL + guide ; .pbix à assembler dans Power BI Desktop</li>"
                   "<li>Suite : caractéristiques par région, rollout, approximation non linéaire ; données réelles de ticketing</li></ul>",
                   "Conclusion"))
    css = """@page{size:338.67mm 190.5mm;margin:0}body{margin:0;font-family:'Libre Franklin','Segoe UI',Arial,sans-serif;color:#33302e}
section{width:338.67mm;height:190.5mm;box-sizing:border-box;padding:14mm 18mm 16mm;page-break-after:always;position:relative;background:#fff6f3}
section.cover{background:#ffe3dc;display:flex;flex-direction:column;justify-content:center}
h1{font-size:40pt;line-height:1.1;margin:6mm 0}h2{font-size:30pt;margin:2mm 0 10mm;line-height:1.15}
.kicker{color:#0d7680;font-weight:600;font-size:13pt;text-transform:uppercase;letter-spacing:.06em}
.cover p{font-size:16pt;max-width:250mm}.warn{font-size:12pt!important;color:#990f3d;border-left:4px solid #990f3d;padding-left:4mm}
.two{display:flex;gap:10mm;align-items:flex-start}.txt{flex:0 0 40%;font-size:17pt;line-height:1.4}.fig{flex:1}.fig img{width:100%;max-height:130mm;object-fit:contain}
ul{padding-left:6mm;margin:0}li{margin-bottom:5mm}ul.big{font-size:20pt}
.cards{display:grid;grid-template-columns:repeat(4,1fr);gap:6mm}.cards div{background:#fff;border-top:4px solid #0d7680;padding:6mm;min-height:40mm}
.cards b{display:block;font-size:20pt;margin-bottom:3mm}.cards span{font-size:16pt;line-height:1.35}
.note{font-size:14pt;color:#66605c;margin-top:6mm}table{border-collapse:collapse;font-size:14pt;width:100%}
th,td{border-bottom:1px solid #e6dcd6;padding:2mm 3mm;text-align:left}th{background:#f3ece8}.r{text-align:right}
.foot{position:absolute;bottom:6mm;left:18mm;font-size:9pt;color:#8a827d}"""
    html = OUT / ".presentation.html"
    html.write_text(f"<!doctype html><html lang='fr'><head><meta charset='utf-8'><style>{css}</style></head><body>{''.join(S)}</body></html>",
                    encoding="utf-8")
    pdf = OUT / "presentation.pdf"
    subprocess.run(["google-chrome", "--headless=new", "--no-sandbox", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={pdf}", html.as_uri()], check=True, capture_output=True)
    html.unlink()
    print("ok", pdf, f"{pdf.stat().st_size / 1e3:.0f} ko")


if __name__ == "__main__":
    main()
