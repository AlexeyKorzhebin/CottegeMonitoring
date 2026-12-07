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

Для реле и света используется state-timeline. В истории розетки AI-SRV учитываются события измерений; время снимка контроллера не обновляет дату измерения.

## Dashboards (folder **Cottage**)

| UID | Title | Contents |
|-----|-------|----------|
| `cottage-overview` | Overview | Мощность, сегодня и вчера к тому же времени, расход и оценка за месяц, показание для передачи, свет и климат |
| `cottage-energy` | Electricity | Порог текущего диапазона, расход и оценка по дням и месяцам, почасовое сравнение, диагностика сети |
| `cottage-climate` | Climate | Воздух, влажность, отдельная шкала улицы, цель воздуха и состояние реле по адресам контроллера |
| `cottage-lights` | Lights | Состояние и история по этажам, время горения и пробелы наблюдения |
| `cottage-batteries` | Batteries | Заряд, время последнего события KNX, история выбранного устройства |
| `cottage-lm-load` | LM Load | loadavg 1/5/15 мин (GA `34/1/6..8`); 14 календарных дат по МСК, включая сегодня |
| `cottage-ai-srv` | AI-SRV | GPU-хост: online, °C, RPM, PWM, serial, защита; GPU/CPU/RAM/диск; последняя авария и измерения розетки (`35/1/20`–`23`) |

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
- **AI-SRV:** GPU-хост `35/1/1`–`35/1/19` — дашборд `cottage-ai-srv` (разные цвета и шкалы °C/RPM/PWM; −1 — разрыв, не участвует в среднем; online — свежие валидные events ≤3 мин с учётом availability; VRAM — занято из 64 GiB, сохранение неизменившихся значений по всем каналам при подтверждённой связи, разрыв на offline; авария одной записью; защита GPU 84 °C)

## Расход и стоимость

