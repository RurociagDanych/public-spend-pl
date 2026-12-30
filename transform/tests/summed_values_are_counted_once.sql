-- A summed amount is a counted one, never of a framework agreement, and a company total takes no
-- joint bid; a repeated amount of a TED lot is summed or unconfirmed once, for no company when the
-- winners differ, in more than the spelling of a name; one total row per group.
select award_id as key
from {{ ref('award') }}
where
    (summable_value is not null) <> (value_status = 'counted')
    or (framework and summable_value is not null)
    or (summable_company_value is not null
        and (joint_bid or summable_company_value is distinct from summable_value))
union all
select min(award.award_id)
from {{ ref('award') }} as award
left join {{ ref('int_award_row') }} as own using (award_id)
where award.source = 'ted' and award.value_status in ('counted', 'unconfirmed', 'same_amount')
group by award.notice_number, award.lot_number, award.value, award.currency
having count(*) filter (award.value_status = 'same_amount') > 0
    and (
        count(*) filter (award.value_status <> 'same_amount') <> 1
        or count(award.summable_company_value) > 0 and count(distinct own.winner_canonical) > 1
    )
union all
select source || ':' || coalesce(currency, '')
from {{ ref('monthly_summary') }}
group by month, source, currency
having count(*) > 1
