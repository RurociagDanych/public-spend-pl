-- One row per notice, tender, lot and winner. summable_value is the only column to add up: it
-- is null for a framework agreement, an implausible amount and a BZP row that TED also has.
with rows as (
    select
        'ted:' || row_id as award_id,
        'ted' as source,
        row_id,
        publication_number as notice_number,
        tender_id,
        lot_number,
        cpv,
        published_on,
        awarded_on,
        concluded_on,
        coalesce(tenderers > 1, false) as joint_bid,
        coalesce(framework, false) as framework,
        value,
        currency,
        winner_name,
        winner_nip
    from {{ ref('stg_ted_award') }}
    where not superseded
    union all
    select
        'bzp:' || row_id,
        'bzp',
        row_id,
        notice_number,
        null,
        lot_number,
        cpv,
        published_on,
        null,
        concluded_on,
        coalesce(joint_bid, false),
        false,
        value,
        currency,
        winner_name,
        winner_nip
    from {{ ref('stg_bzp_award') }}
    where not superseded
),

-- A notice can list one company twice under two organisation numbers: keep the row with a value.
single as (
    select * from rows
    qualify row_number() over (
        partition by
            source, notice_number, tender_id, lot_number, winner_name, winner_nip,
            case when notice_number is null then award_id end
        order by value desc nulls last, award_id
    ) = 1
),

linked as (
    select
        single.*,
        buyers.buyer_id,
        {{ canonical_name('single.winner_name') }} as winner_canonical,
        links.confirmed_krs as winner_krs,
        case
            when single.value is null or single.currency is null then 'no_value'
            when {{ implausible('single.value', 'single.currency') }} then 'implausible'
            when single.framework then 'framework'
            else 'counted'
        end as own_status
    from single
    inner join {{ ref('int_award_buyer') }} as buyers using (award_id)
    left join {{ ref('party_link') }} as links
        on links.party_id = single.source || ':award:winner:' || single.row_id
),

-- The overlap rule: the same buyer, winner, amount and contract date in both sources is one
-- contract. TED keeps it.
in_ted as (
    select distinct bzp.award_id
    from linked as bzp
    inner join linked as ted
        on ted.source = 'ted'
        and ted.own_status = 'counted'
        and ted.buyer_id = bzp.buyer_id
        and ted.value = bzp.value
        and ted.currency = bzp.currency
        and ted.concluded_on = bzp.concluded_on
        and (ted.winner_nip = bzp.winner_nip or ted.winner_canonical = bzp.winner_canonical)
    where bzp.source = 'bzp' and bzp.own_status = 'counted'
),

marked as (
    select
        linked.*,
        case when in_ted.award_id is null then own_status else 'also_in_ted' end as value_status
    from linked
    left join in_ted using (award_id)
)

select
    award_id,
    source,
    notice_number,
    lot_number,
    cpv,
    published_on,
    awarded_on,
    concluded_on,
    buyer_id,
    winner_name,
    winner_krs,
    joint_bid,
    framework,
    value,
    currency,
    case when value_status = 'counted' then value end as summable_value,
    value_status
from marked
