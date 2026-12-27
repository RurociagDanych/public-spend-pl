-- One row per contract notice, without its version, that a lot result names, also when the notice
-- itself is not landed. Internal: only aggregates may be published, and what open_return states.
with results as (
    select
        {{ notice_key('contract_notice_number') }} as notice_key,
        outcome,
        offers,
        cancellation_basis,
        published_on
    from {{ ref('stg_bzp_lot_outcome') }}
    where contract_notice_number is not null
    -- A lot is often reported unresolved first and decided later. The last keys follow the content
    -- and not the file, so every build keeps the same one of two results of a day.
    qualify row_number() over (
        partition by {{ notice_key('contract_notice_number') }}, lot_number
        order by
            outcome = 'unresolved',
            published_on desc,
            outcome,
            offers nulls last,
            cancellation_basis nulls last
    ) = 1
),

procedures as (
    select
        notice_key,
        count(*) as lots,
        count(*) filter (outcome = 'awarded') as awarded_lots,
        count(*) filter (outcome = 'cancelled') as cancelled_lots,
        count(*) filter (outcome = 'unresolved') as unresolved_lots,
        count(*) filter (cancellation_basis = 'art. 255 pkt 1') as no_offer_lots,
        count(*) filter (cancellation_basis = 'art. 255 pkt 3') as over_budget_lots,
        {{ offer_lots() }} as offer_lots,
        {{ single_offer_lots() }} as single_offer_lots,
        min(published_on) as first_result_on,
        max(published_on) as last_result_on
    from results
    group by notice_key
)

select
    procedures.*,
    notices.notice_key is not null as notice_found,
    notices.buyer_id,
    notices.order_type,
    left(notices.cpv, 2) as cpv_division,
    notices.announced_on,
    date_diff('day', notices.announced_on, procedures.first_result_on) as days_to_result
from procedures
left join {{ ref('int_bzp_notice') }} as notices on procedures.notice_key = notices.notice_key
