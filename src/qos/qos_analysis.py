"""Bloc B : indicateurs de qualité réseau (NordicDat) — page « Network Quality Monitoring ».

Comparaison LTE / 5G NSA : brute, puis ajustée (régression du log-débit sur la technologie
en contrôlant SINR, RSRP, vitesse, opérateur et bande) pour séparer l'effet technologie des
conditions radio et du trajet. Données finlandaises / suédoises / norvégiennes : aucune
transposition au réseau marocain.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

from .. import config as CFG
from ..plots import SERIES, TEXT2, plt, save


def main():
    d = pd.read_csv(CFG.PROCESSED / "qos_measurements.csv", parse_dates=["measured_at"])
    kpi = d.groupby("technology").agg(
        measurements=("dl_mbps", "size"), dl_mean=("dl_mbps", "mean"), dl_median=("dl_mbps", "median"),
        ul_mean=("ul_mbps", "mean"), ul_median=("ul_mbps", "median"),
        delay_median=("delay_ms", "median"), sinr_mean=("sinr", "mean"), no_service=("no_service", "mean"))
    kpi["delay_mean_excl_outliers"] = d[~d.delay_outlier].groupby("technology").delay_ms.mean()
    kpi.round(4).to_csv(CFG.TAB / "qos_kpi_by_technology.csv")
    op = d.groupby(["operator_label", "technology"]).agg(n=("dl_mbps", "size"), dl_median=("dl_mbps", "median"),
                                                         delay_median=("delay_ms", "median"),
                                                         no_service=("no_service", "mean"))
    op[op.n >= 100].round(4).to_csv(CFG.TAB / "qos_kpi_by_operator.csv")
    sinr = d.groupby(["technology", "sinr_class"]).dl_mbps.agg(["size", "median"])
    sinr.round(3).to_csv(CFG.TAB / "qos_dl_by_sinr_class.csv")

    # effet ajusté de la technologie sur le log-débit
    m = d[(~d.no_service) & (d.dl_mbps > 0)].copy()
    m["log_dl"] = np.log(m.dl_mbps)
    fit = smf.ols("log_dl ~ C(technology, Treatment('LTE')) + sinr + rsrp + speed_kmh + C(operator_label) + C(band)",
                  data=m).fit(cov_type="cluster", cov_kwds={"groups": m.run_id})
    raw = smf.ols("log_dl ~ C(technology, Treatment('LTE'))", data=m).fit(cov_type="cluster",
                                                                           cov_kwds={"groups": m.run_id})
    key = "C(technology, Treatment('LTE'))[T.5G NSA]"
    adj = dict(raw_ratio=float(np.exp(raw.params[key])), adjusted_ratio=float(np.exp(fit.params[key])),
               adjusted_ci=[float(np.exp(x)) for x in fit.conf_int().loc[key]], r2=float(fit.rsquared),
               n=int(fit.nobs), clusters=int(m.run_id.nunique()))
    json.dump(dict(kpi=kpi.round(4).reset_index().to_dict(orient="records"), adjusted=adj),
              open(CFG.TAB / "qos_summary.json", "w"), ensure_ascii=False, indent=1)

    # figures
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.6))
    techs = ["LTE", "5G NSA"]
    col = {"LTE": SERIES[0], "5G NSA": SERIES[1]}
    for ax, (var, lab, clip) in zip(axes, [("dl_mbps", "débit descendant (Mbit/s)", 250),
                                          ("ul_mbps", "débit montant (Mbit/s)", 12),
                                          ("delay_ms", "latence (ms)", 400)]):
        bins = np.linspace(0, clip, 50)
        for t in techs:
            x = d.loc[d.technology == t, var].dropna().clip(upper=clip)
            ax.hist(x, bins=bins, histtype="step", lw=2, color=col[t], density=True, label=f"{t} (méd. {x.median():.1f})")
        ax.set_xlabel(lab)
        ax.set_yticks([])
        ax.legend(fontsize=8)
    axes[0].set_title("Distributions LTE / 5G NSA (NordicDat)")
    save(fig, CFG.FIG / "17_qos_distributions.png")

    fig, ax = plt.subplots(figsize=(8, 3.6))
    order = ["< 0 dB (bord de cellule)", "0-13 dB (moyen)", "13-20 dB (bon)", "≥ 20 dB (excellent)"]
    x = np.arange(len(order))
    for i, t in enumerate(techs):
        v = sinr.loc[t].reindex(order)["median"]
        ax.bar(x + (i - 0.5) * 0.38, v, width=0.36, color=col[t], label=t)
    ax.set_xticks(x, order, fontsize=8)
    ax.set_ylabel("débit DL médian (Mbit/s)")
    ax.set_title("Débit descendant médian selon la qualité radio (SINR)")
    ax.legend()
    save(fig, CFG.FIG / "18_qos_sinr.png")

    g = d.groupby(["grid_lat", "grid_lon"]).agg(n=("dl_mbps", "size"), dl=("dl_mbps", "median")).reset_index()
    g = g[g.n >= 20]
    fig, ax = plt.subplots(figsize=(7, 4.5))
    sc = ax.scatter(g.grid_lon, g.grid_lat, c=g.dl, s=np.clip(g.n / 10, 8, 80), cmap="Blues", edgecolor="#666666", lw=0.3)
    fig.colorbar(sc, ax=ax, label="débit DL médian (Mbit/s)")
    ax.set_xlabel("longitude")
    ax.set_ylabel("latitude")
    ax.set_title("Carte des mesures (maille ~0,05° x 0,1°)")
    save(fig, CFG.FIG / "19_qos_carte.png")
    print(kpi.round(2).to_string())
    print(adj)
    return adj


if __name__ == "__main__":
    main()
