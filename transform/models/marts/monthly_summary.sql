-- Totals per month, source and currency. TED and BZP stay separate rows. Awards count in the
-- month of publication, grants in the month the project starts.
with rows as (
    select source, published_on as day, currency, value, summable_value, null as eu, value_status
    from {{ ref('award') }}
    union all
    select
        'eu_funds', started_on, currency, value, summable_value, summable_eu_amount, value_status
    from {{ ref('grant') }}
)

select
    date_trunc('month', day)::date as month,
    source,
    currency,
    count(*) as records,
    count(summable_value) as counted_records,
    sum(summable_value) as total_value,
    sum(eu) as total_eu_amount,
    count(*) filter (value_status = 'out_of_range') as out_of_range_records,
    count(*) filter (value_status = 'unconfirmed') as unconfirmed_records,
    sum(value) filter (value_status = 'unconfirmed') as unconfirmed_value
from rows
group by all
