# Cottage Monitoring — Logic Machine MQTT Client

Клиентское приложение для контроллера LogicMachine. Публикует телеметрию (events, state, meta) в MQTT-брокер сервера мониторинга, получает команды, поддерживает RPC.

## Поля конфигурации

| Поле | Описание |
|------|----------|
| house_id | ID дома (1–64 символа) |
| device_id | ID контроллера |
| env_mode | `prod` или `dev` (префикс топиков) |
| mqtt_host | Хост брокера (напр. elion.black-castle.ru) |
| mqtt_port | Порт (8883 для TLS) |
| mqtt_username, mqtt_password | Учётные данные MQTT |
| mqtt_use_tls | TLS (всегда включён) |
| client_id | Опционально (по умолчанию house_id-device_id) |
| debug_level | 0=выкл, 1=логи сброса буфера, 2=все отладочные логи |
| batch_interval | Интервал отправки буфера (с), 0 = немедленно (default 1.5) |
| batch_max_size | Сброс буфера при достижении размера, 0 = без лимита (default 50) |
| snapshot_interval | Периодический snapshot (с), 0 = выкл (default 300) |
| throttle | Макс. events/с, 0 = без ограничения (default 0) |
| buffer_size | Размер буфера при offline |
| event_sleep | Пауза после KNX-события (с), default 0 (daemon 1.1.4 не спит в handler) |
| loop_sleep | Пауза главного цикла (с), default 0.25 |

## Установка

### 1. Копирование файлов на контроллер

Контроллер не поддерживает SCP, используется **lftp** (FTP).

Перед FTP-загрузкой скрипт проверяет MQTT-подписку розетки и обработку всех четырёх
измерений в Lua. Для установки активного `mqtt_listen` используйте
`python3 deploy/lm-resident-update.py` из корня проекта. Эта команда также
проверяет поступление новых показаний в рабочую БД.

Пароли — в локальном `secrets/lm.env` (не в git; шаблон `secrets/lm.env.example`):

```bash
cp secrets/lm.env.example secrets/lm.env   # один раз, заполнить пароли
./deploy/lm-apps.sh pause-wd
./deploy/lm-apps.sh stop
./deploy/deploy-lftp.sh                    # data/ + daemon/
./deploy/lm-apps.sh start
./deploy/lm-apps.sh health
./deploy/lm-watchdog-update.sh             # обновить Resident watchdog без Web UI
```

Полный runbook: `specs/002-logicmachine-mqtt-client/quickstart.md` (раздел «Обновление на LM без Web UI»), находки — `research.md` R-017.

Учётки контроллера (LAN): FTP `apps`, веб `admin` — значения паролей только в `secrets/lm.env`.

Или вручную (пароль из env после `source secrets/lm.env`):
```bash
lftp -u "$LM_FTP_USER","$LM_FTP_PASSWORD" "ftp://$LM_HOST" -e "
cd data/cottage-monitoring
lcd cm-client
mirror -R .
bye
"
```

### 2. Установка приложения

В веб-интерфейсе LogicMachine: **Settings → Apps → Install**.

### 3. Регистрация daemon

Daemon автоматически регистрируется. Путь: `/daemon/cottage-monitoring/daemon.lua`.

## Настройка

1. Открыть приложение **Cottage Monitoring** в Apps
2. Открыть **Config**
3. Заполнить house_id, device_id, mqtt_host, mqtt_port, mqtt_username, mqtt_password
4. Нажать **Save** — daemon перезапустится

## Quickstart

1. `./deploy/deploy-lftp.sh` (пароли из `secrets/lm.env`)
2. LM → Apps → Install Cottage Monitoring
3. Config → house_id, device_id, MQTT учётные данные → Save
4. Daemon подключается к MQTT, публикует meta, snapshot, слушает groupwrite
5. **Выгрузить в файл** — JSON с объектами
6. **Выгрузить в MQTT** — принудительная публикация meta+snapshot

## Надёжность (v1.1)

- **Reconnect с backoff**: при обрыве MQTT daemon повторяет `reconnect`/`connect` с задержкой 2→60 с (не одноразовая попытка).
- **Проверка `loop()`**: ненулевой код → помечает соединение разорванным.
- **pcall** вокруг connect и тела главного цикла — ошибка итерации не убивает daemon.
- **Heartbeat**: `storage.cm_heartbeat` каждый цикл; при долгом offline (>300 с) — пересоздание MQTT-клиента.
- **Watchdog (Resident)**: `scripts/watchdog-resident.lua` — soft → hard. Для hard HTTP-рестарта один раз на LM (Scripting console):
  `config.set('cottage-monitoring', 'lm_admin_password', '…')` — пароль не в git. Перед деплоем daemon: `./deploy/lm-apps.sh pause-wd`.
