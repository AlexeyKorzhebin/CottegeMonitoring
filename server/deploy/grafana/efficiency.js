// One shared daily frame. No interpolation across missing observations.
const frame = context.panel.data.series[0];
const empty = text => ({
  graphic: [{ type: 'text', left: 'center', top: 'middle',
    style: { text, fill: '#98a6b8', fontSize: 14, lineHeight: 22, textAlign: 'center' } }],
  series: [],
});
if (!frame?.length) return empty('Нет данных за этот период');
const fields = Object.fromEntries(frame.fields.map(f => [f.name, f.values]));
const rows = Array.from({ length: frame.length }, (_, i) =>
  Object.fromEntries(Object.entries(fields).map(([k, v]) => [k, v[i]])));
const range = rows[0].low_c + ' … ' + rows[0].high_c + ' °C';
const nice = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 1 });
const fmt = (v, unit = ' кВт·ч') => v == null ? 'нет данных' : nice.format(v) + unit;
const complete = d => d.fraction >= 0.99998;
const valid = d => d.day_kwh != null && d.forecast != null;
const label = d => d.label.slice(0, rows.length > 100 ? 10 : 5);
const palette = { actual: '#5794F2', normal: '#E0B452', eco: '#56B99A', high: '#FF8563', unknown: '#8E97A6' };
const base = { animation: false, backgroundColor: 'transparent',
  grid: { top: 36, bottom: 36, left: 10, right: 15, containLabel: true },
  legend: { bottom: 0, itemHeight: 10, itemWidth: 17 },
  yAxis: { type: 'value', name: 'кВт·ч', min: 0 },
};
function tip(d) {
  const lines = [d.label + (complete(d) ? '' : ' · часть суток'),
    'Дом ' + fmt(d.inside, ' °C') + '   /   Улица ' + fmt(d.outside, ' °C'),
    'По счётчику    ' + fmt(d.day_kwh)];
  if (d.heat != null) lines.push('Тёплые полы ≈ ' + fmt(d.heat), 'Остальное ≈ ' + fmt(d.day_kwh - d.heat));
  else lines.push('Нет надёжной разбивки');
  lines.push('При 23 °C ≈ ' + fmt(d.forecast));
  if (valid(d)) lines.push((d.day_kwh <= d.forecast ? 'Экономия ≈ ' : 'Сверх оценки ≈ ') + fmt(Math.abs(d.forecast - d.day_kwh)));
  if (d.excess) lines.push('Повышенный расход · проверьте прогрев');
  if (d.outside != null && d.forecast == null) lines.push('Температура вне диапазона ' + range);
  if (d.day_source) lines.push(d.day_source === 3 ? 'Скачок счётчика' : 'Восстановленный расход');
  return lines.join('<br>');
}
if (mode === 'scatter') {
  const pts = rows.filter(d => complete(d) && d.inside != null && d.outside != null && d.day_kwh != null);
  if (!pts.length) return empty('Нет полных суток с замерами\nв доме и на улице');
  const groups = [['До 14 °C', palette.eco, d=>d.inside<=14], ['14–21 °C',palette.normal,d=>d.inside>14&&d.inside<21], ['От 21 °C',palette.actual,d=>d.inside>=21]];
  const avg = fn => pts.reduce((sum,d)=>sum+fn(d),0)/pts.length;
  const mx = avg(d=>d.inside-d.outside), my = avg(d=>d.day_kwh);
  const dx = d=>d.inside-d.outside-mx, dy = d=>d.day_kwh-my;
  const r = avg(d=>dx(d)*dy(d))/Math.sqrt(avg(d=>dx(d)**2)*avg(d=>dy(d)**2));
  const note = pts.length>=5 && Number.isFinite(r)
    ? 'Корреляция ' + r.toFixed(2).replace('.',',') + '  ·  суток ' + pts.length : 'Полных суток: ' + pts.length;
  return { ...base,
    title: { text:note, right:6, textStyle:{fontSize:12,fontWeight:400,color:palette.unknown} },
    xAxis: { type:'value',scale:true,axisLabel:{formatter:'{value} °C'} },
    tooltip: { confine:true, formatter: p=>tip(pts[p.data[2]]) },
    series:groups.map(([name,color,include])=>({ name,type:'scatter',symbolSize:10,itemStyle:{color},
      data:pts.flatMap((d,i)=>include(d)?[[d.inside-d.outside,d.day_kwh,i]]:[]) })) };
}
const bar = (name, color, fn) => ({ type:'bar',name,itemStyle:{color},stack:'sum',barMaxWidth:50,data:rows.map(fn) });
const unavailable = rows.some(d=>d.forecast==null);
const restored = rows.some(d=>d.day_source);
const first = rows[0];
const caption = rows.some(d=>d.day_kwh==null) ? 'Неполные показания счётчика'
  : unavailable ? 'Есть дни без погоды или вне диапазона ' + range
  : first.saved_rub==null ? 'Нет тарифа для части периода'
  : (first.saved>=0?'Экономия ':'Перерасход ') + fmt(Math.abs(first.saved)*100/first.normal_total,' %')
    + (restored?' · есть восстановленные данные или скачок счётчика':'');
const high = rows.flatMap((d,i)=>d.excess?[[i,d.day_kwh]]:[]);
return { ...base, xAxis: { type:'category', data:rows.map(label), axisLabel:{hideOverlap:true}, axisTick:{alignWithLabel:true} },
  tooltip: { trigger:'axis',confine:true,formatter:ps=>ps.length?tip(rows[(ps[0].seriesType==='scatter'?ps[0].value[0]:ps[0].dataIndex)]):'' },
  title: { text:caption, right:6, textStyle:{fontSize:12,fontWeight:400,color:palette.unknown} },
  series: [
    bar('Тёплые полы',palette.actual,d=>d.heat),
    bar('Остальное',palette.eco,d=>d.heat==null?null:d.day_kwh-d.heat),
    ...(rows.some(d=>d.heat==null)?[bar('Без разбивки',palette.unknown,d=>d.heat==null?d.day_kwh:null)]:[]),
    { name:'Оценка при 23 °C',type:'line',symbolSize:5,showAllSymbol:false,connectNulls:false,
      lineStyle:{type:'dashed',width:2},itemStyle:{color:palette.normal},data:rows.map(d=>d.forecast) },
    ...(high.length?[{name:'Повышенный расход', type:'scatter', z:5, symbolSize:11,
      itemStyle:{color:palette.high,opacity:1},data:high,
      label:{show:high.length<=5,formatter:p=>'+'+nice.format(p.value[1]-rows[p.value[0]].forecast),
        position:'top',color:palette.high}}]:[]),
  ] };