Оба дашборда считают расход по накопительному счётчику `32/1/59`. Месяцы и сутки начинаются по МСК.
Расчёт стоимости использует `ENERGY_TARIFFS` и пороги из [№ 396-Р](https://ktc.mosreg.ru/download/document/14554982).
Для стоимости за день накопление начинается с начала календарного месяца. За пределами дат, для которых
внесены ставки, показывается только расход. Первый блок обоих дашбордов показывает накопительное показание для передачи.
В Electricity дневной и месячный графики совмещают расход (линия, кВт·ч, правая ось) и стоимость
(столбцы, ₽, левая ось). Зелёная, жёлтая и красная части столбца относятся к трём
месячным тарифным диапазонам. При наведении видны расход, сумма и средняя ставка за выбранные сутки или месяц.
Electricity по умолчанию открывает 30 календарных дней, включая сегодня по МСК. Штатный календарь Grafana задаёт единый период для истории по часам, дням и фазам, в том числе при отдельном просмотре панели. Он содержит быстрые интервалы и поля для произвольных дат. Даты на дневной оси и в подсказке имеют формат ДД.ММ.ГГГГ.
Месячный график и таблица используют собственный переключатель в панели графика. По умолчанию показаны последние 12 календарных месяцев, включая текущий. Доступны этот год, прошлый год и интервал от первого до последнего выбранного месяца включительно. Закрытые месяцы берутся из кэша. Текущий месяц отмечен датой «по ДД.ММ». Таблица берёт строки того же запроса через источник Dashboard. Четыре карточки текущего месяца также используют один запрос.
Обе диаграммы строит Business Charts 7.3.0. Код отображения находится в `energy_calendar.js`. Скрипт `deploy.sh` устанавливает нужную версию плагина.
Раздел технических показателей открыт по умолчанию. К мощности по фазам ведёт ссылка вверху Electricity.

Внутри месяца границу суток берём по ближайшему к полуночи показанию счётчика, если интервал между отсчётами не больше двух часов.
Кратковременное снижение показания внутри дня допустимо, когда крайние показания охватывают весь наблюдавшийся диапазон.
Если запись прервалась на одну полночь, сумма за пару дней остаётся известна. Скрипт LogicMachine публикует расход завершённых суток
в `32/1/58` вскоре после полуночи. Когда этот итог согласуется с накопительным счётчиком, оставшийся расход относим ко второму дню.
Подсказка графика различает суточный итог контроллера и оценку по остатку.

Месячный итог учитывает дельту через паузу записи, если она целиком внутри месяца. При длинной паузе
через границу месяца объём между показаниями остаётся неизвестным. Такие месяцы показаны с отметкой
о неполных показаниях. При отрицательном скачке месячный итог
отражает чистое изменение счётчика с отдельной отметкой. Почасовой график оставляет разрывы.

### Сохранённые месячные итоги

Для месячного графика нужна миграция Alembic `011`. Она устанавливает
таблицу `energy_monthly_cache` и сохраняет исходные значения двух регистров,
`32/1/59` и `32/1/58`, в момент записи событий. Эти значения остаются в БД
после удаления старых разделов `events` по политике хранения.

Миграция Alembic `012` регистрирует в TimescaleDB задание `energy_monthly_refresh_job`.
Каждые пять минут оно вызывает `CALL public.energy_monthly_sync()`.
При первом запуске процедура копирует доступную историю. Затем она закрывает
новые месяцы и обновляет итоги, затронутые добавлением, исправлением или
удалением показаний. Для записей у полуночи учитывается соседний месяц.
До сохранения нового итога график считает изменённый месяц по показаниям.
Текущий месяц всегда считается по последним данным.

После изменения ставок или формулы обычный `deploy.sh` обновляет
SQL-функцию и пересчитывает сохранённые значения. Расписание видно в
`timescaledb_information.jobs` для `proc_name = 'energy_monthly_refresh_job'`.
Результат последнего запуска доступен в `timescaledb_information.job_stats` по тому же `job_id`.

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

Перед публикацией скрипт сверяет названия, типы и количество панелей каждого изменяемого дашборда с рабочими файлами. Если по согласованному редизайну панель переименована, заменена или объединена с другой, проверьте показанный список и укажите соответствующий UID, например `deploy.sh --accept-redesign cottage-batteries`.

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
- **Розетка AI-SRV — телеметрия** проверяет мощность, ток, напряжение и энергию по отдельности раз в минуту.
  Порог — 10 минут без действительного измерения от `lm-main`. Запаздывающие каналы видны в Overview
  и в уведомлении `cottage-telegram`. При возобновлении передачи Grafana закрывает предупреждение.
  Причина видна в блоке «Состояние AI-SRV» и в Overview.

Для обновления только правила розетки через существующий контакт Telegram:

```bash
./server/deploy/grafana/deploy_alerts.sh --plug-only
```

## Notes

- `current_state.ga` may use dash form (`1-2-3`); SQL normalizes with `replace(ga,'-','/')`.
- Timeseries use `$__timeGroupAlias` over `events` (hypertable) to downsample.
- Instant light tiles: Canvas + PNG at `/usr/share/grafana/public/img/cottage/` (SQL returns absolute HTTPS URL; Grafana `getPublicOrAbsoluteUrl` otherwise prefixes `build/`). Stat cannot embed images.
- Light history: state-timeline strobes from raw `events` plus last state at `$__timeFrom()` (bar width = on/off duration).
- Instant heat Stat tiles: `now() AS time` + `ORDER BY time, metric` (Grafana long→wide needs time-sorted rows; otherwise **No data**).
- Auto-refresh: 30s (Overview/Energy/Climate/Lights/AI-SRV), 1m (Batteries, LM Load).
- Grafana 12 stores provisioned dashboards in unified storage (may not show in classic `dashboard` sqlite table).

Отдельное правило `Cottage events stale` проверяет приём любых событий дома по
`server_received_ts` и исходному `ts`: оба должны быть свежими в пределах 15 минут,
при этом `ts` может опережать время сервера не более чем на 5 минут. Отсутствие
таких событий 15 минут плюс 5 минут ожидания вызывает
critical. Оно не зависит от retained status или `houses.last_seen`. Ошибки источника
данных и NoData направляются в тот же Telegram отдельными alert instances.
Для адресного обновления правила и маршрута без пересоздания контактов:

```bash
scp server/deploy/grafana/deploy_event_freshness.py elion:/tmp/cottage-deploy-event-freshness.py
ssh elion 'sudo python3 /tmp/cottage-deploy-event-freshness.py'
```

PostgreSQL слушает Docker bridge `172.17.0.1`; drop-in
`server/deploy/systemd/postgresql@.service.d/zz-wait-docker0.conf` ожидает именно
этот адрес после запуска Docker до 60 секунд; при неудаче systemd повторяет
запуск через 10 секунд. При изменении адреса обновить и `listen_addresses`,
и drop-in; после установки drop-in выполнить `systemctl daemon-reload`.


### Проверка виджетов AI-SRV — 07.12.2026

Верх страницы содержит состояние слева, шесть текущих показателей справа и розетку следующей строкой.
Повторная навигация, отдельная карточка занятой VRAM и график накопленного счётчика убраны.
Занятая VRAM остаётся в истории, накопленная энергия — в карточке счётчика.

| Виджет | Зачем нужен и что проверяется |
|---|---|
| Состояние AI-SRV | Связь подтверждают свежие измерения; отдельно показаны охлаждение, защита и конкретные запаздывающие каналы розетки. |
| Температура | Риск перегрева GPU, °C и температурные пороги. Отсутствующее значение выделяется красным. |
| Загрузка GPU | Занятость вычислителя сейчас, 0% означает простой. |
| VRAM свободно | Доступная память для следующей задачи, расчёт из 64 GiB, подтверждено 07.12.2026 через nvidia-smi (65536 MiB). Занятая память есть в истории. |
| RPM | Фактическая скорость вентилятора. |
| PWM | Команда вентилятору, проценты от диапазона 0–255. Вместе с RPM позволяет обнаружить несоответствие команды и вращения. |
| Мощность GPU | Потребление самой видеокарты в ваттах. |
| Розетка | Последнее подтверждённое состояние реле питания. Время KNX-статуса не доказывает свежесть Zigbee-связи. |
| Мощность | Полное потребление через розетку в ваттах. |
| Ток | Нагрузка электрической цепи в амперах. |
| Напряжение | Состояние электропитания в вольтах. |
| Энергия | Накопленный счётчик розетки в кВт·ч. Четыре числовых карточки используют валидные измерения lm-main, порог свежести 10 минут. |
| Температура / RPM / PWM | Реакция охлаждения на температуру, отдельные единицы и шкалы. |
| GPU % / VRAM / мощность | Связь вычислительной нагрузки, памяти и энергопотребления GPU. |
| CPU / RAM / диск | Ограничения хоста, загрузка CPU и заполнение диска в %, RAM в GiB. |
| Розетка — мощность / ток / напряжение | История нагрузки и питания всего сервера, отдельные шкалы Вт, А и В. |
| Энергия розетки по дням | Календарные даты ДД.ММ.ГГГГ, по умолчанию 30 дней. Учтённые положительные дельты; покрытие в часах и полнота доступны в подсказке. Пропуски более двух часов, сбросы и интервалы через полночь исключаются. Это частичный учёт, не точный суточный расчёт. |
| Последняя авария | Дата, тип записи, расшифрованная причина, результат и температура. Синтетическая запись явно помечена тестовой; принятие запроса не подтверждает отключение. |

Текущие карточки показывают сейчас независимо от выбранного исторического периода.
Графики используют общий календарь. Неизменившиеся значения хоста сохраняются между
событиями, потому что источник использует skip-unchanged. Явный offline или
отрицательный sentinel прерывает историю. Для границ периода требуется свежая
телеметрия хоста. Без явного offline невозможно доказать точный момент потери
связи внутри исторического промежутка.

Проверка после публикации — все 18 виджетов в браузере на 6 часах, сутках и 30 днях; первый экран при ширине 1440 и 1024 пикселя. 19 тестов, включая PostgreSQL-сценарий удержания значения старше 48 часов и разрыва при offline.

Полная проверка остальных дашбордов и назначение каждого виджета: [аудит от 07.12.2026](../../../docs/reviews/2026-12-07-grafana.md). Русские форматы временных осей устанавливаются через `date-formats.conf` штатным `deploy.sh`.
