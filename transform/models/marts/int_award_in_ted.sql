-- The overlap rule: the same buyer, winner, amount and contract date in both sources is one
-- contract. TED keeps it. Two masked winners count as the same one, two masked buyers do not.
-- A TED row that a later notice repeats still marks its BZP copy: the contract is in TED.
select distinct bzp.award_id
from {{ ref('int_award_row') }} as bzp
inner join {{ ref('int_award_row') }} as ted
    on ted.source = 'ted'
    and ted.own_status = 'counted'
    and ted.buyer_id = bzp.buyer_id
    and ted.value = bzp.value
    and ted.currency = bzp.currency
    and ted.concluded_on = bzp.concluded_on
    and ted.buyer_id <> 'masked'
    and (ted.winner_nip = bzp.winner_nip or ted.winner_canonical = bzp.winner_canonical)
where bzp.source = 'bzp' and bzp.own_status = 'counted'
