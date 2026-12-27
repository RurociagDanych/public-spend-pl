-- One row per buyer, CPV class and year that three steady years before it forecast. The year itself
-- plays no part in the rule; returned_on is its first notice, null without one.
with yearly as (
    select
        buyer_id,
        left(cpv, 5) as cpv_class,
        year(announced_on) as notice_year,
        min(announced_on) as first_on,
        count(*) as notices
    from {{ ref('int_bzp_notice') }}
    where buyer_id is not null and cpv is not null
    group by all
),

three_years as (
    select
        buyer_id,
        cpv_class,
        notice_year + 1 as forecast_year,
        lag(first_on, 2) over pair as first_on_1,
        lag(first_on) over pair as first_on_2,
        first_on as first_on_3,
        lag(notice_year, 2) over pair as oldest_year,
        notices + lag(notices) over pair + lag(notices, 2) over pair as notices,
        case
            when lead(notice_year) over pair = notice_year + 1 then lead(first_on) over pair
        end as returned_on
    from yearly
    window pair as (partition by buyer_id, cpv_class order by notice_year)
),

-- The end of the year is not wrapped: 30 December and 2 January are far apart here.
ordered as (
    select
        *,
        list_sort(
            [dayofyear(first_on_1), dayofyear(first_on_2), dayofyear(first_on_3)]
        ) as days
    from three_years
    -- A pair has one row per year, so this makes the three consecutive.
    where oldest_year = forecast_year - 3
)

select
    buyer_id,
    cpv_class,
    forecast_year,
    first_on_1,
    first_on_2,
    first_on_3,
    days[2] as expected_day,
    returned_on
from ordered
where notices <= {{ var('steady_max_notices') }}
    and days[3] - days[1] <= {{ var('steady_max_days_apart') }}
