-- One row per winner and lot; of a joint bid only one row carries the value.
-- A notice in two day files counts once: older landing files also hold the next day.
with awards as (
    select * from ({{ landing('bzp') }})
    where kind = 'award'
    qualify file_stem = max(file_stem) over (
        partition by coalesce({{ field('notice_number') }}, file_stem || ':' || line)
    )
),

staged as (
select
    file_stem || ':' || line as row_id,
    {{ field('notice_number') }} as notice_number,
    {{ field('contract_notice_number') }} as contract_notice_number,
    try_cast({{ field('joint_bid') }} as boolean) as joint_bid,
    -- Null in files landed before the mark was read.
    try_cast({{ field('framework') }} as boolean) as framework,
    try_cast({{ field('lot_number') }} as integer) as lot_number,
    {{ field('cpv') }} as cpv,
    {{ amount('value') }} as value,
    {{ field('currency') }} as currency,
    try_cast({{ field('published_on') }} as date) as published_on,
    try_cast({{ field('concluded_on') }} as date) as concluded_on,
    {{ party('buyer') }},
    {{ field('buyer_locality') }} as buyer_locality,
    {{ field('buyer_voivodeship') }} as buyer_voivodeship,
    {{ party('winner') }}
from awards
)

-- A result published again under a new number: only the latest of the equal rows counts.
select
    *,
    contract_notice_number is not null
    and notice_number < max(notice_number) over (
        partition by
            contract_notice_number, lot_number, winner_name, winner_nip, value, concluded_on
    ) as superseded
from staged
