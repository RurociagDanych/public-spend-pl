-- Tenders whose deadline for offers is not before the newest publication day of BZP. The second
-- approved exception to publishing procedures as sums only: no column may be added here.
with moved as (
    select
        {{ notice_key('changed_notice_number') }} as notice_key,
        published_at,
        offer_deadline_at
    from {{ ref('stg_bzp_deadline_change') }}
    qualify row_number() over (
        partition by {{ notice_key('changed_notice_number') }}
        order by published_at desc, offer_deadline_at desc
    ) = 1
),

newest as (
    select max(published_on) as day
    from (
        select published_on from {{ ref('stg_bzp_contract_notice') }}
        union all
        select published_on from {{ ref('stg_bzp_lot_outcome') }}
        union all
        select published_at::date from {{ ref('stg_bzp_deadline_change') }}
    )
),

tenders as (
    select
        stated.*,
        notices.notice_key,
        notices.buyer_id,
        notices.announced_on,
        -- The landed deadline holds the moves up to its fetch. The newest change is right whether it
        -- came before or after that.
        coalesce(moved.offer_deadline_at::date, stated.offer_deadline) as deadline_on,
        coalesce(moved.offer_deadline_at, stated.offer_deadline_at)::time as deadline_time,
        moved.published_at::date as deadline_moved_on
    from {{ ref('int_bzp_notice') }} as notices
    -- The number is that of the newest version, so this is its content.
    inner join {{ ref('stg_bzp_contract_notice') }} as stated
        on notices.notice_number = stated.notice_number
    left join moved on notices.notice_key = moved.notice_key
)

select
    tenders.notice_number,
    buyer.buyer_id,
    tenders.buyer_name,
    coalesce(tenders.buyer_locality, buyer.locality) as buyer_locality,
    coalesce(tenders.buyer_voivodeship, buyer.voivodeship) as buyer_voivodeship,
    tenders.cpv,
    tenders.title,
    tenders.lot_count as lots,
    tenders.value as estimate,
    tenders.currency,
    tenders.announced_on,
    tenders.deadline_on,
    tenders.deadline_time,
    tenders.deadline_moved_on
from tenders
cross join newest
left join {{ ref('buyer') }} as buyer on tenders.buyer_id = buyer.buyer_id
left join {{ ref('int_bzp_procedure') }} as results on tenders.notice_key = results.notice_key
where tenders.deadline_on >= newest.day
    and tenders.buyer_name is not null
    and not {{ is_masked('tenders.buyer_name') }}
    -- An unresolved lot is still to be decided. A tender with an unknown number of lots stays.
    and not coalesce(results.awarded_lots + results.cancelled_lots >= tenders.lot_count, false)
