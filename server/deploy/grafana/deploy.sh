#!/usr/bin/env bash
# Deploy CottageMonitoring Grafana datasource + dashboards to elion.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"

echo "== generate dashboards =="
python3 "$ROOT/generate_dashboards.py"

echo "== compare panel inventory with production =="
inventory=$(mktemp -d)
trap 'rm -rf "$inventory"' EXIT
ssh elion 'if test -d /var/lib/grafana/dashboards/cottage; then
  tar -C /var/lib/grafana/dashboards/cottage -cf - .
else
  tar -cf - -T /dev/null
fi' | tar -C "$inventory" -xf -
python3 "$ROOT/check_panel_inventory.py" "$inventory" "$ROOT"/dashboards/cottage_*.json "$@"

echo "== ensure remote staging dir =="
ssh elion 'mkdir -p /tmp/cottage-grafana-dashboards'
scp "$ROOT"/dashboards/cottage_*.json \
  "$ROOT/../../alembic/sql/energy_monthly_uncached.sql" \
  "$ROOT/provisioning/dashboards/cottage_dashboards.yaml" \
  "$ROOT/date-formats.conf" \
  "$ROOT"/icons/light-on-128.png \
  "$ROOT"/icons/light-off-128.png \
  "$ROOT"/icons/light-on.svg \
  "$ROOT"/icons/light-off.svg \
  elion:/tmp/cottage-grafana-dashboards/

bash "$ROOT/deploy_efficiency.sh"

echo "== remote install =="
ssh elion 'bash -s' <<'REMOTE'
set -euo pipefail

echo "== synchronize monthly calculation with dashboard tariffs =="
# Migrations 011 and 012 install the cache and its scheduled job. Keep later changes to the
# dashboard calculation and the saved totals in sync in the same transaction.
sudo -u postgres psql -X -v ON_ERROR_STOP=1 -d cottage_monitoring <<'SQL'
BEGIN;
SET LOCAL ROLE cottage;
SELECT md5(prosrc) AS previous_calculation FROM pg_proc
WHERE oid = 'public.energy_monthly_uncached(timestamptz,timestamptz,text)'::regprocedure \gset
\i /tmp/cottage-grafana-dashboards/energy_monthly_uncached.sql
UPDATE public.energy_monthly_cache SET dirty = true
WHERE NOT dirty AND :'previous_calculation' <> (
    SELECT md5(prosrc) FROM pg_proc
    WHERE oid = 'public.energy_monthly_uncached(timestamptz,timestamptz,text)'::regprocedure
);
COMMIT;
SET ROLE cottage;
CALL public.energy_monthly_sync();
SQL
# Retire the legacy timer only after the database scheduler has taken over.
if [[ -f /etc/systemd/system/cottage-energy-monthly.timer ]]; then
  ready=$(sudo -u postgres psql -XAt -v ON_ERROR_STOP=1 -d cottage_monitoring <<'SQL'
SELECT EXISTS (
    SELECT FROM timescaledb_information.jobs j
    JOIN timescaledb_information.job_stats s USING (job_id)
    WHERE j.proc_schema = 'public' AND j.proc_name = 'energy_monthly_refresh_job'
      AND j.scheduled AND s.last_run_status = 'Success'
);
SQL
)
  if [[ "$ready" == "t" ]]; then
    sudo systemctl disable --now cottage-energy-monthly.timer
    sudo rm -f /etc/systemd/system/cottage-energy-monthly.{service,timer}
    sudo systemctl daemon-reload
  else
    echo "Legacy timer is still active pending a successful TimescaleDB run (migration 012)." >&2
  fi
fi

echo "== ensure Business Charts plugin version =="
PLUGIN_VERSION=$(sudo python3 -c 'import json; print(json.load(open("/var/lib/grafana/plugins/volkovlabs-echarts-panel/plugin.json"))["info"]["version"])' 2>/dev/null || true)
if [[ "$PLUGIN_VERSION" != "7.3.0" ]]; then
  sudo grafana cli plugins install volkovlabs-echarts-panel 7.3.0
