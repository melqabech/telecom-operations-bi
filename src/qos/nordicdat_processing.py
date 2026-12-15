"""Bloc B : préparation du dataset public NordicDat (qualité de service LTE / 5G-NSA).

Source : Miekkala, Pyykönen, Drainakis, « NordicDat: A Cross-Border Predictive QoS
Dataset », Zenodo, 2024, record 10964584 (licence CC-BY-4.0). Mesures réalisées en
voiture près des frontières Finlande / Suède / Norvège, janvier-mars 2024.

Ce bloc reste INDÉPENDANT des interventions simulées : il ne représente ni le réseau
marocain ni les sites du bloc A, et aucune jointure n'est faite entre les deux.

Unités d'origine : débits en kilo-octets/s (convertis en Mbit/s), délai (ping) en ms,
vitesse en m/s (convertie en km/h). Codes spéciaux : delay = -1 -> mesure absente,
service_status = -1 -> pas de service.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .. import config as C

URL = "https://zenodo.org/api/records/10964584/files/nordicdat.csv/content"
RAW_FILE = C.RAW / "nordicdat.csv"


def download():
    import urllib.request
    if not RAW_FILE.exists():
        urllib.request.urlretrieve(URL, RAW_FILE)
    return RAW_FILE


def classify(x, bins, labels):
    return pd.cut(x, bins=bins, labels=labels, right=False).astype(object)


def prepare(raw: pd.DataFrame):
    rep = {"rows_initial": len(raw), "duplicates": int(raw.duplicated().sum())}
    d = raw.drop_duplicates().copy()
    d["measured_at"] = pd.to_datetime(d.timestamp, unit="s").dt.round("ms")
    d = d.sort_values("timestamp").reset_index(drop=True)
    # campagnes de mesure : nouvelle « run » après plus de 5 minutes sans mesure
    d["run_id"] = (d.timestamp.diff().fillna(1e9) > 300).cumsum().astype(int)
    d["measurement_id"] = np.arange(1, len(d) + 1)
    d["date"] = d.measured_at.dt.date
    d["hour"] = d.measured_at.dt.hour
    d["dl_mbps"] = (d.throughput_downlink * 8 / 1000).round(3)
    d["ul_mbps"] = (d.throughput_uplink * 8 / 1000).round(3)
    rep["delay_missing_code_-1"] = int((d.delay < 0).sum())
    d["delay_ms"] = d.delay.where(d.delay >= 0)
    # délais > 2 s : congestion / perte ; conservés mais signalés (la médiane y est robuste)
    d["delay_outlier"] = d.delay_ms > 2000
    rep["delay_outliers_gt_2s"] = int(d.delay_outlier.sum())
    d["no_service"] = d.service_status == -1
    rep["no_service_rows"] = int(d.no_service.sum())
    d["speed_kmh"] = (d.velocity_abs * 3.6).round(1)
    d["speed_class"] = classify(d.speed_kmh, [-0.1, 1, 50, 90, 1e9],
                                ["Arrêt", "< 50 km/h", "50-90 km/h", "> 90 km/h"])
    d["sinr_class"] = classify(d.sinr, [-1e9, 0, 13, 20, 1e9],
                               ["< 0 dB (bord de cellule)", "0-13 dB (moyen)", "13-20 dB (bon)", "≥ 20 dB (excellent)"])
    d["rsrp_class"] = classify(d.rsrp, [-1e9, -100, -90, -80, 1e9],
                               ["< -100 dBm (faible)", "-100 à -90 dBm (moyen)", "-90 à -80 dBm (bon)", "≥ -80 dBm (excellent)"])
    d["technology"] = d.ran.map({"LTE": "LTE", "5G-NSA": "5G NSA"})
    d["operator_label"] = "Opérateur " + d.operator.astype(str)
    d["grid_lat"] = (d.latitude / 0.05).round() * 0.05
    d["grid_lon"] = (d.longitude / 0.1).round() * 0.1
    keep = ["measurement_id", "measured_at", "date", "hour", "run_id", "latitude", "longitude", "elevation",
            "grid_lat", "grid_lon", "speed_kmh", "speed_class", "rsrp", "rsrq", "rssi", "sinr", "rsrp_class",
            "sinr_class", "band", "technology", "serving_cell_id", "operator_label", "service_status",
            "no_service", "delay_ms", "delay_outlier", "dl_mbps", "ul_mbps"]
    d = d[keep]
    rep["rows_final"] = len(d)
    rep["runs"] = int(d.run_id.nunique())
    rep["cells"] = int(d.serving_cell_id.nunique())
    return d, rep


def main():
    download()
    raw = pd.read_csv(RAW_FILE)
    d, rep = prepare(raw)
    d.to_csv(C.PROCESSED / "qos_measurements.csv", index=False)
    pd.Series(rep, name="value").to_csv(C.TAB / "qos_data_quality.csv")
    print(pd.Series(rep).to_string())
    return d


if __name__ == "__main__":
    main()
