#!/usr/bin/env bash
# Lancement planifié du reporting (Linux / macOS, cron).
# Exemple de crontab (crontab -e) :
#   # chaque lundi à 07:00 : rapport hebdomadaire de la semaine écoulée
#   0 7 * * 1  /chemin/vers/telecom-operations-bi/scripts/run_reporting.sh weekly
#   # le 1er de chaque mois à 07:30 : rapport mensuel du mois écoulé
#   30 7 1 * * /chemin/vers/telecom-operations-bi/scripts/run_reporting.sh monthly
# Variables facultatives : TOB_PG_DSN (source PostgreSQL), TOB_SMTP_HOST/PORT/USER/PASSWORD (envoi réel).
set -euo pipefail
cd "$(dirname "$0")/.."
FREQ="${1:-all}"
mkdir -p reports/automated/logs
LOG="reports/automated/logs/$(date +%Y%m%d_%H%M%S)_${FREQ}.log"
ARGS=(--frequency "$FREQ")
[ -n "${TOB_PG_DSN:-}" ] && ARGS+=(--source postgres --to-db)
[ -n "${TOB_SMTP_HOST:-}" ] && ARGS+=(--send)
python -m src.reporting.run "${ARGS[@]}" >"$LOG" 2>&1 || { echo "Échec du reporting, voir $LOG" >&2; exit 1; }
cat "$LOG"
