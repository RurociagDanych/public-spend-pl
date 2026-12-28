-- One row per notice, tender, lot and winner with its id, its links and own_status: what the row
-- says about its value without a look at other notices. Superseded rows are left out.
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
        false as value_repaired,
        false as currency_assumed,
        -- In these weeks some amounts are too high, even 100 or 1000 times, and the notice mostly
        -- does not tell which.
        coalesce(
            currency = 'PLN'
            and published_on between date '2026-02-24' and date '2026-04-30'
            and value >= 100000000
            and value = trunc(value),
            false
        ) as value_doubtful,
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
        coalesce(framework, false),
        value,
        currency,
        value_repaired,
        currency_assumed,
        value_doubtful,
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
)

select
    keyed.award_id,
    keyed.row_id,
    keyed.source,
    keyed.notice_number,
    keyed.procedure_id,
    keyed.lot_number,
    keyed.cpv,
    keyed.published_on,
    keyed.awarded_on,
    keyed.concluded_on,
    buyers.buyer_id,
    buyers.voivodeship as buyer_voivodeship,
    keyed.winner_name,
    keyed.winner_nip,
    {{ canonical_name('keyed.winner_name') }} as winner_canonical,
    links.confirmed_krs as winner_krs,
    case when {{ var('show_probable_links') }} then links.probable_krs end as winner_probable_krs,
    keyed.joint_bid,
    keyed.framework,
    keyed.value,
    keyed.currency,
    keyed.value_repaired,
    keyed.currency_assumed,
    keyed.value_doubtful,
    keyed.notice_value,
    keyed.notice_currency,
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
