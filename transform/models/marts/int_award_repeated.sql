-- A buyer can list the contracts of a procedure again in a later result notice that is not marked
-- as a change. The latest notice keeps them. Without the procedure two contracts of one price and
-- day look the same, so rows landed before it was read stay counted.
select award_id
from {{ ref('int_award_row') }}
where own_status = 'counted' and procedure_id is not null and concluded_on is not null
qualify dense_rank() over (
    partition by
        procedure_id, coalesce(winner_nip, winner_canonical), lot_number, value, currency,
        concluded_on
    order by published_on desc, notice_number desc
) > 1
