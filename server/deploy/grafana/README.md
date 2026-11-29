# Grafana dashboards — Cottage Monitoring

Provisioned dashboards for house telemetry from PostgreSQL/TimescaleDB
(`cottage_monitoring.events` + `current_state` + `objects`).

## Source of truth (backup)

Всё восстанавливаемое лежит в **этом git-репозитории** (GitHub `CottegeMonitoring`):

| Что | Путь |
|-----|------|
| Генератор панелей / SQL | `generate_dashboards.py` |
| JSON дашбордов (артефакт генератора) | `dashboards/cottage_*.json` |
| Provisioning | `provisioning/` |
| Деплой на elion | `deploy.sh`, `deploy_alerts.sh` |
| Иконки света | `icons/` |

На сервере править JSON **нельзя** — источник = git → `./deploy.sh`.
Секреты (`grafana-db.password`, `grafana-mcp.token`, telegram.env) только на elion, не в git.

Timeseries: `spanNulls` = **1 ч** по умолчанию; на **AI-SRV** истории — **24 ч** (VRAM почти не шлётся, пока не изменится). Разрыв при более длинной тишине или между сырыми точками &gt; 2 суток. Реле/свет — state-timeline.

## Dashboards (folder **Cottage**)

| UID | Title | Contents |
|-----|-------|----------|
| `cottage-overview` | Overview | Instant: online, auto-heat, Total P, daily kWh, outdoor °C; lights & floor relays tables; room air temps |
| `cottage-energy` | Electricity | Power/Q/S/PF/Hz; Total P & per-phase P; Urms/Irms; hourly kWh |
| `cottage-climate` | Climate | Air temp & humidity timeseries; weather now; floor vs setpoint; relay history |
| `cottage-lights` | Lights | Colored ON/OFF tiles + 0/1 history by floor |
| `cottage-batteries` | Batteries | Zigbee battery % table |
| `cottage-lm-load` | LM Load | loadavg 1/5/15 мин (GA `34/1/6..8`); суточная статистика |
| `cottage-ai-srv` | AI-SRV | GPU-хост: online, °C, RPM, PWM, serial, защита; GPU/CPU/RAM/диск; розетка AI-SRV_Switcher on/off `32/6/6` + Вт/А/В/кВт·ч `35/1/20`–`23` (не GPU `35/1/10`); последняя авария (`35/1/1`–`19`) |

URLs (behind nginx):

- https://elion.black-castle.ru/grafana/d/cottage-overview/
- https://elion.black-castle.ru/grafana/d/cottage-energy/
- https://elion.black-castle.ru/grafana/d/cottage-climate/
- https://elion.black-castle.ru/grafana/d/cottage-lights/
- https://elion.black-castle.ru/grafana/d/cottage-batteries/
- https://elion.black-castle.ru/grafana/d/cottage-lm-load/
- https://elion.black-castle.ru/grafana/d/cottage-ai-srv/

HA Lovelace «Графики» (`ha.black-castle.ru`) встраивает Electricity и Batteries iframe'ом: для этого в `[security]` Grafana нужен `allow_embedding = true` (`grafana-embedding.ini.snippet`). Cookie Grafana не шарится между поддоменами `ha.` и `elion.`, поэтому рамка может остаться пустой — в Lovelace остаются markdown-ссылки (нужен логин Grafana). Анонимный Grafana **не** включать.

## Selected metrics (from house inventory)

Kept the curated / high-signal set; dropped raw meter internals and unused stubs.

- **Energy:** `32/1/35` Total P, per-phase P/U/I, PF, Hz, hour/daily/total kWh
- **Air:** все Zigbee `33/1/*` temp/humidity (12 комнат) + улица `32/5/*`; тамбура воздуха нет
- **Heat:** все зоны ТП из `manage_warm_floor` (floor `1/3/*`, setpoint `1/6/*`, relay `1/5/*`, auto `1/7/1`); история реле — state-timeline как у света (жёлтый строб)
- **Lights:** status GAs `1/2/*` (instant + history)

- **LM / monitoring:** loadavg `34/1/6` (1м), `34/1/7` (5м), `34/1/8` (15м) — дашборд `cottage-lm-load`, алерт load15 > 2.0
- **AI-SRV:** GPU-хост `35/1/1`–`35/1/19` — дашборд `cottage-ai-srv` (цвета °C/RPM/PWM; −1 на графиках не прячем; защита GPU 84 °C). Розетка `32/6/6` + `35/1/20`–`23` (мощность розетки ≠ GPU `35/1/10`). История AI-SRV сидит `current_state`, если в `events` ещё нет точек. Live z2m name: `AI-SRV Switcher` (пробел, R-031).

## Cursor / MCP access (elion)

Grafana on elion is **OSS** — Grafana Assistant CLI (Cloud A2A) **не работает**.
Для вопросов по графикам из Cursor используем **mcp-grafana**:

1. Service account `cursor-mcp` (Editor), token: `/etc/cottage-monitoring/grafana-mcp.token` (на elion)
2. Локально токен: `~/.config/grafana-mcp/token`
3. Cursor MCP (`~/.cursor/mcp.json`) → server `grafana` → `https://elion.black-castle.ru/grafana`

После правки mcp.json: **Cursor → Reload Window** / перезапуск MCP.

## Deploy


```bash
./server/deploy/grafana/deploy.sh
```

Creates read-only role `cottage_grafana`, datasource UID `cottage-monitoring-pg`,
and file-provisions JSON under `/var/lib/grafana/dashboards/cottage`.

DB password: `/etc/cottage-monitoring/grafana-db.password` (server only, not in git).

### Alerts (Telegram)

Secrets file on elion (preferred):

```bash
# /etc/cottage-monitoring/telegram.env  (root:root 600)
TELEGRAM_BOT_TOKEN=...
TELEGRAM_CHAT_ID=...
```

Example: `server/deploy/telegram.env.example`. Fallback: OpenClaw gateway process env.

```bash
./server/deploy/grafana/deploy_alerts.sh
```

Creates contact point `cottage-telegram`, route `team=cottage`, alerts:
- **Cottage house offline or stale**
- **Cottage LM load15 high** (`34/1/8` > 2.0 for 10m → Telegram warning)

## Notes

- `current_state.ga` may use dash form (`1-2-3`); SQL normalizes with `replace(ga,'-','/')`.
- Timeseries use `$__timeGroupAlias` over `events` (hypertable) to downsample.
- Instant light tiles: Canvas + PNG at `/usr/share/grafana/public/img/cottage/` (SQL returns absolute HTTPS URL; Grafana `getPublicOrAbsoluteUrl` otherwise prefixes `build/`). Stat cannot embed images.
- Light history: state-timeline strobes from raw `events` plus last state at `$__timeFrom()` (bar width = on/off duration).
- Instant heat Stat tiles: `now() AS time` + `ORDER BY time, metric` (Grafana long→wide needs time-sorted rows; otherwise **No data**).
- Auto-refresh: 30s (Overview/Energy/Climate/Lights/AI-SRV), 1m (Batteries, LM Load).
- Grafana 12 stores provisioned dashboards in unified storage (may not show in classic `dashboard` sqlite table).
