-- A summed amount is a counted one, never of a framework agreement, and a company total takes no
-- joint bid; a repeated amount of a TED lot is summed or unconfirmed once, for no company when the
-- winners differ; one total row per group.
select award_id as key
from {{ ref('award') }}
where
    (summable_value is not null) <> (value_status = 'counted')
    or (framework and summable_value is not null)
    or (summable_company_value is not null
        and (joint_bid or summable_company_value is distinct from summable_value))
union all
select min(award_id)
from {{ ref('award') }}
where source = 'ted' and value_status in ('counted', 'unconfirmed', 'same_amount')
group by notice_number, lot_number, value, currency
having count(*) filter (value_status = 'same_amount') > 0
    and (
        count(*) filter (value_status <> 'same_amount') <> 1
        or count(summable_company_value) > 0 and count(distinct winner_name) > 1
    )
union all
select source || ':' || coalesce(currency, '')
from {{ ref('monthly_summary') }}
group by month, source, currency
having count(*) > 1
