-- Every unconfirmed award has an amount and a currency, and monthly_summary holds each of them once.
with awards as (
    select
        date_trunc('month', published_on)::date as month,
        source,
        currency,
        count(*) as records,
        sum(value) as total
    from {{ ref('award') }}
    where value_status = 'unconfirmed'
    group by all
),

months as (
    select month, source, currency, unconfirmed_records as records, unconfirmed_value as total
    from {{ ref('monthly_summary') }}
    where unconfirmed_records > 0 or unconfirmed_value is not null
)

select 'month' as problem, source || ' ' || month as row_key
from (
    (select * from awards except select * from months)
    union all
    (select * from months except select * from awards)
)
union all
select 'award', award_id
from {{ ref('award') }}
where value_status = 'unconfirmed' and (value is null or currency is null)
