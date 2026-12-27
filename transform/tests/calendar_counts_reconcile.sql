-- A hit is a return and a return a forecast; a buyer and class is forecast once.
select 'accuracy' as problem, test_year::varchar as row_key
from {{ ref('calendar_accuracy') }}
where hit_30 > returned or returned > forecasts
union all
select 'calendar', buyer_id || ' ' || cpv_class
from {{ ref('purchase_calendar') }}
group by buyer_id, cpv_class
having count(*) > 1
