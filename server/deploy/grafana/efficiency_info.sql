WITH latest AS (
    SELECT * FROM public.energy_efficiency_models ORDER BY trained_on DESC LIMIT 1
)
SELECT key AS "Показатель", val AS "Значение"
FROM latest CROSS JOIN LATERAL (VALUES
    (1, 'Модель от', to_char(trained_on, 'DD.MM.YYYY')),
    (2, 'Дней обучения', samples::text),
    (3, 'Первые сутки', to_char(first_day, 'DD.MM.YYYY')),
    (4, 'Последние сутки', to_char(last_day, 'DD.MM.YYYY')),
    (5, 'На улице', low_c || ' … ' || high_c || ' °C'),
    (6, 'При 0 °C', replace(round(intercept::numeric,1)::text,'.',',') || ' кВт·ч/сут'),
    (7, 'На 1 °C холоднее', '+' || replace(round(-slope::numeric,2)::text,'.',',') || ' кВт·ч/сут'),
    (8, 'Средняя ошибка', replace(round(mae::numeric,1)::text,'.',',') || ' кВт·ч/сут'),
    (9, 'Пересчёт', '03:20 МСК')
) s(pos,key,val) ORDER BY pos
