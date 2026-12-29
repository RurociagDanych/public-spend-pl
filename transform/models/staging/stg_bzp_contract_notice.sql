select
    file_stem || ':' || line as row_id,
    {{ field('notice_number') }} as notice_number,
    try_cast({{ field('published_on') }} as date) as published_on,
    {{ field('order_type') }} as order_type,
    -- Stored only, no model uses it yet: totals follow the mark of the result notice.
    try_cast({{ field('framework') }} as boolean) as framework,
    {{ field('cpv') }} as cpv,
    {{ amount('value') }} as value,
    {{ field('currency') }} as currency,
    {{ field('title') }} as title,
    try_cast({{ field('lot_count') }} as integer) as lot_count,
    try_cast({{ field('offer_deadline') }} as date) as offer_deadline,
    -- Null in files landed before the hour was read.
    try_cast({{ field('offer_deadline_at') }} as timestamp) as offer_deadline_at,
    {{ party('buyer') }},
    {{ field('buyer_locality') }} as buyer_locality,
    {{ field('buyer_voivodeship') }} as buyer_voivodeship
from ({{ landing('bzp') }})
where kind = 'contract_notice'
-- The same notice is in two day files, see stg_bzp_award. One file can also hold it twice with other
-- content, even another buyer: the line follows the content, so every build keeps the same row.
qualify row_number() over (
    partition by coalesce({{ field('notice_number') }}, file_stem || ':' || line)
    order by file_stem desc, line desc
) = 1
