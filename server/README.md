# CottageMonitoring Server

FastAPI + MQTT Ingestor for cottage monitoring system. Receives telemetry from houses via MQTT, stores in PostgreSQL/TimescaleDB, caches current state in Redis, and exposes REST API for external systems.

## Architecture

Single asyncio event loop:
- FastAPI for REST API
- aiomqtt subscriber for MQTT ingestion
- Command retry scheduler (periodic check for timed-out commands)

## Tech Stack

- Python 3.12
- FastAPI, uvicorn
- aiomqtt
- SQLAlchemy 2.x (async), asyncpg
- PostgreSQL + TimescaleDB
- Redis
- Prometheus (metrics)
- structlog

## Server

- **Host**: elion.black-castle.ru
- **Production**: monitoring.black-castle.ru (port 8321)
- **Dev**: monitoring-dev.black-castle.ru (port 8322)

## Quick Start

### Local development (SSH tunnel)

```bash
# Terminal 1: SSH tunnel to elion (PostgreSQL, Redis, MQTT)
ssh -L 5432:localhost:5432 -L 6379:localhost:6379 -L 1883:localhost:1883 elion -N

# Terminal 2: Run server
cd server
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp deploy/cottage-monitoring.dev.env .env
alembic upgrade head
uvicorn cottage_monitoring.main:app --host 127.0.0.1 --port 8322 --reload
```

### Production (Docker + systemd on elion)

```bash
ssh elion
cd /opt/cottage-monitoring/server
sudo docker build -t cottage-monitoring:latest -f deploy/Dockerfile .
sudo cp deploy/cottage-monitoring.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable cottage-monitoring
sudo systemctl start cottage-monitoring
```

## API

- **Docs (Swagger UI)**: `/docs`
- **Health**: `/health`
- **Metrics**: `/metrics` (Prometheus; access restricted in nginx)

## Tests

Integration and contract tests use server DB, Redis, MQTT (via SSH tunnel):

```bash
# Terminal 1: SSH tunnel
ssh -L 5432:localhost:5432 -L 6379:localhost:6379 -L 1883:localhost:1883 elion -N

# Terminal 2: Run tests
cd server
cp .env.test.example .env.test   # or create from example
pip install -e ".[dev]"
pytest -v
```

Unit tests only (no tunnel needed): `COTTAGE_USE_SERVER_FOR_TESTS=0 pytest tests/unit/ -v`

### Cleanup MQTT topics (dev/test)

Clear retained messages on dev/ and test/ topics to reduce clutter in MQTT client UI:

```bash
cd server && python scripts/cleanup_mqtt_topics.py
```

Requires SSH tunnel to elion (or local MQTT broker). Loads config from `.env.test` or `.env`.

### Cleanup dev database tables

Clear all tables in `cottage_monitoring_dev`:

```bash
cd server && python scripts/cleanup_dev_db.py
```

Requires `DB_URL` in `.env` or `.env.test`. For remote DB — SSH tunnel to elion.

## Project Structure

```
server/
├── src/cottage_monitoring/
│   ├── main.py           # FastAPI app + lifespan (MQTT, retry loop)
│   ├── config.py
│   ├── logging_config.py
│   ├── metrics.py
│   ├── api/              # FastAPI routers
│   ├── models/           # SQLAlchemy ORM
│   ├── schemas/          # Pydantic schemas
│   ├── services/         # Business logic (ingestor, state, event, command, etc.)
│   ├── mqtt/             # aiomqtt client, topic parser
│   └── db/               # Async session
├── tests/
│   ├── unit/
│   ├── integration/
│   └── contract/
├── deploy/
│   ├── Dockerfile
│   ├── docker-compose.yml
│   ├── cottage-monitoring.service
│   ├── cottage-monitoring-dev.service
│   ├── nginx/cottage-monitoring.conf
│   └── *.env
├── alembic/
├── pyproject.toml
└── README.md
```

### Durable delivery (0.3.12)

`[dev/]cm/<house>/<device>/v1/history/batch` принимает
`{"stream_id":"persistent-journal-uuid","batch_id":"1:50","events":[{"event_id":"1","ts":1700000000,"ga":"1/2/3","value":42}]}`.
ACK на `history/ack` (`{"stream_id":"persistent-journal-uuid","batch_id":"1:50"}`, QoS 1, без retain) отправляется
только после commit событий, актуального состояния и курсора доставки в PostgreSQL.
При ошибке БД ACK отсутствует; повтор после потери ACK безопасен.

Клиент хранит журнал и следующий `event_id` на диске атомарно; ID — положительное
десятичное число `< 2^63`, строго возрастает в пределах устройства, включая перезапуск
и опустошение очереди. Клиент отправляет единственный последовательный batch за раз.
Сервер хранит один high-water cursor на house/device/stream_id, независимо от retention событий.
`stream_id` создаётся для нового журнала и сохраняется на диске вместе с очередью.
При потере/пересоздании журнала новый stream_id позволяет безопасно начать ID с 1.
В пределах прежнего stream_id нельзя сбрасывать счётчик. ACK содержит тот же stream_id и batch_id. ID доставляются без пропусков; batch с разрывом относительно committed cursor
не получает ACK до доставки пропущенных событий. Старые события сохраняются с исходным `ts`,
но не заменяют более новое состояние. Исходный `seq` сохраняется в `raw_json`; колонка
`events.seq` у reliable событий NULL, чтобы старый уникальный индекс seq/ts не терял
события при перезапуске. Legacy topics поддерживаются, но reliable клиент не должен
дублировать историю через `events` / `events/batch`. Replay не доказывает online.

Перед запуском клиента обновить production image и применить `alembic upgrade head`
(миграция 009). Проверка изолированной схемы на PostgreSQL:
`COTTAGE_DELIVERY_TEST_DB_URL=<async SQLAlchemy URL> pytest tests/integration/test_delivery_isolated.py`.
Тест создаёт и удаляет только собственную случайную схему.
