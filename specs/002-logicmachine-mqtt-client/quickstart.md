# Quickstart: Logic Machine MQTT Client App

**Feature**: 002-logicmachine-mqtt-client  
**Целевая платформа**: LogicMachine controller

---

## Предварительные требования

- LogicMachine с поддержкой Apps и MQTT (mosquitto library)
- **Доступ к контроллеру**: FTP `ftp://apps@192.168.100.130` (штатный деплой); SSH/SFTP `root@192.168.100.130` (Dropbear, ключ `lm_estate`). Классический `scp` на Dropbear часто не работает — брать **SFTP** или lftp. Подробно **R-030**.
- **FTP / веб LM**: учётки `apps` / `admin`; пароли в локальном `secrets/lm.env` (gitignore), см. `secrets/lm.env.example` и **001 R-012**
- **Рестарт daemon**: надёжнее **stop → upload → start**:
  ```bash
  ./deploy/lm-apps.sh pause-wd
  ./deploy/lm-apps.sh stop
  ./deploy/deploy-lftp.sh
  ./deploy/lm-apps.sh start
  ./deploy/lm-apps.sh health
  ```
- MQTT-брокер: `elion.black-castle.ru:8883` (TLS), user `lm_estate`, ACL только `cm/house/#`
- Health JSON: `http://192.168.100.130/apps/data/cottage-monitoring/health_get.lp` (Basic Auth + Referer)

---

## Установка

### 1. Копирование файлов на контроллер

Контроллер для автодеплоя — **lftp** (FTP). OpenSSH `scp` на Dropbear ненадёжен; точечные правки с ключом — `sftp` / WinSCP (R-030).

**Критично:** runtime daemon читается из **`/daemon/cottage-monitoring/daemon.lua`**, не из `data/cottage-monitoring/daemon/`. Заливать нужно в FTP-путь `daemon/cottage-monitoring`.

**Рекомендуется** — скрипт деплоя (читает `secrets/lm.env`):
```bash
./deploy/deploy-lftp.sh
```

**Вручную** (после `source secrets/lm.env`):
```bash
lftp -u "$LM_FTP_USER","$LM_FTP_PASSWORD" "ftp://$LM_HOST" -e "
set xfer:clobber yes
cd data/cottage-monitoring
lcd cm-client
mirror -R .
bye
"
```

**Один файл** (daemon):
```bash
source secrets/lm.env
lftp -u "$LM_FTP_USER","$LM_FTP_PASSWORD" "ftp://$LM_HOST" -e "
set xfer:clobber yes
cd daemon/cottage-monitoring
lcd cm-client/daemon
put daemon.lua
bye
"
```

**Интерактивно**:
```bash
source secrets/lm.env
lftp -u "$LM_FTP_USER","$LM_FTP_PASSWORD" "ftp://$LM_HOST"
cd data/cottage-monitoring
lcd cm-client
mirror -R .
# или один файл: cd daemon; put ../daemon/daemon.lua
bye
```

### 2. Установка приложения

В веб-интерфейсе LogicMachine: **Settings → Apps → Install** (если приложение в Dev apps) или копирование в нужную директорию store.

### 3. Регистрация daemon

Daemon автоматически регистрируется при установке приложения. Путь: `/daemon/cottage-monitoring/daemon.lua`.

**Важно:** Daemon **не стартует при загрузке контроллера**, пока конфигурация не сохранена. Для Dev apps LM запускает daemon только после первого сохранения конфига (Config → Save). После отключения питания daemon может не подняться автоматически — в этом случае откройте приложение → Config → Save (достаточно сохранить без изменений).

---

## Настройка

1. Открыть **Settings → Apps** в веб-интерфейсе LM
2. В разделе **Dev apps** найти **Cottage Monitoring**, нажать на иконку (откроется главная страница)
3. Открыть **Config** — иконка шестерёнки в заголовке приложения (или пункт меню). *Примечание*: Config открывается в модальном окне; при первом запуске поля будут пустыми.
4. Заполнить обязательные поля (рекомендуемые значения для prod):
   - **house_id**: `house`
   - **device_id**: `lm-main`
   - **env_mode**: `prod`
   - **mqtt_host**: `elion.black-castle.ru`
   - **mqtt_port**: `8883`
   - **mqtt_username** / **mqtt_password**: учётные данные MQTT (напр. `lm_estate`)
5. Опционально (defaults daemon **v1.1.4**, R-028):

   | Поле | Default |
   |------|---------|
   | snapshot_interval | **300** (0 = выкл) |
   | throttle | **0** (без отбрасывания groupwrite) |
   | event_sleep | **0** (в handler 1.1.4 не используется) |
   | batch_interval | 1.5 |
   | batch_max_size | 50 |
   | loop_sleep | 0.25 |
   | buffer_size | 1000 |
   | client_id | `auto` |

