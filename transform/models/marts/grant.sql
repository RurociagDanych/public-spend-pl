-- One row per project of the newest EU Funds lists.
with rows as (
    select
        *,
        {{ implausible('value', 'currency') }} as implausible
    from {{ ref('stg_eu_funds_project') }}
)

select
    'eu_funds:' || rows.row_id as grant_id,
    rows.contract_number,
    rows.programme,
    rows.fund,
    rows.beneficiary_name,
    links.confirmed_krs as beneficiary_krs,
    rows.started_on,
    rows.ended_on,
    rows.value,
    rows.eu_amount,
    rows.currency,
    case when not rows.implausible and rows.currency is not null then rows.value end
        as summable_value,
    case when not rows.implausible and rows.currency is not null then rows.eu_amount end
        as summable_eu_amount,
    case
        when rows.value is null or rows.currency is null then 'no_value'
        when rows.implausible then 'implausible'
        else 'counted'
    end as value_status
from rows
left join {{ ref('party_link') }} as links
    on links.party_id = 'eu_funds:project:beneficiary:' || rows.row_id
