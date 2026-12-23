// Планировщик работает только как подсказка и не управляет отоплением.
// Элементы живут внутри панели, чтобы выбор сохранялся при её автообновлении.
const element = context.panel.chart?.getDom?.();
if (element && !element.querySelector('[data-energy-return]')) {
  if (getComputedStyle(element).position === 'static') element.style.position = 'relative';
  const form = document.createElement('form');
  form.dataset.energyReturn = 'true';
  form.setAttribute('aria-label', 'Планирование отопления к приезду');
  Object.assign(form.style, {
    position: 'absolute', inset: '0', zIndex: '10', overflow: 'auto',
    display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: '8px',
    padding: '8px', boxSizing: 'border-box', color: 'var(--text-primary, inherit)',
    font: '14px/1.35 sans-serif',
  });
  const controls = document.createElement('div');
  Object.assign(controls.style, { display: 'flex', flexWrap: 'wrap', gap: '8px', alignItems: 'end' });
  const control = (labelText, input) => {
    const label = document.createElement('label');
    Object.assign(label.style, { display: 'flex', flexDirection: 'column', gap: '3px', fontSize: '12px' });
    label.append(document.createTextNode(labelText), input);
    Object.assign(input.style, {
      color: 'var(--text-primary, inherit)', background: 'var(--background-primary, transparent)',
      border: '1px solid var(--border-medium, #888)', borderRadius: '3px',
      padding: '4px 6px', font: 'inherit', minHeight: '30px', boxSizing: 'border-box',
    });
    controls.append(label);
  };
  const date = document.createElement('input');
  date.type = 'date';
  const time = document.createElement('input');
  time.type = 'time';
  time.value = '00:00';
  const target = document.createElement('select');
  for (const value of [18, 20, 21, 22, 23]) {
    const option = document.createElement('option');
    option.value = String(value);
    option.textContent = value + ' °C';
    target.append(option);
  }
  target.value = '21';
  control('Дата приезда', date);
  control('Время · МСК', time);
  control('Цель', target);
  // Москва круглый год UTC+3; расчёт не зависит от часового пояса браузера.
  const moscowNow = new Date(Date.now() + 3 * 60 * 60 * 1000);
  const saturday = new Date(Date.UTC(moscowNow.getUTCFullYear(), moscowNow.getUTCMonth(), moscowNow.getUTCDate()));
  let days = (6 - saturday.getUTCDay() + 7) % 7;
  if (days === 0 && (moscowNow.getUTCHours() || moscowNow.getUTCMinutes() || moscowNow.getUTCSeconds())) days = 7;
  saturday.setUTCDate(saturday.getUTCDate() + days);
  date.value = saturday.toISOString().slice(0, 10);
  const result = document.createElement('div');
  result.setAttribute('aria-live', 'polite');
  Object.assign(result.style, { fontSize: '18px', fontWeight: '600' });
  const detail = document.createElement('div');
  Object.assign(detail.style, { fontSize: '12px', color: 'var(--text-secondary, inherit)' });
  detail.textContent = 'Оценка по прогреву 11 декабря 2026: внутри было 11 °C, снаружи −9 °C. При других условиях время может отличаться.';
  const duration = { 18: 276, 20: 460, 21: 570, 22: 898, 23: 1027 };
  const format = new Intl.DateTimeFormat('ru-RU', {
    timeZone: 'Europe/Moscow', day: 'numeric', month: 'long', year: 'numeric',
    hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  });
  function update() {
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(date.value);
    const clock = /^(\d{2}):(\d{2})$/.exec(time.value);
    if (!match || !clock || !duration[target.value]) {
      result.textContent = 'Выберите дату и время приезда';
      return;
    }
    const arrival = Date.UTC(+match[1], +match[2] - 1, +match[3], +clock[1] - 3, +clock[2]);
    const start = arrival - duration[target.value] * 60000;
    const minutes = duration[target.value];
    result.textContent = 'Включить: ' + format.format(new Date(start)) + ' МСК';
    const elapsed = Math.floor(minutes / 60) + ' ч ' + String(minutes % 60).padStart(2, '0') + ' мин';
    detail.textContent = 'Для ' + target.value + ' °C заложено ' + elapsed + '. По прогреву 11 декабря 2026: внутри было 11 °C, снаружи −9 °C. При других условиях время может отличаться.' + (start < Date.now() ? ' Расчётное время включения уже прошло.' : '');
  }
  form.addEventListener('submit', event => event.preventDefault());
  form.addEventListener('input', update);
  form.addEventListener('change', update);
  form.append(controls, result, detail);
  element.append(form);
  update();
}
return { animation: false, backgroundColor: 'transparent' };