6. Нажать **Save** — daemon перезапустится автоматически

Кнопка «Применить настройки для снижения нагрузки» / `apply_lowload.lp` — **heal**, не старый drop-lights профиль: `throttle=0`, `event_sleep=0`, `snapshot_interval=300`, batch 1.5 / loop 0.25. После деплоя daemon: вызвать `apply_lowload.lp` + restart; затем **«Выгрузить в MQTT»** или подождать ≤300 с snapshot.

---

## Проверка работы

1. **Health**: `health_get.lp` → `mqtt_connected:true`, растущий `heartbeat`, стабильный `started_ts`
2. **MQTT → сервер**: на elion в логах `schema_processed` / `device_status_updated`; в БД `houses.last_seen` свежий
3. **Команды (обратно)**: `POST /api/v1/houses/house/commands` (API key + write scope) или тест с localhost MQTT:
   ```bash
   mosquitto_pub -h 127.0.0.1 -p 1883 -t 'cm/house/lm-main/v1/cmd' \
     -m '{"request_id":"t1","ga":"1/1/1","value":false}'
   # ack: cm/house/lm-main/v1/cmd/ack/t1   (не голый cmd/ack — иначе timeout на сервере)
   ```
   Bool `false` в events/state должен остаться `false`, не `null` (см. research R-014: нельзя `ok and v or nil` в Lua).

### Watchdog (Resident)

Скрипт `cm-client/scripts/watchdog-resident.lua` — soft (`cm_force_restart`) → hard (HTTP restart), cooldown 5 мин.

**Установка:** Scripting → Resident (первый раз) **или** без Web UI — `./deploy/lm-watchdog-update.sh` (см. раздел ниже).

**Что ловит:** `heartbeat_stale` (>120 с), `no_heartbeat`, `mqtt_offline` (>600 с при `cm_mqtt_connected=false`).

**Что НЕ ловил до v1.1.3 (инцидент 2026-08-02, R-016):** процесс жив, MQTT/health online, heartbeat свежий, но **нет `events/batch`** — «зомби» localbus/батч. С **daemon v1.1.3 + обновлённым watchdog** ловится условием `events_stale`: MQTT online, а `cm_last_event_ts` старше `wd_events_stale_sec` (default **900 с**; `config.set('cottage-monitoring','wd_events_stale_sec', N)`, 0 = выключить). Для старых daemon (< v1.1.3, нет ключа) проверка не активируется. Серверный индикатор — `houses.last_seen` / алерт `cottage-house-stale` (001 quickstart).

**Hard restart:** на LM задать `config.set('cottage-monitoring', 'lm_admin_password', '…')` (не в git); иначе только soft-путь.

Перед деплоем daemon на время приглушить watchdog:
```bash
./deploy/lm-apps.sh pause-wd
# или ./deploy/lm-apps.sh hold-wd
```

**Workaround при пропаже телеметрии:** Config → Save (перезапуск daemon), `./deploy/lm-apps.sh restart`, или **удалённо через API** (daemon >= v1.1.3):
```bash
curl -X POST https://monitoring.black-castle.ru/api/v1/houses/house/restart-daemon \
  -H "Authorization: Bearer <API_KEY_WRITE>" -H 'Content-Type: application/json' \
  -d '{"comment":"recover zombie telemetry"}'
```
Проверка: `mosquitto_sub … cm/house/lm-main/v1/events/batch` на elion или свежий `last_seen` в БД.

---

## Ручные действия (index.lp)

- **Выгрузить в файл** — скачивание JSON с meta/objects и текущими значениями
- **Выгрузить в MQTT** — принудительная публикация meta + snapshot (требует подключённый MQTT)
- **Параметры подключения** — раскрываемая форма с дубликатом config (house_id, device_id, MQTT и др.), сохраняет через config_save.lp

---

## Деплой

```bash
./deploy/deploy-lftp.sh
```

Скрипт загружает приложение в `data/cottage-monitoring` и daemon в `daemon/cottage-monitoring`. Пароли — из `secrets/lm.env` (не в git; см. **001 R-012**).

---

## Обновление на LM без Web UI

Все команды — из корня репозитория, после `cp secrets/lm.env.example secrets/lm.env` и заполнения паролей. Подробности и находки — **R-017** в `research.md`.

### Учётки и пути