fi

PASS_FILE=/etc/cottage-monitoring/grafana-db.password
sudo mkdir -p /etc/cottage-monitoring
if [[ ! -f "$PASS_FILE" ]]; then
  openssl rand -base64 24 | sudo tee "$PASS_FILE" >/dev/null
  sudo chmod 640 "$PASS_FILE"
fi
# readable by root for this script
PASS=$(sudo cat "$PASS_FILE")

echo "== DB role cottage_grafana =="
# Escape single quotes for SQL password literal
PASS_SQL=${PASS//\'/\'\'}
sudo -u postgres psql -v ON_ERROR_STOP=1 -d cottage_monitoring <<SQL
DO \$\$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'cottage_grafana') THEN
    CREATE ROLE cottage_grafana LOGIN PASSWORD '${PASS_SQL}';
  ELSE
    ALTER ROLE cottage_grafana WITH LOGIN PASSWORD '${PASS_SQL}';
  END IF;
END
\$\$;
GRANT CONNECT ON DATABASE cottage_monitoring TO cottage_grafana;
GRANT USAGE ON SCHEMA public TO cottage_grafana;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO cottage_grafana;
ALTER DEFAULT PRIVILEGES FOR ROLE cottage IN SCHEMA public GRANT SELECT ON TABLES TO cottage_grafana;
SQL

echo "== datasource provisioning =="
sudo mkdir -p /etc/grafana/provisioning/datasources /etc/grafana/provisioning/dashboards
sudo tee /etc/grafana/provisioning/datasources/cottage_monitoring.yaml >/dev/null <<YAML
apiVersion: 1

datasources:
  - name: Cottage Monitoring
    uid: cottage-monitoring-pg
    type: postgres
    access: proxy
    url: 127.0.0.1:5432
    user: cottage_grafana
    isDefault: false
    editable: false
    jsonData:
      database: cottage_monitoring
      sslmode: disable
      postgresVersion: 1600
      timescaledb: true
    secureJsonData:
      password: "${PASS}"
YAML

sudo install -m 644 /tmp/cottage-grafana-dashboards/cottage_dashboards.yaml \
  /etc/grafana/provisioning/dashboards/cottage_dashboards.yaml

echo "== dashboards =="
sudo mkdir -p /var/lib/grafana/dashboards/cottage
sudo install -o grafana -g grafana -m 644 \
  /tmp/cottage-grafana-dashboards/cottage_*.json \
  /var/lib/grafana/dashboards/cottage/

echo "== light icons =="
sudo mkdir -p /usr/share/grafana/public/img/cottage
sudo install -m 644 \
  /tmp/cottage-grafana-dashboards/light-on-128.png \
  /tmp/cottage-grafana-dashboards/light-off-128.png \
  /tmp/cottage-grafana-dashboards/light-on.svg \
  /tmp/cottage-grafana-dashboards/light-off.svg \
  /usr/share/grafana/public/img/cottage/

echo "== Russian date formats =="
sudo mkdir -p /etc/systemd/system/grafana-server.service.d
sudo install -m 644 /tmp/cottage-grafana-dashboards/date-formats.conf \
  /etc/systemd/system/grafana-server.service.d/cottage-date-formats.conf
sudo systemctl daemon-reload

echo "== reload grafana =="
sudo systemctl restart grafana-server
sleep 3
systemctl is-active grafana-server

# Verify DB login
PGPASSWORD="$PASS" psql -h 127.0.0.1 -U cottage_grafana -d cottage_monitoring -c \
  "SELECT count(*) AS states FROM current_state WHERE house_id='house';"

ls -la /var/lib/grafana/dashboards/cottage/
echo "OK: Cottage Grafana dashboards deployed"
REMOTE
