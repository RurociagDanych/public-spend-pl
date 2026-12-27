-- The result of one lot as one notice states it. Internal: no row of it may be published.
select
    file_stem || ':' || line as row_id,
    {{ field('contract_notice_number') }} as contract_notice_number,
    try_cast({{ field('lot_number') }} as integer) as lot_number,
    {{ field('cpv') }} as cpv,
    {{ field('outcome') }} as outcome,
    try_cast({{ field('offers') }} as integer) as offers,
    {{ field('cancellation_basis') }} as cancellation_basis,
    try_cast({{ field('published_on') }} as date) as published_on
from ({{ landing('bzp') }})
where kind = 'lot_outcome'
