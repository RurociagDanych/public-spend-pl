-- One row per notice, tender, lot and winner. Add up summable_value per buyer or month: it is null
-- for a framework agreement, an amount out of range, a contract that a later TED notice lists
-- again and a BZP row that TED also has. Add up summable_company_value per company: it also leaves
-- out joint bids, whose shares are not published.
select
    award_id,
    source,
    notice_number,
    lot_number,
    cpv,
    published_on,
    awarded_on,
    concluded_on,
    buyer_id,
    winner_name,
    winner_krs,
    winner_probable_krs,
    joint_bid,
    framework,
    value,
    currency,
    summable_value,
    summable_company_value,
    value_status
from {{ ref('int_award') }}
