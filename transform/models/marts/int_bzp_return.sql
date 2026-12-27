-- One row per procedure of the window whose lots all ended the same way, with the day its purchase
-- came back. Internal: open_return states which rows may be published one by one.
with ended as (
    select
        procedures.notice_key,
        notices.notice_number,
        notices.buyer_id,
        notices.buyer_voivodeship,
        notices.cpv,
        case
            when procedures.awarded_lots = procedures.lots then 'awarded'
            when procedures.no_offer_lots = procedures.lots then 'no_offers'
            when procedures.over_budget_lots = procedures.lots then 'over_budget'
        end as reason,
        procedures.first_result_on
    from {{ ref('int_bzp_procedure') }} as procedures
    inner join {{ ref('int_bzp_notice') }} as notices
        on procedures.notice_key = notices.notice_key
    where notices.buyer_id is not null
        and procedures.first_result_on > {{ outcomes_after() }}
),

returns as (
    select ended.notice_key, min(later.announced_on) as returned_on
    from ended
    -- The equalities make it a hash join; the days only filter within a buyer and code.
    inner join {{ ref('int_bzp_notice') }} as later
        on ended.buyer_id = later.buyer_id
        -- The check digit after the code is optional.
        and left(ended.cpv, 8) = left(later.cpv, 8)
        and ended.notice_key <> later.notice_key
        and later.announced_on >= ended.first_result_on - {{ var('return_days_before') }}
        and later.announced_on <= ended.first_result_on + {{ var('return_days') }}
    where ended.reason is not null
    group by ended.notice_key
),

-- Past the end of either kind of notice a missing return may only be missing data.
last_day as (
    select least(
        {{ last_notice_on() }},
        (select max(published_on) from {{ ref('stg_bzp_lot_outcome') }})
    ) as last_on
)

select
    ended.*,
    returns.returned_on,
    ended.first_result_on + {{ var('return_days') }} <= last_day.last_on as settled
from ended
left join returns on ended.notice_key = returns.notice_key
cross join last_day
where ended.reason is not null
