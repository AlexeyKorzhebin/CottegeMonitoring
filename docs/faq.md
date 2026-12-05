# FAQ и разборы инцидентов

Короткие ответы «что случилось и что делать». Детали по Grafana — в
[`server/deploy/grafana/README.md`](../server/deploy/grafana/README.md), по ingest —
в [`specs/001-server-mqtt-ingestor/quickstart.md`](../specs/001-server-mqtt-ingestor/quickstart.md).

---

## 28–29 ноября 2026: данные пропали из Grafana на ~21 час

### Симптомы

- Панели Grafana пустые, плитка «Дом online» выключена.
- `events` не пополняется: последняя запись **2026-11-28 20:18:49 UTC**.
- Алерт `Cottage house offline or stale` — `Alerting` с **23:25 МСК 28.11**,
  повтор каждые 4 ч; снялся в **20:06 МСК 29.11** после починки.

### Что при этом НЕ было сломано

| Что | Факт |
|-----|------|
| Канал дом ↔ облако | LM переподключился к брокеру в **23:21:51 МСК** и публиковал `status/health` |
| Команды облако → LM | Контроллер отвечал на `cmd` (проверено no-op командой: ack за ~1 c) |
| Порты / firewall | 8883, 80, 443 открыты; 5432/6379/1883 доступны только localhost + docker0 — так и задумано |
| Watchdog на LM | Демон был здоров (heartbeat свежий), watchdog ни при чём |

То есть «связь с облаком» не терялась: телеметрия шла, но её некому было записать в БД.

### Причина

1. **23:19 МСК 28.11** сервер перезагрузился (вчерашняя оптимизация закончилась
   обновлением ядра `5.15.0-173` → `5.15.0-204`).
2. При загрузке **PostgreSQL и Redis стартовали раньше**, чем появился интерфейс
   `docker0`. Забиндиться на `172.17.0.1` они не смогли и остались только на
   `127.0.0.1`. Сервисы при этом `active` — по `systemctl status` всё выглядело здоровым.
3. Ingestor ходит в БД через `host.docker.internal`, то есть `172.17.0.1:5432`.
   Там никто не слушал → на каждое MQTT-сообщение:

   ```
   ConnectionRefusedError: [Errno 111] Connection refused → host.docker.internal:5432
   ```

4. Контейнер не падал: ошибка ловилась на каждое сообщение. Снаружи — «Up»,
   `/health` отвечает, в БД тишина.

### Почему не восстановилось само

PostgreSQL и Redis не перебиндиваются на `172.17.0.1` без рестарта. Drop-in
`zz-wait-docker0.conf`, который ждёт появления `docker0`, был добавлен **только
для mosquitto** — поэтому MQTT работал, а БД нет.

### Как починили

- `systemctl restart postgresql` и `systemctl restart redis-server` — сразу
  появились `172.17.0.1:5432` и `172.17.0.1:6379`, данные пошли.
- Добавлены drop-in'ы `zz-wait-docker0.conf` для `postgresql@.service` и
  `redis-server.service` (mosquitto переведён на проверку через `/sys/class/net/docker0`).
- [`server/deploy/elion-bind-docker0.sh`](../server/deploy/elion-bind-docker0.sh)
  теперь создаёт эти drop-in'ы сам — фикс переживает переустановку.
- Обнулён 10-ГБ лог контейнера (error-шторм), добавлена ротация
  `--log-opt max-size=50m --log-opt max-file=3` в юниты.

### Диагностика за 2 минуты (на elion)

```bash
# 1. Слушают ли БД и Redis docker-мост? Должны быть строки 172.17.0.1:5432 и 172.17.0.1:6379
sudo ss -lntp | grep -E ':(5432|6379) '

# 2. Что думает сам сервис?
curl -s http://127.0.0.1:8321/health   # db_connected / redis_connected / mqtt_connected

# 3. Есть ли в логах отказы соединения?
sudo docker logs --tail 50 cottage-monitoring 2>&1 | grep -i 'connection refused'

# 4. Свежесть данных
sudo -u postgres psql -d cottage_monitoring -Atc "select now() - max(ts) from events;"
```

