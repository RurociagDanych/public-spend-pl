-- Every party of every staged row. row_id points back to the staging model of source and record.
{%- set parties = [
    ('ted', 'award', 'stg_ted_award', 'buyer'),
    ('ted', 'award', 'stg_ted_award', 'winner'),
    ('bzp', 'contract_notice', 'stg_bzp_contract_notice', 'buyer'),
    ('bzp', 'award', 'stg_bzp_award', 'buyer'),
    ('bzp', 'award', 'stg_bzp_award', 'winner'),
    ('eu_funds', 'project', 'stg_eu_funds_project', 'beneficiary'),
]
%}
{% for source, record, model, role in parties %}
select
    '{{ source }}:{{ record }}:{{ role }}:' || row_id as party_id,
    '{{ source }}' as source,
    '{{ record }}' as record,
    '{{ role }}' as role,
    row_id,
    {{ role }}_name as name,
    {{ role }}_nip as nip,
    {{ role }}_regon as regon,
    {{ role }}_country as country
from {{ ref(model) }}
{% if not loop.last %}union all{% endif %}
{% endfor %}
