-- Failed procedures whose purchase may still come back. The one approved exception to publishing
-- lot results as sums only: no contractor, lot or number of offers may be added here.
select
    ended.notice_number,
    ended.buyer_id,
    coalesce(ended.buyer_voivodeship, buyer.voivodeship) as buyer_voivodeship,
    ended.cpv,
    ended.first_result_on as cancelled_on,
    ended.reason,
    ended.first_result_on + {{ var('return_days') }} as return_until
from {{ ref('int_bzp_return') }} as ended
inner join {{ ref('buyer') }} as buyer on ended.buyer_id = buyer.buyer_id
where ended.reason <> 'awarded' and not ended.settled and ended.returned_on is null
