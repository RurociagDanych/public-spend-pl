-- The rule of purchase_calendar tested on each past year with three base years in the data.
with span as (
    select year(min(announced_on)) + 3 as first_year, {{ last_base_year() }} as last_year
    from {{ ref('int_bzp_notice') }}
),

test_years as (
    select unnest(range(first_year, last_year + 1)) as test_year from span
)

select
    test_years.test_year,
    count(steady.buyer_id) as forecasts,
    count(*) filter (
        abs(dayofyear(steady.returned_on) - steady.expected_day)
        <= {{ var('forecast_tolerance_days') }}
    ) as hit_30,
    count(steady.returned_on) as returned
from test_years
left join {{ ref('int_steady_purchase') }} as steady
    on test_years.test_year = steady.forecast_year
group by test_years.test_year
