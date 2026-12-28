-- One row per notice, tender, lot and winner. Add up summable_value per buyer or month: it is null
-- for a framework agreement, an amount out of range or unconfirmed, a contract that a later TED
-- notice lists again and a BZP row that TED also has. Add up summable_company_value per company:
-- it also leaves out joint bids, whose shares are not published.
select
    award.award_id,
    award.source,
    award.notice_number,
    award.lot_number,
    award.cpv,
    award.published_on,
    award.awarded_on,
    award.concluded_on,
    award.buyer_id,
    -- The notice comes first: a branch can have its seat away from that of the institution.
    coalesce(award.buyer_voivodeship, seat.voivodeship) as buyer_voivodeship,
    award.winner_name,
    award.winner_krs,
    award.winner_probable_krs,
    award.joint_bid,
    award.framework,
    award.value,
    award.currency,
    award.value_repaired,
    award.currency_assumed,
    award.summable_value,
    award.summable_company_value,
    award.value_status
from {{ ref('int_award') }} as award
left join {{ ref('int_buyer_seat') }} as seat on award.buyer_id = seat.buyer_id