| Роль | Учётка | Где взять пароль |
|------|--------|------------------|
| FTP (заливка файлов) | `apps` | `LM_FTP_PASSWORD` в `secrets/lm.env` |
| HTTP Apps API (stop/start/health, `.lp`) | `admin` | `LM_ADMIN_PASSWORD` в `secrets/lm.env` |
| SSH / SFTP (respawn, диагностика) | `root` | ключ `~/.ssh/config` → `lm_estate` или `LM_SSH_PASSWORD` |

| Что | FTP-путь | Runtime / SSH |
|-----|----------|---------------|
| UI, `.lp`, health | `data/cottage-monitoring/` | `/home/apps/store/data/cottage-monitoring/` (то же дерево, что `/data/apps/store/data/…`) |
| Daemon (обязательно сюда) | `daemon/cottage-monitoring/daemon.lua` | `/home/apps/store/daemon/cottage-monitoring/daemon.lua` |

**Файлы в автоматизации — lftp/FTP.** `scp` не использовать. SFTP:

```bash
sftp -o IdentityFile=~/.ssh/id_ed25519_lm_estate root@192.168.100.130
ssh lm_estate 'ps w | grep -E "cottage-monitoring|scripting-resident"'
```

WinSCP: протокол **SFTP** (не SCP), ключ `.ppk`. Включить Dropbear и залить **свой** публичный ed25519 — JS в консоли System Config, см. **R-030**. Чужие ключи из вендорских PDF/PPK не брать.

Если SSH «Permission denied»: проверить, что Dropbear enabled и в `cfgid` лежит **наш** pubkey; после Submit подождать 2–3 с, не кликать повторно.

### Daemon + приложение (полный цикл)

```bash
./deploy/lm-apps.sh pause-wd    # не дать watchdog рестартить во время деплоя
./deploy/lm-apps.sh stop
./deploy/deploy-lftp.sh         # data/ + daemon/
./deploy/lm-apps.sh start
./deploy/lm-apps.sh health      # mqtt_connected, last_event_age
```

