select party_id
from {{ ref('stg_party') }}
full join {{ ref('party_link') }} using (party_id)
group by party_id
having count(*) <> 1 or count(state) <> 1
