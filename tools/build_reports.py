"""Convertit les rapports Markdown de reports/ en PDF (pandoc -> HTML -> Chrome headless)."""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REP = ROOT / "reports"
DOCS = ["data_quality_report", "mdp_methodology", "final_report", "cahier_des_charges", "automatisation_reportings"]

CSS = """
@page { size: A4; margin: 18mm 16mm 18mm 16mm; }
body { font-family: 'Libre Franklin', 'Segoe UI', 'Helvetica Neue', Arial, sans-serif; font-size: 10.2pt;
       line-height: 1.45; color: #33302e; max-width: none; margin: 0; padding: 0; }
header#title-block-header { border-bottom: 3px solid #0d7680; margin-bottom: 14pt; padding-bottom: 8pt; }
h1.title { font-size: 21pt; margin: 0 0 4pt 0; color: #1a1817; }
p.subtitle { font-size: 12pt; margin: 0 0 4pt 0; color: #0d7680; }
p.date { color: #66605c; margin: 0; font-size: 9pt; }
h1 { font-size: 14.5pt; color: #0d7680; margin: 18pt 0 6pt; page-break-after: avoid; }
h2 { font-size: 12pt; margin: 14pt 0 5pt; page-break-after: avoid; }
blockquote { background: #fff1ec; border-left: 4px solid #990f3d; margin: 8pt 0; padding: 6pt 10pt; }
blockquote p { margin: 0; }
table { border-collapse: collapse; width: 100%; margin: 6pt 0 10pt; font-size: 9pt; page-break-inside: avoid; }
th { background: #f3ece8; text-align: left; font-weight: 600; }
th, td { border-bottom: 1px solid #e6dcd6; padding: 3pt 5pt; vertical-align: top; }
td[style*="right"], th[style*="right"] { font-variant-numeric: tabular-nums; }
code { font-family: 'DejaVu Sans Mono', Consolas, monospace; font-size: 8.6pt; background: #f6f1ee; padding: 0 2px; }
pre { background: #f6f1ee; padding: 6pt 8pt; font-size: 8.2pt; overflow-x: hidden; white-space: pre-wrap; page-break-inside: avoid; }
pre code { background: none; padding: 0; }
img { max-width: 100%; display: block; margin: 6pt auto; page-break-inside: avoid; }
figure { margin: 6pt 0 10pt; page-break-inside: avoid; }
figcaption { font-size: 8.5pt; color: #66605c; text-align: center; }
math[display="block"] { margin: 6pt 0; }
"""


def chrome():
    for c in ("google-chrome", "chromium", "chromium-browser"):
        if shutil.which(c):
            return c
    sys.exit("Chrome/Chromium introuvable")


def build(name: str, browser: str):
    md = REP / f"{name}.md"
    html = REP / f".{name}.html"
    css = Path(tempfile.gettempdir()) / "tob_report.css"
    css.write_text(CSS, encoding="utf-8")
    subprocess.run(["pandoc", str(md), "-s", "--mathml", "--embed-resources", "--resource-path", str(REP),
                    "-c", str(css), "-o", str(html), "--metadata", "lang=fr"], check=True)
    pdf = REP / f"{name}.pdf"
    subprocess.run([browser, "--headless=new", "--no-sandbox", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={pdf}", html.as_uri()], check=True, capture_output=True)
    html.unlink()
    print("ok", pdf.name, f"{pdf.stat().st_size / 1e3:.0f} ko")


def main():
    b = chrome()
    for n in DOCS:
        build(n, b)


if __name__ == "__main__":
    main()
