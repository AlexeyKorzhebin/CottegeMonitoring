#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python3 -c 'from generate_dashboards import efficiency_install_sql; print(efficiency_install_sql())' |
  ssh elion "sudo -nu postgres psql -X -1 -v ON_ERROR_STOP=1 -d cottage_monitoring -c 'SET LOCAL ROLE cottage' -f -"
