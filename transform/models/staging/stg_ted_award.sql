-- One row per winner and lot. Sum countable_value, never value: it skips superseded rows and counts
-- equal values of a framework agreement once per notice and lot. Joint bidders share publication_number and
-- tender_id, and only one of them carries the value.
with awards as (
    select * from ({{ landing('ted') }}) where kind = 'award'
    -- Rows equal in every field are one tender twice: older landing files repeat rows.
    qualify row_number() over (partition by fields::varchar order by file_stem, line) = 1
),

changed as (
    select distinct {{ field('changes_notice') }} as reference
    from awards
    where {{ field('changes_notice') }} is not null
),

staged as (
select
    file_stem || ':' || line as row_id,
    {{ field('publication_number') }} as publication_number,
    {{ field('notice_id') }} as notice_id,
    {{ field('changes_notice') }} as changes_notice,
    coalesce(
        {{ field('publication_number') }} in (select reference from changed)
        or {{ field('notice_id') }} in (select reference from changed),
        false
    ) as superseded,
    {{ field('tender_id') }} as tender_id,
    try_cast({{ field('tenderers') }} as integer) as tenderers,
    try_cast({{ field('framework') }} as boolean) as framework,
    try_cast({{ field('lot_number') }} as integer) as lot_number,
    {{ field('cpv') }} as cpv,
    {{ amount('value') }} as value,
    {{ field('currency') }} as currency,
    try_cast({{ field('published_on') }} as date) as published_on,
    try_cast({{ field('awarded_on') }} as date) as awarded_on,
    try_cast({{ field('concluded_on') }} as date) as concluded_on,
    {{ party('buyer') }},
    {{ party('winner') }}
from awards
)

select
    *,
    case
        when superseded then null
        when framework and row_number() over (
            partition by publication_number, lot_number, value, currency order by row_id
        ) > 1 then null
        else value
    end as countable_value
from staged
