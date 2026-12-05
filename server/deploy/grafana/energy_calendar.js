// Business Charts runs this function for both calendar panels.
const frame = context.panel.data.series[0];
if (!frame?.length) {
  return { title: { text: 'Нет данных за этот период', left: 'center', top: 'middle' } };
}
const fields = Object.fromEntries(frame.fields.map(field => [field.name, field.values]));
const monthly = Boolean(fields['Месяц']);
// The shared monthly table starts with the newest month. Charts read left to right.
const indices = Array.from({ length: frame.length }, (_, i) => monthly ? frame.length - i - 1 : i);
const column = name => indices.map(i => fields[name][i]);
const periods = column(monthly ? 'Месяц' : 'День');
const tiers = ['Диапазон 1', 'Диапазон 2', 'Диапазон 3'];
const number = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 2 });
const format = (value, unit) => value == null ? '—' : number.format(value) + ' ' + unit;
const changes = column('Смена тарифа').flatMap((changed, i) => changed ? [{ xAxis: periods[i] }] : []);

function tooltip(points) {
  const i = indices[points[0].dataIndex];
  const box = document.createElement('div');
  const heading = document.createElement('strong');
  heading.textContent = periods[points[0].dataIndex];
  box.append(heading);
  function line(text) {
    const row = document.createElement('div');
    row.textContent = text;
    box.append(row);
  }
  if (fields['По дату']?.[i]) line(fields['По дату'][i]);
  line('Расход · ' + format(fields['кВт·ч'][i], 'кВт·ч'));
  line('Стоимость · ' + format(fields['Оценка ₽'][i], '₽'));
  for (const tier of tiers) {
    if (fields[tier][i] > 0) line(tier + ' · ' + format(fields[tier][i], '₽'));
  }
  line('Средняя ставка · ' + format(fields['₽/кВт·ч'][i], '₽/кВт·ч'));
  if (fields['Показания'][i]) line(fields['Показания'][i]);
  if (fields['Смена тарифа'][i]) line('Изменение сельского тарифа');
  return box;
}

return {
  animation: false,
  backgroundColor: 'transparent',
  color: ['#73BF69', '#F2CC0C', '#F2495C', '#5794F2'],
  grid: { top: monthly ? (context.panel.chart.getDom().querySelector('[data-energy-month-picker]')?.offsetHeight || 32) + 36 : 30, left: 8, right: 10, bottom: 39, containLabel: true },
  legend: { bottom: 0, data: [...tiers, 'Расход'] },
  tooltip: { trigger: 'axis', confine: true, formatter: tooltip },
  xAxis: { type: 'category', data: periods, axisLabel: {
    hideOverlap: true,
    formatter: (period, i) => {
      const until = fields['По дату']?.[indices[i]];
      return until ? period + '\n' + until : period;
    },
  }, axisTick: { alignWithLabel: true } },
  yAxis: [
    { type: 'value', name: '₽', min: 0 },
    { type: 'value', name: 'кВт·ч', min: 0, splitLine: { show: false } },
  ],
  series: [
    ...tiers.map(name => ({ name, type: 'bar', stack: 'rub', barMaxWidth: 72, data: column(name) })),
    {
      name: 'Расход', type: 'line', yAxisIndex: 1, data: column('кВт·ч'), connectNulls: false,
      symbol: 'circle', symbolSize: 5,
      markLine: {
        silent: true, symbol: 'none', label: { show: false },
        lineStyle: { color: '#FF9830', type: 'dashed' }, data: changes,
      },
    },
  ],
};
