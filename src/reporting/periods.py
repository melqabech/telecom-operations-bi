"""Périodes de reporting (semaine ISO, mois) et calcul de la dernière période complète."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class Period:
    frequency: str          # "weekly" | "monthly"
    start: pd.Timestamp     # premier jour (00:00)
    end: pd.Timestamp       # dernier jour (00:00)
    cut: pd.Timestamp       # instant d'observation = fin du dernier jour, borné par la date d'extraction

    @property
    def label(self) -> str:
        if self.frequency == "weekly":
            y, w, _ = self.start.isocalendar()
            return f"{y}-S{w:02d}"
        return self.start.strftime("%Y-%m")

    @property
    def title(self) -> str:
        if self.frequency == "weekly":
            return f"semaine {self.label[-2:]} ({self.start:%d/%m} au {self.end:%d/%m/%Y})"
        mois = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
                "octobre", "novembre", "décembre"][self.start.month - 1]
        return f"{mois} {self.start.year}"

    def previous(self, as_of: pd.Timestamp) -> "Period":
        return make_period(self.frequency, self.start - pd.Timedelta(days=1), as_of)


def make_period(frequency: str, day, as_of: pd.Timestamp) -> Period:
    """Période (semaine lundi-dimanche ou mois civil) qui contient ``day``."""
    d = pd.Timestamp(day).normalize()
    if frequency == "weekly":
        start = d - pd.Timedelta(days=d.weekday())
        end = start + pd.Timedelta(days=6)
    elif frequency == "monthly":
        start = d.replace(day=1)
        end = start + pd.offsets.MonthEnd(0)
    else:
        raise ValueError(f"fréquence inconnue : {frequency}")
    cut = min(end + pd.Timedelta(days=1), as_of)
    return Period(frequency, start, end, cut)


def last_complete_period(frequency: str, as_of: pd.Timestamp) -> Period:
    """Dernière période dont le dernier jour est atteint par les données."""
    p = make_period(frequency, as_of, as_of)
    if p.end.normalize() > as_of.normalize():
        p = p.previous(as_of)
    return p


def periods_between(frequency: str, first, last, as_of: pd.Timestamp) -> list[Period]:
    out, p = [], make_period(frequency, last, as_of)
    first = pd.Timestamp(first).normalize()
    while p.end >= first:
        out.append(p)
        p = p.previous(as_of)
    return out[::-1]
