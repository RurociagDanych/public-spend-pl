-- One row per project of the newest EU Funds lists.
with rows as (
    select
        *,
        split_part(row_id, '-', 1) as dataset_id,
        {{ out_of_range('grant', 'value', 'currency') }} as out_of_range
    from {{ ref('stg_eu_funds_project') }}
),

keyed as (
    select
        *,
        'eu_funds:' || dataset_id || ':' || md5(
            json_array(
                contract_number,
                row_number() over (
                    partition by dataset_id, contract_number
                    order by
                        beneficiary_name nulls last,
                        beneficiary_nip nulls last,
                        beneficiary_regon nulls last,
                        programme nulls last,
                        fund nulls last,
                        started_on nulls last,
                        ended_on nulls last,
                        value nulls last,
                        eu_amount nulls last,
                        currency nulls last,
                        split_part(row_id, ':', 1),
                        try_cast(split_part(row_id, ':', 2) as bigint)
                )
            )::varchar
        ) as grant_id
    from rows
)

select
    keyed.grant_id,
    keyed.contract_number,
    keyed.programme,
    keyed.fund,
    keyed.beneficiary_name,
    links.confirmed_krs as beneficiary_krs,
    case when {{ var('show_probable_links') }} then links.probable_krs end
        as beneficiary_probable_krs,
    keyed.started_on,
    keyed.ended_on,
    keyed.value,
    keyed.eu_amount,
    keyed.currency,
    case when not keyed.out_of_range and keyed.currency is not null then keyed.value end
        as summable_value,
    case when not keyed.out_of_range and keyed.currency is not null then keyed.eu_amount end
        as summable_eu_amount,
    case
        when keyed.value is null or keyed.currency is null then 'no_value'
        when keyed.out_of_range then 'out_of_range'
        else 'counted'
    end as value_status
from keyed
left join {{ ref('party_link') }} as links
    on links.party_id = 'eu_funds:project:beneficiary:' || keyed.row_id