Если в п.1 нет `172.17.0.1` — рестарт соответствующего сервиса и проверка
drop-in'а `systemctl cat postgresql@16-main.service | grep -A3 wait-docker0`.

### Профилактика

- Не удалять drop-in'ы `zz-wait-docker0.conf`.
- После перезагрузки сервера проверять п.1 из чек-листа выше (одна команда).
- Алерт `Cottage house offline or stale` — рабочая вторая линия; если он молчит,
  смотреть Telegram-контур (см. ниже).

---

## Сообщение «🚨 Контроль пути доставки» — что это

Это **не** алерт Grafana и **не** сбой связи с домом. Это отдельный сторож
OpenClaw (`delivery-path-watch`) на elion: он смотрит журнал доставки уведомлений
за окно ~6 часов и кладёт отчёт в
`/home/openclaw/.openclaw/workspace/archive/delivery-path-watch/`.

### Что было в отчёте 2026-11-29T09:00Z

```json
"gateway_state": "active",  "gateway_up": true,
"failed_queue_files": [],   "stale_temp_files": [],
"failure_logs": 1,          "success_logs": 0,
"status": "alexey-needed"
```

Единственная ошибка в окне:

```
Nov 29 08:35:44 [telegram] embedded run agent end:
runId=skill-workshop-review:4fa425a4-… isError=true
model=gpt-6.1-sol provider=openai failoverReason=context_overflow
```

### Как читать

- `gateway_state=active`, очередей нет, «застрявших» временных файлов нет —
  **транспорт доставки жив**.
- `failoverReason=context_overflow` — упал **прогон агента**
  (`skill-workshop-review`), у модели закончился контекст. Это ошибка
  приложения/агента, а не сети и не Telegram.
- Сторож ставит `alexey-needed`, потому что в окне есть строка с ошибкой и нет
  строк об успешной доставке (`success_logs=0`).

### Что делать

1. Разобрать/перезапустить прогон `skill-workshop-review`: сократить историю,
   вложения или размер prompt — из-за этого обычно и переполняется контекст.
2. Если `success_logs=0` повторяется — проверить, отправлялись ли сообщения
   вообще, либо совпадают ли маркеры успеха с форматом журнала.
3. Если отчёты приходят регулярно с той же строкой — ограничить контекст
   прогона или отключить этот runId, иначе сторож будет постоянно требовать участия.

### Чем отличается от алертов Grafana

| Контур | Кто шлёт | Куда смотреть |
|--------|----------|---------------|
| Grafana `cottage-house-stale` / `cottage-lm-load15-high` | contact point `cottage-telegram` | `/etc/cottage-monitoring/telegram.env`, логи `grafana-server` |
| «Контроль пути доставки» | OpenClaw `delivery-path-watch` | `~/.openclaw/workspace/archive/delivery-path-watch/`, журнал gateway |

Оба контура независимы: поломка одного не отменяет второй.

---

## Частые вопросы

**Grafana пустая, а дом `online` — с чего начать?**
Проверить свежесть `events` (п.4 выше). Если данные есть, а панель пустая —
datasource `cottage-monitoring-pg` и конкретный GA. Если данных нет — п.1–3.

**Данные идут, но панель «No data».**
Чаще всего неверный GA/формат `ga` (`current_state` хранит дефисы, `events` — слэши)
или у панели свой `timeFrom` и диапазон уже окна.

**Откуда тариф в панелях «Стоимость»?**
Сельский тариф Московской области, одноставочный (однозонный) учёт,
с 01.10.2026 по 31.12.2026 — три диапазона за месяц:
до 3900 кВт·ч — **7,46**, 3901–6000 — **8,04**, свыше 6000 — **10,86 ₽/кВт·ч**
(распоряжение № 396-Р от 29.12.2025). Стоимость считается прогрессивно:
каждый диапазон оплачивается по своей ставке. Тарифы вынесены в переменные
дашборда (`tariff1/2/3`), дефолты — в `generate_dashboards.py`; месяцы до
01.10.2026 считаются по тарифам I–III кварталов (6,29 / 6,67 / 6,77).

**Почему «Часы горения» по свету иногда пустые?**
Считаются по событиям `1/2/*`. Если ingestor был недоступен, переключения за этот
период не записались — таблица наполнится по мере новых переключений.