После деплоя daemon (R-028): `apply_lowload.lp` (heal: throttle=0, event_sleep=0, snapshot_interval=300) + restart; затем «Выгрузить в MQTT» или ≤300 с. Resident **`mqtt_listen` id=4** отдельно — [защищённый entrypoint](#resident-mqtt_listen-id4), daemon его не обновляет.

Один файл daemon без полного mirror:

```bash
source secrets/lm.env
./deploy/lm-apps.sh pause-wd && ./deploy/lm-apps.sh stop
lftp -u "$LM_FTP_USER","$LM_FTP_PASSWORD" "ftp://$LM_HOST" -e "
set xfer:clobber yes
cd daemon/cottage-monitoring
lcd cm-client/daemon
put daemon.lua
bye
"
./deploy/lm-apps.sh start && ./deploy/lm-apps.sh health
```

### Resident watchdog (без Scripting → Resident в браузере)

На проде: имя `watchdog-cm-mqtt`, **id=73**, sleep 60 с.

```bash
./deploy/lm-watchdog-update.sh      # id 73 по умолчанию
./deploy/lm-watchdog-update.sh 73   # явный id
```

Для id=4 используйте следующий раздел: передача `4` (включая `04`) останавливается до чтения секретов и загрузки файлов. Остальные положительные десятичные id поддерживаются; по умолчанию — 73.

Скрипт: FTP → `cm_wd_new.lua` + одноразовый `cm_script_update.lp` → `db:update('scripting', …)` → удаление stale `/var/run/gs-resident-73.pid` → spawn `lua /lib/genohm-scada/core/scripting-resident.lua 73`.

**Важно:** LM **не** пересоздаёт убитый resident-процесс сам (только при reboot). После `kill` без respawn watchdog молчит, хотя код в БД уже новый.

Проверка id и имени resident (одноразовый probe через FTP, см. R-017):

```bash
# загрузить probe, выполнить curl, удалить — или смотреть ps:
ssh root@192.168.100.130 "ps w | grep scripting-resident"
```

### Resident mqtt_listen id=4

Штатный entrypoint — `python3 deploy/lm-resident-update.py`. Он работает через аутентифицированные официальные `/scada-main/main/editor`, `/scripting/save` и `/scripting/status`, как Scripting UI. Save пересобирает исполняемую версию; status останавливает и снова включает resident. FTP helpers, `db:update`, ручная запись bytecode и SSH к LM для id=4 не нужны.

Нужны Python 3, Lua (`lua` в PATH или `--lua /path/to/lua`), `secrets/lm.env` с `LM_HOST`, `LM_ADMIN_USER`, `LM_ADMIN_PASSWORD`. Для сквозной проверки новых событий нужен штатный read-only доступ `ssh elion` → `sudo -nu postgres psql` к `cottage_monitoring` (настраивается `--events-ssh`; defaults `--house house --device lm-main`). Значения секретов и исходник live в вывод не попадают. Не запускайте одновременно с ручным редактированием этого resident в UI.

```bash
# Только настоящий Lua harness, полностью offline, без чтения секретов
python3 deploy/lm-resident-update.py --check-only
# Harness + read-only сравнение live; никогда не save/status/restart
python3 deploy/lm-resident-update.py --dry-run
# Если source совпадает: no-op с доказательством потока новых четырёх GA;
# иначе обновить известную live-версию из истории этого файла текущей ветки
python3 deploy/lm-resident-update.py
# Необязательно: сузить ожидаемую live-версию до выбранной ревизии
python3 deploy/lm-resident-update.py --expected-rev <deployed-commit> --dry-run
python3 deploy/lm-resident-update.py --expected-rev <deployed-commit>
```

До любой записи точная кандидатная копия исполняется в Lua sandbox без доступа к сети, KNX, shell, файловой системе и произвольным `require`. Harness требует подписку `zigbee2mqtt/AI-SRV Switcher` **с пробелом**, маппинг всех `35/1/20`–`35/1/23`, нулевую мощность, отбрасывание некорректных измерений и ON/OFF feedback. Из точной известной live-версии отдельно собирается инвентарь реальных `ON_CONNECT` subscriptions; кандидат обязан сохранить каждую подписку. Неизвестный live-код или невозможность безопасно получить инвентарь останавливают обновление. По умолчанию live-source должен точно совпасть с одной из версий `cm-client/scripts/mqtt_listen.lua` в Git-истории текущей ветки: обычный следующий деплой после коммита сам распознаёт предыдущую версию. `--expected-live /private/reviewed.lua` разрешает указать проверенную точную локальную копию. Не подставляйте непроверенный live dump ради обхода отказа.

Точное совпадение source и active означает no-op без save и restart. Сам флаг active не доказывает running; обычный no-op дополнительно подтверждает его новыми измерениями, сохраняя текущую версию даже при отказе проверки. `--dry-run` выполняет только быстрые проверки без ожидания телеметрии. Перед изменением проверяется доступность БД, а отсутствие свежих данных не блокирует восстановление пропавшей подписки. После запуска обязательны **новые реальные** `events` всех четырёх GA: `knx.groupwrite`/`knx.groupresponse`, правильные house/device, числовое неотрицательное значение, source `ts` и `server_received_ts` строго после checkpoint БД и не в будущем. Снимки, `current_state` и архивные таблицы не принимаются за эту проверку.

Перед Save создаётся приватный backup (`0600`) в `~/.local/state/cottage-monitoring/backups/`. После Save и status restart повторяются точный readback, active и отдельная проверка **новых** четырёх GA. Ожидание каждой стадии — до 180 с (`--wait-seconds`). При post-fail entrypoint возвращает предыдущий source через тот же Save, включает resident и проверяет восстановление; код возврата остаётся ненулевым, вывод отдельно сообщает, подтверждены ли новые события после rollback. Если другой оператор успел изменить source, автоматический rollback отказывается затирать его версию. Если связь с контроллером потеряна, восстановление может не подтвердиться; путь к точной резервной копии выводится для оператора.

Безопасный отрицательный сценарий (меняется только временная локальная копия):

```bash
candidate=$(mktemp)
python3 - "$candidate" <<'PY'
from pathlib import Path
import sys
source = Path('cm-client/scripts/mqtt_listen.lua').read_text()
Path(sys.argv[1]).write_text(source.replace('zigbee2mqtt/AI-SRV Switcher', 'zigbee2mqtt/AI-SRV_Switcher'))
PY
python3 deploy/lm-resident-update.py --source "$candidate" --dry-run
# Ожидается exit 1 / Lua harness rejected, ещё до обращения к LM
rm "$candidate"
python3 -m unittest discover -s deploy -p 'test_lm_resident_update.py'
```

### AI-SRV GPU mapping (`35/1`)

Исходники в репозитории, не в Web UI LM:

| Скрипт | Роль | Куда на LM |
|--------|------|------------|
| `cm-client/scripts/create-ai-srv-objects.lua` | одноразовый user-script: 19 объектов `35/1/1`–`35/1/19` | FTP → `data/cottage-monitoring/` + `.lp` `dofile` |
| `cm-client/scripts/mqtt_listen.lua` | resident **id=4** (`mqtt_listen`) | [Защищённый entrypoint](#resident-mqtt_listen-id4) `deploy/lm-resident-update.py` |

Розетка AI-SRV публикует JSON в LAN-топик `zigbee2mqtt/AI-SRV Switcher` (с пробелом).
Resident 4 передаёт `power` (Вт), `current` (А), `voltage` (В) и `energy` (кВт·ч)
в объекты `35/1/20`–`35/1/23` соответственно. Обратная связь `state` обновляет `32/6/6`.
После установки дождитесь следующей публикации Zigbee2MQTT и проверьте новые строки
по всем четырём адресам в `events`. Периодический снимок `current_state` имеет собственную дату.

`mqtt_listen` подписан на LAN MQTT `cooler-arduino/alex-neuro` и `cooler-arduino/alex-neuro/availability` (брокер `192.168.100.130:1883`). Это **не** облачные топики `cm/house` — в облако значения уходят через `knx_check` (`grp.update` для Zigbee JSON, иначе температура не освежает `updatetime` и полы уходят в fallback, R-029).

AI-SRV `35/1/*`: `ai_knx` + `AI_SRV_MIN_INTERVAL=15` (skip unchanged; changed — не чаще 15 с на GA). Availability `35/1/1` и `apply_ai_srv_offline_numerics` — `force`, без 15 с. Zigbee/JSON — `knx_check` = `grp.update` (нужен `updatetime` на температуре даже когда число то же; иначе fallback полов, R-029). DRM88-строки — `grp.checkupdate`.

Обновление resident 4 — только [штатный entrypoint](#resident-mqtt_listen-id4), источник `mqtt_listen.lua`, id **4**. Daemon cottage-monitoring не рестартовать: новые GA подхватит schema/groupwrite.

Снимок включённых скриптов LM на 2026-10-24 без вшитых секретов: `cm-client/scripts/lm-live/2026-10-24/`. Вне git остались light control и Setup watch dog timers (пароль admin в URL), `mqtt_listen` и zigbee send (пароль MQTT), погода Яндекса (API key), `telegram_listner` (токен бота). id 39 в снимке — текст до общей блокировки гостиной; на LM `docs/superpowers/plans/manage_warm_floor.lua`: потолок пола для всех комнат 32°C; пик датчиков гостиной 1/2 гасит оба её реле с 32°C; нет числа с любого из двух датчиков — оба реле OFF. С 2026-10-26 resident 71 меняет местами входы гостиной: IR14 → `1/3/6` (темп. гостиная 2), IR15 → `1/3/5` (темп. гостиная 1). Раньше зонд под плёнкой гостиной 1 публиковался как гостиная 2.

### Zigbee потолочники — params (`36/1|2/1–9`)

Виртуальные GA яркости / CCT / RGB для потолочных Tuya на 2 этаже. Реле KNX on/off **не менять** (`1/1/13` Тима, `1/1/15` холл, `1/1/14` кабинет) — только тег `zb_light_sync`. Read: `mqtt_listen` id=4. Write: merge фрагмента в live `zigbee_send` (пароль MQTT остаётся на LM, **не в git**). Sync при ON реле: event `zb_light_sync`, LWW по `updatetime` (**R-031**). Каталог: `cm-client/scripts/zb_ceiling_light_catalog.json`.

| Скрипт | Роль | Куда на LM |
|--------|------|------------|
| `cm-client/scripts/create-zb-ceiling-light-objects.lua` | одноразовый user-script: 18 объектов `36/1\|2/1–9` + тег реле | FTP → `data/cottage-monitoring/` + `.lp` `dofile` |
| `cm-client/scripts/mqtt_listen.lua` | resident **id=4**: status `36/2/*` из z2m JSON | [Защищённый entrypoint](#resident-mqtt_listen-id4) `deploy/lm-resident-update.py` |
| `cm-client/scripts/zigbee_send_ceiling_fragment.lua` | маппинг control `36/1/*` → `…/set` **без пароля** | merge в live event `zigbee_send` (не FTP-замена) |
| `cm-client/scripts/zb_light_sync.lua` | event, tag filter **`zb_light_sync`** | Scripting → Event / `db:insert` `scripting` |

**z2m friendly names**

| Зона | Реле | Write (`zigbee2mqtt/<name>/set`) | Status source |
|------|------|----------------------------------|---------------|
| Тима | `1/1/13` | группа **`Ceiling_lamps_tima`** (id 1: tima1+tima2; **не** два publish) | `Ceiling_lamp_tima1` (и опционально state группы); `tima2` status не пишет |
| Холл 2 | `1/1/15` | `Ceiling_lamp_hall_2_floor` | то же имя |
| Кабинет | `1/1/14` | `Ceiling_lamp_office` (re-pair) | то же имя |

**GA** (`36/1` control, `36/2` status; DPT 5 яркость 0–100 %, 9 CCT mired, 12 RGB uint32 `0xRRGGBB`):

| Зона | Param | Control | Status |
|------|-------|---------|--------|
| Тима | brightness | `36/1/1` | `36/2/1` |
| Тима | color_temp | `36/1/2` | `36/2/2` |
| Тима | rgb | `36/1/3` | `36/2/3` |
| Холл | brightness | `36/1/4` | `36/2/4` |
| Холл | color_temp | `36/1/5` | `36/2/5` |
| Холл | rgb | `36/1/6` | `36/2/6` |
| Кабинет | brightness | `36/1/7` | `36/2/7` |
| Кабинет | color_temp | `36/1/8` | `36/2/8` |
| Кабинет | rgb | `36/1/9` | `36/2/9` |

Имена: `Свет Zigbee - <Зона> - яркость|CCT|RGB` и `:status`. Теги control: `2floor, light, zigbee, zigbee_send`. Status: `2floor, light, zigbee, status`.

Конвертеры: brightness LM% ↔ z2m 0–254 (`round(pct*2.54)` / `round(bri/2.54)`); CCT as-is mired; RGB uint32 ↔ `{r,g,b}`. Guard `storage.zb_light_from_sync_align` глушит echo publish при выравнивании control←status.

**Порядок деплоя** (на LM, не на elion):

1. `create-zb-ceiling-light-objects.lua` — FTP + user-script / `dofile` (как AI-SRV). Skip уже существующих адресов.
2. `mqtt_listen.lua` — [штатный entrypoint](#resident-mqtt_listen-id4) для resident **id=4**. Daemon cottage-monitoring не рестартовать.
3. Merge `zigbee_send_ceiling_fragment.lua` в live `zigbee_send`: вставить helpers + `zigbee_send_ceiling_maybe` в существующий MQTT-publish path. Пароль MQTT **не копировать** в git и не заливать фрагмент вместо live-скрипта.
4. Поставить event `zb_light_sync` (источник `cm-client/scripts/zb_light_sync.lua`), tag filter **`zb_light_sync`**. Publish: глобал `ZB_CEILING_PUBLISH(ga, value)` в этом же event-скрипте после merge (mosquitto client из live `zigbee_send`). Без глобала скрипт логирует topic/payload и `zb_light_sync: need ZB_CEILING_PUBLISH`. Фрагмент helpers — FTP `data/cottage-monitoring/zigbee_send_ceiling_fragment.lua`; в sync **не** `dofile('….lua')` без абсолютного пути (LM = User script error).
5. Тег `zb_light_sync` на реле `1/1/13`, `1/1/14`, `1/1/15` (create-script пытается `grp.addtags`; если API нет — вручную в LM UI).
6. После правки event (`zigbee send` id=75 / `zb_light_sync` id=74): мало `db:update` + `script.reload` — движок читает bytecode `/lib/genohm-scada/scripting/<id>.lua`. UI Scripting → Save пересобирает файл сам. Для `mqtt_listen` id=4 это делает [штатный entrypoint](#resident-mqtt_listen-id4). Без пересборки крутится старый код (симптом: синий→белый через CCT `/set`).
7. Ручные тесты (design §9): Тима яркость 50% при включённом реле → оба ceiling, status ≈ 50; холл CCT затем RGB; кабинет; реле OFF → сменить brightness в LM → ON → лампа берёт control (sync ждёт ~1.5 с после ON); z2m UI затем OFF→ON → control подтягивается, лампа **не** откатывается; регресс торшер / подсветка кухни / тайфайтер. Массовый ON всех трёх зон — settle 1.5 с + gap 0.25 с между param; при сбое повторить по зоне.
8. **Cloud / HA / MCP** (design §12): SoT остаётся этими GA. После шага 1 — «Выгрузить в MQTT» / `force_export`, чтобы `36/*` попали в schema на elion. Ops `list_lights`/`set_lights` (brightness/color_temp/rgb) читают status / пишут control; в z2m облако не ходит.

### Конфиг и TLS без Web UI

| Действие | HTTP (admin + Referer) |
|----------|-------------------------|
| Отключить TLS verify (после смены цепочки брокера) | `GET …/tls_verify_off.lp` |
| Включить TLS verify (только с подходящим CA) | `GET …/tls_verify_on.lp` |
| Пауза watchdog на 5 мин | `./deploy/lm-apps.sh pause-wd` |
| Сохранить конфиг JSON | `POST …/config_save.lp` body `config={…}` |

Пример TLS off + restart:

```bash
source secrets/lm.env
curl -sS -u "$LM_ADMIN_USER:$LM_ADMIN_PASSWORD" -H "Referer: http://$LM_HOST/apps/" \
  "http://$LM_HOST/apps/data/cottage-monitoring/tls_verify_off.lp"
./deploy/lm-apps.sh restart
```

Hard restart watchdog требует на LM (один раз, Scripting console или через config):

```lua
config.set('cottage-monitoring', 'lm_admin_password', '…')
```

### Удалённый рестарт daemon (с сервера, без FTP)

Daemon >= v1.1.3, API write scope:

```bash
curl -X POST https://monitoring.black-castle.ru/api/v1/houses/house/restart-daemon \
  -H "Authorization: Bearer <API_KEY>" -H 'Content-Type: application/json' \
  -d '{"comment":"recover"}'
```

### Проверка телеметрии end-to-end

```bash
./deploy/lm-apps.sh health
# last_event_age должен быть малым; mqtt_connected: true

ssh elion "timeout 10 mosquitto_sub -h 127.0.0.1 -p 1883 -t 'cm/house/lm-main/v1/events/batch' -C 1"
ssh elion "sudo -u postgres psql -d cottage_monitoring -t -c \
  \"SELECT MAX(server_received_ts) FROM events WHERE house_id='house';\""
```

### Типичные ошибки (находки 2026-08)

| Симптом | Причина | Действие |
|---------|---------|----------|
| `mqtt_connected: false`, reconnect растёт | `mqtt_tls_verify=true` + цепочка YR2 на брокере | `tls_verify_off.lp` + restart |
| mosquitto: `tlsv1 alert unknown ca` | то же | verify off или CA под YR2 |
| health в MQTT «живой», events нет | retained `status/health` со старым ts | смотреть `last_event_age` / `events/batch` |
| watchdog hard restart не помогает | TLS/не тот сценарий | не путать с «зомби» localbus |
| Resident не стартует после kill | stale `gs-resident-N.pid` | `rm` pidfile + manual spawn (R-017) |
| `scp: not supported` / protocol error | Dropbear без классического SCP | `sftp` / WinSCP(SFTP) или lftp (R-030) |
| Деплой в `data/.../daemon/` | неверный путь | только `daemon/cottage-monitoring/` |

---

## Daemon не стартует после питания

По [документации LogicMachine](https://kb.logicmachine.net/misc/apps/) daemon должен запускаться при загрузке. Однако у Dev apps это часто не выполняется:

1. **Первый запуск:** daemon не активен, пока не сохранён конфиг (Config → Save).
2. **После отключения питания:** daemon может не запуститься автоматически.

**Что делать:** Config → Save (можно без изменений) — daemon перезапустится. Альтернатива — HTTP stop/start (см. выше).

---

## Operational notes (2026-07/08)

### Daemon v1.1.4 — snapshot heal, groupresponse, counted drops (2026-09-14)

Ответ на R-028 (свет в Grafana отставал от LM `grp`):

- localbus: `handle_bus_event` на `groupwrite` **и** `groupresponse` (не `groupread`).
- Defaults: `snapshot_interval=300`, `throttle=0`, `event_sleep=0`. `batch_interval=1.5`, `batch_max_size=50`, `loop_sleep=0.25` без изменений.
- `event_sleep` виден в health, в handler **нет** `os.sleep`. Throttle > 0 считает `dropped_throttle` / `dropped_nofind` (не silent).
- `force_export` (кнопка «Выгрузить в MQTT» / `export_mqtt.lp`) вызывает `publish_meta` и сбрасывает флаг. Периодический snapshot каждые 300 с при MQTT online.
- Heal-профиль: `apply_lowload.lp` / кнопка — throttle 0, event_sleep 0, snapshot 300. После деплоя: apply + restart, затем export или ≤300 с.
- **Деплой:** daemon (`deploy-lftp.sh`) **и** `mqtt_listen` id=4 ([штатный entrypoint](#resident-mqtt_listen-id4)).
- **R-029:** Zigbee JSON должен `grp.update` температуру, иначе `checkupdate`+float не двигает `updatetime`, полы уходят в fallback (`setpoint+k`) при живом воздухе. `ZB_STALE_SEC=1800` в `manage warm floors`.

### Daemon v1.1.3 — events_stale watchdog + remote restart (2026-08-03)

Ответ на R-016 (зомби-телеметрия 2026-08-02):

- Daemon пишет `cm_last_event_ts` (baseline при старте; обновление при каждом localbus-событии, персист через `hb()` раз в ~3 с — без роста нагрузки на storage).
- `status/health` и `health_get.lp` содержат `last_event_age` — видно «жив, но молчит».
- `ON_CONNECT` сбрасывает `cm_last_disconnect_ts` (исключает ложный многодневный `mqtt_offline`).
- Команда `{"action":"restart"}` в `cmd`: ack → самоперезапуск через ~2 с (через `error('cm_force_restart_remote')`). Серверный API: `POST /api/v1/houses/{house_id}/restart-daemon`.
- Watchdog: новое условие `events_stale` (default 900 с, `wd_events_stale_sec`); `wd_pause.lp`/`wd_hold.lp` также сбрасывают `cm_last_event_ts`.
- **Деплой:** обновить daemon (`deploy-lftp.sh`) и watchdog (`deploy/lm-watchdog-update.sh`); Web UI не обязателен — см. **R-017**.

### Daemon v1.1.2 — CPU / event batching (2026-07-18)

После compact rewrite v1.1.1 loadavg на LM вырос ~×1.8 (GA `34/1/6..8`). Причины: immediate dual-publish на каждое KNX-событие + `storage.set` heartbeat каждый цикл.

v1.1.2:
- **Event batching** снова активен: `batch_interval` (default 1.5) / `batch_max_size` (50) → `events/batch` + `state/batch` + retained `state/ga/*`
- Heartbeat в storage раз в **3 с** (watchdog stale = 120 с)
- Defaults: `loop_sleep=0.25`, `throttle=20`, `event_sleep=0.03`
- Offline buffer flush с yield каждые 20 msg
- Boot marker: `cm_boot=v112_start`

### Daemon v1.1.1 — надёжность MQTT на LM

- **Всегда** вызывать `client:loop(...)` даже пока offline — иначе TLS handshake не завершится и `ON_CONNECT` не придёт.
- Возврат `loop()` на LM часто `true` (успех). Ошибкой считать **только** `type(rc)=='number' and rc~=0`. Иначе reconnect-storm.
- Полный «толстый» daemon (~25KB, десятки top-level `local`) на этой LM может не стартовать; рабочий путь — компактный код (таблицы `C`/`S`, меньше локалей). Текущий runtime ~10KB: MQTT + localbus + meta/cmd + batch.
- Деплой: `set xfer:clobber yes` в lftp, путь `daemon/cottage-monitoring/daemon.lua`.

### TLS к брокеру

- Клиент по умолчанию: `tls_insecure_set(true)`. Opt-in: `mqtt_tls_verify=true` + `mqtt_cafile` (ISRG Root X1 в `certs/isrg-root-x1.pem`). Включить: `tls_verify_on.lp`, откат: `tls_verify_off.lp`.
- **2026-08-03: verify ВЫКЛЮЧЕН** (`tls_verify_off.lp`) — причина инцидента 02.08: verify + YR2-цепочка (после renew 29.07) = `tlsv1 alert unknown ca`, реконнект невозможен (R-016, дополнение). Не включать без CA, покрывающего текущую цепочку брокера.
- На брокере для LM нужна **короткая** цепочка (2 PEM). Автообновление: certbot + hook. Проверка: `server/scripts/check_mosquitto_cert.sh`.

### Агент OpenClaw / Hermes (не LM)

Dial-команды дома (MCP) лучше гонять отдельным OpenClaw-агентом на **gemini-3.5-flash** с минимальным контекстом — см. **001 R-014**. LM daemon на это не влияет.
### Команды и ack (после R-014)

- Ack в `cmd/ack/{request_id}`; в results — `applied` и эхо `value` (для отладки).
- После OFF в MQTT `events`/`state` должно быть `"value":false`, не `null` (см. `safe_getvalue`).

### Учётные данные LM

Пароли — в локальном `secrets/lm.env` (gitignore). В спеках только имена учёток и скрипты `./deploy/deploy-lftp.sh`, `./deploy/lm-apps.sh`. См. **001 R-012**.

### Инцидент: телеметрия остановилась (2026-08-02)

- **Корневая причина (уточнено 03.08):** `mqtt_tls_verify=true` + renew цепочки брокера 29.07 (R12→YR2) → реконнект невозможен; триггер — keepalive timeout ~13:07 МСК. Подробно — **R-016** (дополнение).
- **Фикс:** `tls_verify_off.lp` + restart; для профилактики — `events_stale` в watchdog (v1.1.3).
- **Обход:** `./deploy/lm-apps.sh restart`, `POST …/restart-daemon`, или Config→Save.
