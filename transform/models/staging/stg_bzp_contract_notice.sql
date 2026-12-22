select
    file_stem || ':' || line as row_id,
    {{ field('notice_number') }} as notice_number,
    try_cast({{ field('published_on') }} as date) as published_on,
    {{ field('cpv') }} as cpv,
    {{ amount('value') }} as value,
    {{ field('currency') }} as currency,
    {{ party('buyer') }}
from ({{ landing('bzp') }})
where kind = 'contract_notice'
