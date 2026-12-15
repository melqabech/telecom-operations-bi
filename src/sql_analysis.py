"""Exécute sql/analytical_queries.sql et enregistre chaque résultat en CSV."""
from __future__ import annotations

import re

import pandas as pd
import psycopg

from . import config as C
from .database_loader import DSN


def split_queries(text: str):
    parts = re.split(r"^-- name:\s*(\S+)\s*$", text, flags=re.M)
    for name, body in zip(parts[1::2], parts[2::2]):
        yield name, body.strip().rstrip(";")


def main(dsn: str = DSN):
    text = open(C.ROOT / "sql" / "analytical_queries.sql", encoding="utf-8").read()
    out = {}
    with psycopg.connect(dsn) as con:
        for name, q in split_queries(text):
            cur = con.execute(q)
            df = pd.DataFrame(cur.fetchall(), columns=[d.name for d in cur.description])
            df.to_csv(C.TAB / f"sql_{name}.csv", index=False)
            out[name] = df
            print(f"{name}: {len(df)} lignes")
    return out


if __name__ == "__main__":
    main()
