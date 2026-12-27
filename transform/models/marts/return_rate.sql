-- How often a purchase comes back after its procedure ended, per reason. Always three rows.
select
    reasons.reason,
    count(ended.notice_key) as procedures,
    count(*) filter (
        ended.returned_on <= ended.first_result_on + {{ var('return_soon_days') }}
    ) as returned_30,
    count(ended.returned_on) as returned_90
from (values ('awarded'), ('no_offers'), ('over_budget')) as reasons (reason)
left join {{ ref('int_bzp_return') }} as ended
    on reasons.reason = ended.reason and ended.settled
group by reasons.reason