- **Диагностика**: UI + `health_get.lp` + retained `…/v1/status/health`.
- **MQTT loop**: всегда вызывать `loop()` (и offline); ошибка loop — только numeric `rc ~= 0` (иначе reconnect-storm на LM).
- **Деплой daemon**: FTP `daemon/cottage-monitoring/daemon.lua`, цикл stop→put→start.

### Установка watchdog

**Первый раз (Web UI):** LM → Scripting → Resident → Add, sleep 60 с, вставить `scripts/watchdog-resident.lua`.

**Обновление (без Web UI):** `./deploy/lm-watchdog-update.sh` — см. quickstart R-017.

## Проверка

- **Status**: Daemon зелёный в Apps
- **Диагностика** в UI: MQTT online, heartbeat age, reconnects
- **Выгрузить в файл** — скачивание JSON
- **Выгрузить в MQTT** — meta + snapshot при подключённом MQTT

## Надёжная доставка истории

Все найденные KNX `groupwrite`/`groupresponse` (любой GA/тип данных) сначала
добавляются в локальный append-only журнал; история уходит через
`[dev/]cm/<house>/<device>/v1/history/batch` с QoS 1. Обычные `events` и
`events/batch` больше не публикуются; live `state/*` сохраняется.

Envelope: `{stream_id:"32-hex-chars",batch_id:"first:last", events:[{event_id:"123",ts,ga,value,...}]}`.
`event_id` — монотонный номер, общий для этого устройства и сохраняемый после
опустошения очереди. `stream_id` создаётся из 16 байт системной случайности только
при создании нового журнала и атомарно сохраняется в checkpoint до публикации.
Сервер обязан дедуплицировать по house/device/stream_id/event_id и
публиковать `{stream_id:"32-hex-chars",batch_id:"first:last"}` в `history/ack` **после commit** всей пачки.
Клиент сверяет оба поля ACK. До точного ACK клиент повторяет неизменную пачку каждые 10 секунд. Потеря ACK,
переподключение, остановка сервера и ошибка БД не удаляют очередь. После рестарта
пачки могут перегруппироваться, идентификаторы событий остаются прежними.

Настройки `config` приложения:

- `history_path`: `/home/apps/store/daemon/cottage-monitoring/history.jsonl`;
- `history_max_events`: 300000 (около 50 часов при 100 событиях/мин);
- `history_max_bytes`: 134217728 (128 MiB, фактический срок зависит от размера);
- размер пачки: существующий `batch_max_size`, ограниченный 1–100.

В памяти хранятся числовые смещения записей и одна пачка, payload backlog остаётся
на диске. ACK и периодическая атомарная компактация освобождают журнал. Верхние
границы ограничивают очередь; при заполнении новые события отвергаются, старые
не удаляются молча. В MQTT health видны `history_pending`, `history_bytes`,
`history_rejected`, `history_error`; отказ записи также отражён в `cm_last_error`.
`throttle` по-прежнему действует до постановки событий в очередь; для полной
истории нужен `throttle=0`.

Журнал закрывается после каждой записи; это сохраняет данные при рестарте
процесса. Lua не предоставляет `fsync`, поэтому гарантия при отключении питания
зависит от LM/файловой системы. Оборванная последняя запись восстанавливается
атомарной перезаписью валидного префикса; повреждение любой завершённой записи журнала останавливает
replay с явной ошибкой. Нельзя удалять журнал при обычном обновлении: это уничтожит недоставленные данные.
При его явном пересоздании новый `stream_id` предотвращает коллизии старых ACK и
event_id. Непустой старый журнал без `stream_id` блокирует отправку и добавление с явной
ошибкой `legacy journal has no stream_id`; файл сохраняется для ручной миграции.
Такая версия журнала на контроллер не разворачивалась. Новый пустой файл получает
новый stream_id и начинает последовательность с 1.

Проверка локальной логики очереди: `lua cm-client/tests/history.lua`.
Перед обновлением нужно сверить скачанный активный daemon с репозиторием,
проверить writable path/место и MQTT ACL на `history/batch`/`history/ack`, сначала
обновить сервер, затем адресно daemon. Полный `mirror -R` не нужен. После запуска
проверить рост очереди при недоступном сервере и её опустошение с историческими
временами после восстановления; MQTT PUBACK сам по себе не означает запись БД.
