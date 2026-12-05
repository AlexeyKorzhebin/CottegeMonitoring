# MQTT Topic Contracts v1

**Namespace**: `{prefix}cm/<house_id>/<device_id>/v1/` (где `{prefix}` — конфигурируемый `MQTT_TOPIC_PREFIX`)
**Broker**: Mosquitto на `elion.black-castle.ru` (localhost:1883 с сервера, SSH tunnel с dev-машины)
**Client ID**: `cottage-monitoring-server` (prod) / `cottage-monitoring-dev` (dev)

---

## Dev/Prod Topic Isolation

Для изоляции dev- и prod-потоков на одном MQTT-брокере используется конфигурируемый
префикс топиков `MQTT_TOPIC_PREFIX`:

| Окружение | `MQTT_TOPIC_PREFIX` | Wildcard подписка | Пример топика |
|-----------|--------------------|--------------------|---------------|
| **Production** | *(пусто)* | `cm/+/+/v1/#` | `cm/house-01/lm-main/v1/events` |
| **Dev/Staging** | `dev/` | `dev/cm/+/+/v1/#` | `dev/cm/house-01/lm-main/v1/events` |

Контроллеры LogicMachine публикуют **только** в prod-топики (`cm/<house_id>/<device_id>/v1/...`).
Dev-данные создаются тестовыми клиентами с префиксом `dev/`.

**MQTT Client ID** также различается по окружению для предотвращения конфликтов
сессий на одном брокере.

---

## Device Model

В одном доме (`house_id`) может быть один или несколько контроллеров LogicMachine (`device_id`).
Каждый контроллер управляет только одним домом или его частью.
Отношение: House 1:N Device, Device N:1 House.

`device_id` уникален в рамках дома. Примеры: `lm-main`, `lm-floor2`, `lm-heating`.

Каждый контроллер:
- Имеет свой LWT (status/online)
- Публикует свою meta/objects (свой набор объектов)
- Получает команды, адресованные именно ему
- Имеет собственный MQTT Client ID

---

## Subscriptions (Server subscribes)

| Pattern | QoS | Retain | Purpose |
|---------|-----|--------|---------|
| `{prefix}cm/+/+/v1/history/batch` | 1 | no | Доставка сохранённых событий из журнала LM |
| `{prefix}cm/+/+/v1/events` | 0/1 | no | Журнал событий (одиночные) |
| `{prefix}cm/+/+/v1/events/batch` | 0/1 | no | Пакет событий (один send) |
| `{prefix}cm/+/+/v1/state/ga/+` | 1 | yes | Последнее состояние объектов (одиночные) |
| `{prefix}cm/+/+/v1/state/batch` | 1 | no | Пакет состояний (один send) |
| `{prefix}cm/+/+/v1/meta/objects` | 1 | yes | Полная схема объектов |
| `{prefix}cm/+/+/v1/meta/objects/chunk/+` | 1 | yes | Чанки схемы объектов |
| `{prefix}cm/+/+/v1/status/online` | 1 | yes | Retain при connect, payload `status=online` |
| `{prefix}cm/+/+/v1/status/offline` | 1 | yes | LWT, payload `status=offline` |
| `{prefix}cm/+/+/v1/cmd/ack/+` | 0/1 | no | Подтверждения команд |
| `{prefix}cm/+/+/v1/rpc/resp/+/+` | 0/1 | no | Ответы RPC |

Wildcard subscription: `{prefix}cm/+/+/v1/#`

## Publications (Server publishes)

| Topic | QoS | Retain | Purpose |
|-------|-----|--------|---------|
| `{prefix}cm/<house_id>/<device_id>/v1/history/ack` | 1 | no | Запись подтверждённой пачки в БД завершена |
| `{prefix}cm/<house_id>/<device_id>/v1/cmd` | 1 | no | Команды управления |
| `{prefix}cm/<house_id>/<device_id>/v1/rpc/req/<client_id>` | 0/1 | no | RPC запросы |

---

## Topic Parsing

```
{prefix}cm/<house_id>/<device_id>/v1/<rest...>
```

Topic parser сначала отбрасывает `MQTT_TOPIC_PREFIX` (если задан), затем разбирает
оставшуюся часть по стандартной структуре `cm/<house_id>/<device_id>/v1/<rest>`.

| rest | Message Type | Handler |
|------|-------------|---------|
| `history/batch` | HISTORY_BATCH | delivery_service.handle_history_batch() |
| `events` | EVENT | event_service.handle() |
| `events/batch` | EVENT_BATCH | event_service.handle_batch() |
| `state/ga/<ga>` | STATE | state_service.handle() |
| `state/batch` | STATE_BATCH | state_service.handle_batch() |
| `meta/objects` | META_FULL | schema_service.handle_full() |
| `meta/objects/chunk/<n>` | META_CHUNK | schema_service.handle_chunk() |
| `status/online` | STATUS | house_service.handle_status() |
| `status/offline` | STATUS | house_service.handle_status() |
| `cmd/ack/<request_id>` | CMD_ACK | command_service.handle_ack() |
| `rpc/resp/<client_id>/<request_id>` | RPC_RESP | rpc_service.handle_resp() |

