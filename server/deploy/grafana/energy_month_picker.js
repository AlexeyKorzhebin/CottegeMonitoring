// Monthly panel only. Keep the controls on the chart element so their draft
// survives data refreshes, but disappears with the panel itself.
{
  const chartElement = context.panel.chart?.getDom?.();
  const locationService = context.grafana.locationService;
  if (chartElement && locationService) {
    const readPeriod = () => {
      const value = context.grafana.replaceVariables('${month_period}');
      if (['rolling12', 'this_year', 'last_year'].includes(value)) return value;
      const bounds = /^([1-9]\d{3}-(?:0[1-9]|1[0-2]))\.\.([1-9]\d{3}-(?:0[1-9]|1[0-2]))$/.exec(value);
      return bounds && bounds[1] <= bounds[2] ? value : 'rolling12';
    };
    let picker = Array.from(chartElement.children).find(child => child.dataset.energyMonthPicker === 'true');
    if (!picker) {
      if (getComputedStyle(chartElement).position === 'static') chartElement.style.position = 'relative';
      picker = document.createElement('form');
      picker.dataset.energyMonthPicker = 'true';
      picker.setAttribute('aria-label', 'Период по месяцам');
      Object.assign(picker.style, {
        position: 'absolute', zIndex: '10', top: '2px', left: '8px', right: '8px',
        display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: '6px',
        color: 'var(--text-primary, inherit)', fontSize: '12px',
      });
      const select = document.createElement('select');
      select.setAttribute('aria-label', 'Период по месяцам');
      for (const [value, label] of [
        ['rolling12', 'Последние 12 месяцев'], ['this_year', 'Этот год'],
        ['last_year', 'Прошлый год'], ['custom', 'Выбрать месяцы…'],
      ]) {
        const option = document.createElement('option');
        option.value = value;
        option.textContent = label;
        select.append(option);
      }
      const from = document.createElement('input');
      const to = document.createElement('input');
      from.type = to.type = 'month';
      from.min = to.min = '1000-01';
      from.max = to.max = '9999-12';
      from.setAttribute('aria-label', 'Первый месяц');
      to.setAttribute('aria-label', 'Последний месяц');
      const apply = document.createElement('button');
      apply.type = 'submit';
      apply.textContent = 'Применить';
      const error = document.createElement('span');
      error.setAttribute('role', 'alert');
      error.style.color = 'var(--error-text, #F2495C)';
      for (const control of [select, from, to, apply]) {
        Object.assign(control.style, {
          color: 'var(--text-primary, inherit)', background: 'var(--background-primary, transparent)',
          border: '1px solid var(--border-medium, #888)', borderRadius: '3px',
          padding: '4px 6px', font: 'inherit', minHeight: '30px',
        });
      }
      picker.append(select, from, to, apply, error);
      const showCustom = () => {
        const visible = select.value === 'custom';
        from.hidden = to.hidden = apply.hidden = !visible;
        if (!visible) error.textContent = '';
      };
      const sync = value => {
        const custom = value.includes('..');
        select.value = custom ? 'custom' : value;
        if (custom) [from.value, to.value] = value.split('..');
        picker.dataset.appliedPeriod = value;
        showCustom();
      };
      select.addEventListener('change', () => {
        showCustom();
        if (select.value !== 'custom') {
          picker.dataset.appliedPeriod = select.value;
          locationService.partial({ 'var-month_period': select.value }, true);
        }
      });
      picker.addEventListener('submit', event => {
        event.preventDefault();
        if (!from.value || !to.value) {
          error.textContent = 'Выберите оба месяца';
          return;
        }
        if (from.value > to.value) {
          error.textContent = 'Первый месяц должен быть не позже последнего';
          return;
        }
        error.textContent = '';
        const value = from.value + '..' + to.value;
        picker.dataset.appliedPeriod = value;
        locationService.partial({ 'var-month_period': value }, true);
      });
      picker.syncPeriod = sync;
      chartElement.append(picker);
      sync(readPeriod());
      // Month inputs wrap on narrow screens. Keep the plot below the form
      // when the user opens custom dates or rotates the device.
      const chart = context.panel.chart;
      const observer = new ResizeObserver(() => {
        if (!picker.isConnected || chart.isDisposed()) {
          observer.disconnect();
        } else if (chart.getOption()?.grid?.length) {
          chart.setOption({ grid: { top: picker.offsetHeight + 36 } });
        }
      });
      observer.observe(picker);
    } else {
      const value = readPeriod();
      if (value !== picker.dataset.appliedPeriod) picker.syncPeriod(value);
    }
  }
}
