-- One row per contract notice, without its version, that a lot result names, also when the notice
-- itself is not landed. Internal: only aggregates per buyer may be published.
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
),

notices as (
    select
        {{ notice_key('notice_number') }} as notice_key,
        'nip:' || buyer_nip as buyer_id,
        order_type,
        left(cpv, 2) as cpv_division,
        min(published_on) over (
            partition by {{ notice_key('notice_number') }}
        ) as announced_on
    from {{ ref('stg_bzp_contract_notice') }}
    where notice_number is not null
    -- The version ends the number, so the highest number is the newest version.
    qualify row_number() over (
        partition by {{ notice_key('notice_number') }} order by notice_number desc
    ) = 1
)

select
    procedures.*,
    notices.notice_key is not null as notice_found,
    notices.buyer_id,
    notices.order_type,
    notices.cpv_division,
    notices.announced_on,
    date_diff('day', notices.announced_on, procedures.first_result_on) as days_to_result
from procedures
left join notices on procedures.notice_key = notices.notice_key
