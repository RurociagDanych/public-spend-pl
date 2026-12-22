-- Each list file is complete, so only the newest one of a dataset counts.
with landed as (
    {{ landing('eu_funds') }}
),

files as (
    select
        file_stem,
        row_number() over (
            partition by split_part(file_stem, '-', 1)
            order by
                regexp_extract(file_stem, '\d{4}-\d{2}-\d{2}') desc,
                try_cast(split_part(file_stem, '-', 5) as bigint) desc
        ) as newest
    from (select distinct file_stem from landed)
)

select
    file_stem || ':' || line as row_id,
    {{ field('contract_number') }} as contract_number,
    {{ field('programme') }} as programme,
    {{ field('fund') }} as fund,
    {{ amount('value') }} as value,
    {{ amount('eu_amount') }} as eu_amount,
    {{ field('currency') }} as currency,
    try_cast({{ field('started_on') }} as date) as started_on,
    try_cast({{ field('ended_on') }} as date) as ended_on,
    {{ party('beneficiary') }}
from landed
inner join files using (file_stem)
where files.newest = 1 and landed.kind = 'project'
