-- How the BZP procedures of a buyer ended, beside what similar procedures of other buyers give.
-- Shares are means over procedures, so one with many lots counts once.
{%- set shares = {
    'single_offer': 'offer_lots',
    'cancelled': 'lots',
    'no_offer': 'lots',
    'over_budget': 'lots',
} %}
{%- set least = var('outcome_min_procedures') %}
-- A procedure of an unknown buyer is left out: it could be one of the buyer it is compared with.
with procedures as (
    select
        *,
        {% for name, base in shares.items() %}
        -- Decimal sums are exact: taking the own sum off a sum of floats could leave less than zero.
        ({{ name }}_lots / nullif({{ base }}, 0))::decimal(18, 12) as {{ name }},
        {% endfor %}
        days_to_result as days
    from {{ ref('int_bzp_procedure') }}
    where buyer_id is not null and first_result_on > {{ outcomes_after() }}
),

totals as (
    select
        buyer_id,
        count(*) as procedures,
        {% for name in ['lots', 'awarded_lots', 'offer_lots', 'single_offer_lots',
            'cancelled_lots', 'no_offer_lots', 'over_budget_lots'] %}
        sum({{ name }})::bigint as {{ name }},
        {% endfor %}
        min(first_result_on) as first_result_on,
        max(last_result_on) as last_result_on,
        {% for name in shares %}
        count({{ name }}) as {{ name }}_n,
        sum({{ name }}) / nullif(count({{ name }}), 0) as {{ name }}_share,
        {% endfor %}
        count(days) as days_n,
        median(days) as median_days
    from procedures
    group by buyer_id
),

-- One group is an order type and CPV division; a null is a group of its own.
cells as (
    select
        buyer_id,
        order_type,
        cpv_division,
        {% for name in shares %}
        count({{ name }}) as {{ name }}_n,
        coalesce(sum({{ name }}), 0) as {{ name }}_sum,
        {% endfor %}
        count(days) as days_n
    from procedures
    group by buyer_id, order_type, cpv_division
),

-- Counts and sums of all others, in the group and in its order type over all divisions.
others as (
    select
        buyer_id,
        order_type,
        cpv_division,
        {% for name in shares %}
        {{ name }}_n,
        sum({{ name }}_n) over in_group - {{ name }}_n as {{ name }}_group_n,
        sum({{ name }}_sum) over in_group - {{ name }}_sum as {{ name }}_group_sum,
        sum({{ name }}_n) over in_type - sum({{ name }}_n) over own_type as {{ name }}_type_n,
        sum({{ name }}_sum) over in_type - sum({{ name }}_sum) over own_type as {{ name }}_type_sum,
        {% endfor %}
        days_n,
        sum(days_n) over in_group - days_n as days_group_n,
        sum(days_n) over in_type - sum(days_n) over own_type as days_type_n
    from cells
    window
        in_group as (partition by order_type, cpv_division),
        in_type as (partition by order_type),
        own_type as (partition by buyer_id, order_type)
),

-- These medians include the buyer: one without it would need a median per buyer and group, too
-- dear for the small difference.
group_medians as (
    select order_type, cpv_division, median(days) as days
    from procedures
    group by order_type, cpv_division
),

type_medians as (
    select order_type, median(days) as days from procedures group by order_type
),

expected as (
    select
        others.buyer_id,
        {% for name in shares %}
        others.{{ name }}_n,
        case
            when {{ name }}_group_n >= {{ least }} then {{ name }}_group_sum / {{ name }}_group_n
            else {{ name }}_type_sum / nullif({{ name }}_type_n, 0)
        end as {{ name }},
        {% endfor %}
        others.days_n,
        case
            when days_group_n >= {{ least }} then group_medians.days
            when days_type_n > 0 then type_medians.days
        end as days
    from others
    left join group_medians
        on others.order_type is not distinct from group_medians.order_type
        and others.cpv_division is not distinct from group_medians.cpv_division
    left join type_medians on others.order_type is not distinct from type_medians.order_type
),

similar_procedures as (
    select
        buyer_id,
        {% for name in ['single_offer', 'cancelled', 'no_offer', 'over_budget', 'days'] %}
        sum({{ name }} * {{ name }}_n)
            / nullif(sum({{ name }}_n) filter ({{ name }} is not null), 0) as {{ name }}
        {%- if not loop.last %},{% endif %}
        {% endfor %}
    from expected
    group by buyer_id
)

select
    totals.buyer_id,
    totals.procedures,
    totals.lots,
    totals.awarded_lots,
    totals.offer_lots,
    totals.single_offer_lots,
    totals.cancelled_lots,
    totals.no_offer_lots,
    totals.over_budget_lots,
    totals.first_result_on,
    totals.last_result_on,
    {% for name in shares %}
    case when totals.{{ name }}_n >= {{ least }} then totals.{{ name }}_share end
        as {{ name }}_share,
    case when totals.{{ name }}_n >= {{ least }} then similar_procedures.{{ name }} end
        as similar_{{ name }}_share,
    {% endfor %}
    case when totals.days_n >= {{ least }} then totals.median_days end as median_days,
    case when totals.days_n >= {{ least }} then similar_procedures.days end as similar_median_days
from totals
inner join similar_procedures on totals.buyer_id = similar_procedures.buyer_id
-- Only a buyer with a published name; the others still count as similar procedures.
semi join {{ ref('buyer') }} as buyer on totals.buyer_id = buyer.buyer_id
