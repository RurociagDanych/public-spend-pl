{% for share in ['single_offer_share', 'cancelled_share', 'no_offer_share', 'over_budget_share'] %}
select '{{ share }}' as share, buyer_id
from {{ ref('buyer_outcome') }}
where {{ share }} not between 0 and 1 or similar_{{ share }} not between 0 and 1
union all
{% endfor %}
select 'coverage', null
from {{ ref('outcome_coverage') }}
where used_single_offer_share not between 0 and 1 or unused_single_offer_share not between 0 and 1
