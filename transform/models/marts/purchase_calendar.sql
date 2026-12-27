-- Yearly purchases to expect in the year after the newest base year and not announced in it yet.
with expected as (
    select
        *,
        make_date(forecast_year, 1, 1) + (expected_day - 1)::integer as expected_on
    from {{ ref('int_steady_purchase') }}
    where forecast_year = {{ last_base_year() }} + 1 and returned_on is null
)

select
    expected.buyer_id,
    expected.cpv_class,
    expected.first_on_1,
    expected.first_on_2,
    expected.first_on_3,
    expected.expected_on
from expected
semi join {{ ref('buyer') }} as buyer on expected.buyer_id = buyer.buyer_id
where expected.expected_on + {{ var('forecast_tolerance_days') }} >= {{ last_notice_on() }}
