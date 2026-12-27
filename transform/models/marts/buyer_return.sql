-- The settled failed procedures of a buyer and how many of them came back.
select
    ended.buyer_id,
    count(*) as failed_procedures,
    count(ended.returned_on) as returned_90
from {{ ref('int_bzp_return') }} as ended
semi join {{ ref('buyer') }} as buyer on ended.buyer_id = buyer.buyer_id
where ended.settled and ended.reason <> 'awarded'
group by ended.buyer_id