---

## Message Schemas

### Подтверждаемая история

Клиент отправляет в `history/batch` поля `stream_id`, `batch_id` и массив
`events`. В каждом событии есть исходное время `ts` и строка `event_id`
с последовательным номером начиная с 1. Нумерация общая для адресов KNX
данного контроллера. Повторное подключение и перезапуск сохраняют `stream_id`.

Сервер в одной транзакции сохраняет события, актуальные состояния и последний
принятый номер потока. После commit он возвращает в `history/ack` те же
`stream_id` и `batch_id`. Повтор уже записанной пачки получает подтверждение.
При пропуске номера сервер ждёт недостающих событий. Клиент хранит пачку до
получения соответствующего подтверждения и повторяет отправку автоматически.

### EVENT (events)

```json
{
  "ts": 1730000000,
  "seq": 123456,
  "type": "knx.groupwrite",
  "ga": "1/1/1",
  "id": 2305,
  "name": "Свет - крыльцо",
  "datatype": 1001,
  "value": true
}
```

Required: `ts`
Optional: all other fields

### EVENT_BATCH (events/batch)

Пакетная отправка событий — один MQTT publish вместо N. Снижает нагрузку на контроллер.

```json
{
  "events": [
    {"ts": 1730000000, "seq": 1, "type": "knx.groupwrite", "ga": "1/1/1", "id": 2305, "name": "...", "datatype": 1001, "value": true},
    {"ts": 1730000001, "seq": 2, "type": "knx.groupwrite", "ga": "1/1/2", "id": 2306, "name": "...", "datatype": 1001, "value": false}
  ]
}
```

Required: `events` (непустой массив)
Каждый элемент — EVENT schema (Required: `ts`)

### STATE (state/ga/*)

```json
{
  "ts": 1730000000,
  "value": true,
  "datatype": 1001
}
```

Required: `ts`, `value`, `datatype`

### STATE_BATCH (state/batch)

Пакетная отправка состояний — один MQTT publish вместо N. Снижает нагрузку на контроллер.

```json
{
  "states": [
    {"ga": "1-1-1", "ts": 1730000000, "value": true, "datatype": 1001},
    {"ga": "1-1-2", "ts": 1730000000, "value": 21.5, "datatype": 9}
  ]
}
```

Required: `states` (непустой массив)
Каждый элемент: `ga` (str), `ts` (number), `value`, `datatype`. GA в формате address с `/` заменённым на `-` (например `1-1-1`).

### META_FULL (meta/objects)

```json
{
  "ts": 1730000000,
  "schema_version": 1,
  "schema_hash": "sha256:...",
  "count": 189,
  "objects": [
    {
      "id": 2305,
      "address": "1/1/1",
      "name": "Свет - крыльцо",
      "datatype": 1001,
      "units": "",
      "tags": "control, light, outside",
      "comment": ""
    }
  ]
}
```

Required: `ts`, `schema_hash`, `count`, `objects`

### META_CHUNK (meta/objects/chunk/N)

```json
{
  "ts": 1730000000,
  "schema_version": 1,
  "schema_hash": "sha256:...",
  "count": 189,
  "chunk_no": 1,
  "chunk_total": 3,
  "objects": [...]
}
```

Required: `ts`, `schema_hash`, `count`, `chunk_no`, `chunk_total`, `objects`

### STATUS (`status/online`, `status/offline`)

Online:
```json
{"ts": 1730000000, "status": "online", "version": "1.0.0"}
```

Offline (LWT):
```json
{"ts": 1730000000, "status": "offline"}
```

Required: `ts`, `status`

### CMD (cmd) — published by server

Single:
```json
{"request_id": "uuid", "ga": "1/1/1", "value": 1}
```

Batch:
```json
{
  "request_id": "uuid",
  "items": [
    {"ga": "1/1/1", "value": 1},
    {"ga": "2/1/10", "value": 21.5}
  ]
}
```

Required: `request_id`, (`ga` + `value`) or `items`

Daemon restart (daemon >= v1.1.3; server endpoint `POST /houses/{house_id}/restart-daemon`):
```json
{"request_id": "uuid", "action": "restart"}
```
Daemon отвечает ack (`results: [{"action":"restart","applied":true}]`), затем через ~2 с завершает процесс (`error`), LM Apps supervisor перезапускает его. Применение: «зомби»-телеметрия (002 R-016).

### CMD_ACK (cmd/ack/*)

```json
{
  "ts": 1730000000,
  "request_id": "uuid",
  "status": "ok",
  "results": [
    {"ga": "1/1/1", "applied": true, "error": null}
  ]
}
```

Required: `ts`, `request_id`, `status`

### RPC_REQ (rpc/req/*) — published by server

```json
{
  "request_id": "uuid",
  "method": "snapshot",
  "params": {"scope": "all"}
}
```

### RPC_RESP (rpc/resp/*/*)

```json
{
  "request_id": "uuid",
  "ok": true,
  "chunk_no": 1,
  "chunk_total": 1,
  "result": {}
}
```
