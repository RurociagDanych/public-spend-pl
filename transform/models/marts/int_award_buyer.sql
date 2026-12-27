-- One buyer per award row. The key is the NIP; a REGON seen with exactly one NIP counts as that
-- NIP; without either, the canonical name. A name never joins a buyer that has a number. All masked
-- buyers are one group, which has no page and is in no ranking.
with rows as (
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

regon_nip as (
    select regon, min(nip) as nip
    from rows
    where regon is not null and nip is not null
    group by regon
    having count(distinct nip) = 1
)

select
    rows.row_key,
    rows.source,
    rows.row_id,
    case when {{ is_masked('rows.name') }} then 'masked' else coalesce(
        'nip:' || coalesce(rows.nip, regon_nip.nip),
        'regon:' || rows.regon,
        'name:' || md5({{ canonical_name('rows.name') }})
    ) end as buyer_id,
    rows.name,
    coalesce(rows.nip, regon_nip.nip) as nip,
    rows.regon,
    -- The filter already lands neither for a masked buyer.
    case when not {{ is_masked('rows.name') }} then rows.locality end as locality,
    case when not {{ is_masked('rows.name') }} then rows.voivodeship end as voivodeship,
    rows.published_on
from rows
left join regon_nip on rows.regon = regon_nip.regon
