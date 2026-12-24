-- Internal award model: one row per notice, tender, lot and winner, keeping file_stem so quality
-- can attribute every award row to its exact landing file without exposing file_stem in portal.
with rows as (
    select
        'ted:' || row_id as row_key,
        'ted' as source,
        row_id,
        publication_number as notice_number,
        procedure_id,
        tender_id,
        lot_number,
        cpv,
        published_on,
        awarded_on,
        concluded_on,
        coalesce(tenderers > 1, false) as joint_bid,
        tenderers,
        coalesce(framework, false) as framework,
        value,
        currency,
        winner_name,
        winner_nip,
        notice_value,
        notice_currency
    from {{ ref('stg_ted_award') }}
    where not superseded
    union all
    select
        'bzp:' || row_id,
        'bzp',
        row_id,
        notice_number,
        null,
        null,
        lot_number,
        cpv,
        published_on,
        null,
        concluded_on,
        coalesce(joint_bid, false),
        null,
        false,
        value,
        currency,
        winner_name,
        winner_nip,
        null,
        null
    from {{ ref('stg_bzp_award') }}
    where not superseded
),

-- A notice can list one company twice under two organisation numbers: keep the row with a value.
-- A tender of that company alone is not a joint bid.
single as (
    select
        * replace (
            joint_bid and coalesce(tenderers > count(*) over same_winner, true) as joint_bid
        ),
        max(value) over (
            partition by source, notice_number, tender_id, lot_number
        ) is not null as tender_has_value
    from rows
    window same_winner as (
        partition by
            source, notice_number, tender_id, lot_number, winner_name, winner_nip,
            -- Two masked winners of a lot are two persons as far as anyone can tell.
            case when notice_number is null or {{ is_masked('winner_name') }} then row_key end
    )
    qualify row_number() over (same_winner order by value desc nulls last, row_key) = 1
),

-- Natural-key id: stable across file rewrites and line shifts, with an intra-key ordinal for
-- multiple masked winners in the same lot. Numeric line order prevents power-of-10 tie flips.
keyed as (
    select
        *,
        source || ':' || md5(
            json_array(
                coalesce(notice_number, row_id),
                tender_id,
                lot_number,
                winner_nip,
                winner_name,
                row_number() over (
                    partition by
                        source,
                        coalesce(notice_number, row_id),
                        tender_id,
                        lot_number,
                        winner_nip,
                        winner_name
                    order by
                        published_on nulls last,
                        value nulls last,
                        currency nulls last,
                        cpv nulls last,
                        concluded_on nulls last,
                        awarded_on nulls last,
                        joint_bid,
                        framework,
                        split_part(row_id, ':', 1),
                        try_cast(split_part(row_id, ':', 2) as bigint)
                )
            )::varchar
        ) as award_id
    from single
),

linked as (
    select
        keyed.*,
        buyers.buyer_id,
        {{ canonical_name('keyed.winner_name') }} as winner_canonical,
        links.confirmed_krs as winner_krs,
        case when {{ var('show_probable_links') }} then links.probable_krs end
            as winner_probable_krs,
        case
            when keyed.value is null and keyed.joint_bid and keyed.tender_has_value
                then 'joint_partner'
            when keyed.value is null or keyed.currency is null then 'no_value'
            when {{ out_of_range('award', 'keyed.value', 'keyed.currency') }}
                then 'out_of_range'
            when keyed.framework then 'framework'
            else 'counted'
        end as own_status
    from keyed
    inner join {{ ref('int_award_buyer') }} as buyers using (source, row_id)
    left join {{ ref('party_link') }} as links
        on links.party_id = keyed.source || ':award:winner:' || keyed.row_id
),

-- The overlap rule: the same buyer, winner, amount and contract date in both sources is one
-- contract. TED keeps it. Two masked winners count as the same one, two masked buyers do not.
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
        and ted.buyer_id <> 'masked'
        and (ted.winner_nip = bzp.winner_nip or ted.winner_canonical = bzp.winner_canonical)
    where bzp.source = 'bzp' and bzp.own_status = 'counted'
),

-- A buyer can list the contracts of a procedure again in a later result notice that is not marked
-- as a change. The latest notice keeps them. Without the procedure two contracts of one price and
-- day look the same, so rows landed before it was read stay counted.
repeated as (
    select award_id from linked
    where own_status = 'counted' and procedure_id is not null and concluded_on is not null
    qualify dense_rank() over (
        partition by
            procedure_id, coalesce(winner_nip, winner_canonical), lot_number, value, currency,
            concluded_on
        order by published_on desc, notice_number desc
    ) > 1
),

-- Where a TED notice states its own total, the total can tell how to read equal amounts of a lot:
-- all its rows add up to it, or they do with each amount of a lot taken once. Neither holds for a
-- notice without a total, with rows in another currency or with a total that matches no sum.
stated as (
    select
        notice_number,
        case
            when sum(value) = max(notice_value) then 'all'
            when sum(value) filter (copy = 1) = max(notice_value) then 'once'
        end as answer
    from (
        select
            *,
            row_number() over (
                partition by notice_number, lot_number, value, currency order by award_id
            ) as copy
        from linked
        where source = 'ted' and value is not null
    )
    group by notice_number
    having count(distinct currency) = 1 and min(currency) = max(notice_currency)
),

-- Without that answer: several named winners of a lot with one amount mostly state its total or
-- ceiling each, such as a framework agreement not marked as one. It is counted on one row. One
-- winner with equal contracts, or persons hired at one rate, are separate contracts: there the sum
-- of all of them is mostly the total that the notices state. No company total takes an amount that
-- several winners share: the shares are not known.
shared as (
    select
        award_id,
        row_number() over (same_amount order by joint_bid, award_id) as place,
        min(coalesce(winner_key, award_id)) over same_amount
            <> max(coalesce(winner_key, award_id)) over same_amount as several_winners
    from (
        select
            linked.*,
            stated.answer,
            case when not {{ is_masked('winner_name') }}
                then coalesce(winner_nip, winner_canonical) end as winner_key
        from linked
        left join stated using (notice_number)
        anti join in_ted using (award_id)
        anti join repeated using (award_id)
        where source = 'ted' and own_status = 'counted' and notice_number is not null
            and value > 0
    )
    window same_amount as (partition by source, notice_number, lot_number, value, currency)
    qualify case answer
        when 'all' then false
        when 'once' then count(*) over same_amount > 1
        else min(winner_key) over same_amount <> max(winner_key) over same_amount
    end
),

marked as (
    select
        linked.*,
        coalesce(shared.several_winners, false) as several_winners,
        case
            when in_ted.award_id is not null then 'also_in_ted'
            when repeated.award_id is not null then 'repeated'
            when shared.place > 1 then 'same_amount'
            else own_status
        end as value_status
    from linked
    left join in_ted using (award_id)
    left join repeated using (award_id)
    left join shared using (award_id)
)

select
    award_id,
    split_part(row_id, ':', 1) as file_stem,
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
    winner_probable_krs,
    joint_bid,
    framework,
    value,
    currency,
    case when value_status = 'counted' then value end as summable_value,
    case when value_status = 'counted' and not joint_bid and not several_winners then value end
        as summable_company_value,
    value_status
from marked
