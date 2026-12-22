-- One row per winner and lot; of a joint bid only one row carries the value.
select
    file_stem || ':' || line as row_id,
    {{ field('notice_number') }} as notice_number,
    {{ field('contract_notice_number') }} as contract_notice_number,
    try_cast({{ field('joint_bid') }} as boolean) as joint_bid,
    try_cast({{ field('lot_number') }} as integer) as lot_number,
    {{ field('cpv') }} as cpv,
    {{ amount('value') }} as value,
    {{ field('currency') }} as currency,
    try_cast({{ field('published_on') }} as date) as published_on,
    try_cast({{ field('concluded_on') }} as date) as concluded_on,
    {{ party('buyer') }},
    {{ party('winner') }}
from ({{ landing('bzp') }})
where kind = 'award'
