-- A summed amount is a counted one, never of a framework agreement; one total row per group.
select award_id as key
from {{ ref('award') }}
where
    (summable_value is not null) <> (value_status = 'counted')
    or (framework and summable_value is not null)
    or summable_company_value is distinct from case when not joint_bid then summable_value end
union all
select source || ':' || coalesce(currency, '')
from {{ ref('monthly_summary') }}
group by month, source, currency
having count(*) > 1
