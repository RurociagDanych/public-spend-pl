-- One row: how many lots of the window buyer_outcome uses and why the others are left out. The
-- offer shares of both show that the gaps are not random.
with parts as (
    select
        case
            when not procedures.notice_found then 'notice_not_found'
            when procedures.buyer_id is null then 'without_buyer'
            when buyer.buyer_id is null then 'buyer_without_award'
            else 'used'
        end as part,
        procedures.lots,
        procedures.offer_lots,
        procedures.single_offer_lots
    from {{ ref('int_bzp_procedure') }} as procedures
    left join {{ ref('buyer') }} as buyer on procedures.buyer_id = buyer.buyer_id
    where procedures.first_result_on > {{ outcomes_after() }}
    union all
    -- Without a number a repeated lot cannot be told from another one, so every row counts.
    select 'without_notice_number', count(*), {{ offer_lots() }}, {{ single_offer_lots() }}
    from {{ ref('stg_bzp_lot_outcome') }}
    where contract_notice_number is null and published_on > {{ outcomes_after() }}
)

select
    coalesce(sum(lots), 0)::bigint as lots,
    {% for part in ['without_notice_number', 'notice_not_found', 'without_buyer',
        'buyer_without_award', 'used'] %}
    coalesce(sum(lots) filter (part = '{{ part }}'), 0)::bigint as {{ part }},
    {% endfor %}
    sum(single_offer_lots) filter (part = 'used')
        / nullif(sum(offer_lots) filter (part = 'used'), 0) as used_single_offer_share,
    sum(single_offer_lots) filter (part <> 'used')
        / nullif(sum(offer_lots) filter (part <> 'used'), 0) as unused_single_offer_share
from parts
