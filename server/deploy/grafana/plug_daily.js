const frame = context.panel.data.series[0];
if (!frame?.length) {
  return { title: { text: 'Нет данных за выбранный период', left: 'center', top: 'middle' } };
}
const fields = Object.fromEntries(frame.fields.map(field => [field.name, field.values]));
const days = Array.from(fields['День']);
const energy = Array.from(fields['Учтено, кВт·ч']);
const hours = Array.from(fields['Покрытие, ч']);
const number = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 2 });
return {
  animation: false,
  title: { subtext: 'Учтённый расход · неполные дни светлее', left: 6, top: 0 },
  grid: { top: 50, left: 8, right: 12, bottom: 8, containLabel: true },
  xAxis: { type: 'category', data: days, axisLabel: { hideOverlap: true },
           axisTick: { alignWithLabel: true } },
  yAxis: { type: 'value', name: 'кВт·ч', min: 0 },
  tooltip: {
    trigger: 'axis', confine: true,
    formatter(points) {
      const i = points[0].dataIndex;
      const box = document.createElement('div');
      for (const text of [days[i],
        energy[i] == null ? 'Нет измерений для расчёта' : 'Учтено ' + number.format(energy[i]) + ' кВт·ч',
        hours[i] == null ? '' : 'В расчёт вошло ' + number.format(hours[i]) + ' ч',
        fields['Полнота'][i]]) {
        if (!text) continue;
        const line = document.createElement('div'); line.textContent = text; box.append(line);
      }
      return box;
    },
  },
  series: [{
    name: 'Учтённый расход', type: 'bar', barMaxWidth: 48,
    data: energy.map((value, i) => ({ value, itemStyle: {
      color: '#73BF69', opacity: hours[i] >= 23 ? 1 : 0.5,
    } })),
  }],
};
