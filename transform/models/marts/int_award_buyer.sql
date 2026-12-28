-- One buyer per award row. The key is the NIP. A row without one takes the NIP seen with its REGON,
-- else the one seen with its name and town, each only when all rows that state a NIP agree on it.
-- What is left is its REGON, else its canonical name. All masked buyers are one group, which has no
-- page and is in no ranking.
with stated as (
    {% for source in ('ted', 'bzp') %}
    select
        '{{ source }}:' || row_id as row_key,
        '{{ source }}' as source,
        row_id,
        buyer_name as name,
        buyer_nip as nip,
        buyer_regon as regon,
        buyer_locality as locality,
        {{ 'buyer_voivodeship' if source == 'bzp' else 'null::varchar' }} as voivodeship,
        published_on
    from {{ ref('stg_' ~ source ~ '_award') }}
    {% if not loop.last %}union all{% endif %}
    {% endfor %}
),

rows as (
    select
        *,
        {{ canonical_name('name') }} as canonical,
        lower(trim(locality)) as town
    from stated
),

-- Both steps read stated numbers only, never what the other gave, so no join leads to a next one.
regon_nip as (
    select regon, min(nip) as nip
    from rows
    where regon is not null and nip is not null
    group by regon
    having count(distinct nip) = 1
),

-- Rows without a NIP count here for the voivodeship: one name and town in two of them, such as the
-- school of a village whose name is common, are two institutions.
named_nip as (
    select canonical, town, min(nip) as nip
    from rows
    where not {{ is_masked('name') }} and canonical <> '' and town <> ''
    group by canonical, town
    having count(distinct nip) = 1 and count(distinct voivodeship) <= 1
),

-- The first nine digits are the institution, the other five its local unit.
nip_regons as (
    select nip, list(distinct left(regon, 9)) as regons
    from rows
    where nip is not null and regon is not null
    group by nip
),

resolved as (
    select
        rows.*,
        coalesce(
            rows.nip,
            regon_nip.nip,
            case
                when rows.regon is null
                    or nip_regons.regons is null
                    or list_contains(nip_regons.regons, left(rows.regon, 9))
                    then named_nip.nip
            end
        ) as buyer_nip
    from rows
    left join regon_nip on rows.regon = regon_nip.regon
    left join named_nip on rows.canonical = named_nip.canonical and rows.town = named_nip.town
    left join nip_regons on named_nip.nip = nip_regons.nip
)

select
    resolved.row_key,
    resolved.source,
    resolved.row_id,
    case when {{ is_masked('resolved.name') }} then 'masked' else coalesce(
        'nip:' || resolved.buyer_nip,
        'regon:' || resolved.regon,
        'name:' || md5(resolved.canonical)
    ) end as buyer_id,
    resolved.name,
    resolved.buyer_nip as nip,
    resolved.nip is not null as states_nip,
    resolved.regon,
    -- The filter already lands neither for a masked buyer.
    case when not {{ is_masked('resolved.name') }} then resolved.locality end as locality,
    case when not {{ is_masked('resolved.name') }} then resolved.voivodeship end as voivodeship,
    resolved.published_on
from resolved
