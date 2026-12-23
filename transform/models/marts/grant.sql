-- One row per project of the newest EU Funds lists.
with rows as (
    select
        *,
        {{ out_of_range('grant', 'value', 'currency') }} as out_of_range
    from {{ ref('stg_eu_funds_project') }}
)

select
    'eu_funds:' || rows.row_id as grant_id,
    rows.contract_number,
    rows.programme,
    rows.fund,
    rows.beneficiary_name,
    links.confirmed_krs as beneficiary_krs,
    case when {{ var('show_probable_links') }} then links.probable_krs end
        as beneficiary_probable_krs,
    rows.started_on,
    rows.ended_on,
    rows.value,
    rows.eu_amount,
    rows.currency,
    case when not rows.out_of_range and rows.currency is not null then rows.value end
        as summable_value,
    case when not rows.out_of_range and rows.currency is not null then rows.eu_amount end
        as summable_eu_amount,
    case
        when rows.value is null or rows.currency is null then 'no_value'
        when rows.out_of_range then 'out_of_range'
        else 'counted'
    end as value_status
from rows
left join {{ ref('party_link') }} as links
    on links.party_id = 'eu_funds:project:beneficiary:' || rows.row_id
