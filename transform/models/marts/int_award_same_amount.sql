-- The rows of a TED lot whose equal amounts are one amount: only the row in place 1 is summed.
-- Rows that a later notice repeats do not take part.

-- Where a TED notice states its own total, the total can tell how to read equal amounts of a lot:
-- all its rows add up to it, or they do with each amount of a lot taken once. Neither holds for a
-- notice without a total, with rows in another currency or with a total that matches no sum.
with stated as (
    select
        notice_number,
        case
            when sum(value) = max(notice_value) then 'all'
            when sum(value) filter (copy = 1) = max(notice_value) then 'once'
        end as answer
    from (
        select
            notice_number,
            value,
            currency,
            notice_value,
            notice_currency,
            row_number() over (
                partition by notice_number, lot_number, value, currency order by award_id
            ) as copy
        from {{ ref('int_award_row') }}
        where source = 'ted' and value is not null
    )
    group by notice_number
    having count(distinct currency) = 1 and min(currency) = max(notice_currency)
),

candidates as (
    select
        award_id,
        notice_number,
        lot_number,
        value,
        currency,
        joint_bid,
        winner_canonical,
        stated.answer,
        case when not {{ is_masked('winner_name') }}
            then coalesce(winner_nip, winner_canonical) end as winner_key
    from {{ ref('int_award_row') }}
    left join stated using (notice_number)
    anti join {{ ref('int_award_repeated') }} using (award_id)
    where source = 'ted' and own_status = 'counted' and notice_number is not null and value > 0
)

-- Without that answer: several named winners of a lot with one amount mostly state its total or
-- ceiling each, such as a framework agreement not marked as one. It is counted on one row. One
-- winner with equal contracts, or persons hired at one rate, are separate contracts: there the sum
-- of all of them is mostly the total that the notices state. No company total takes an amount that
-- several winners share: the shares are not known.
select
    award_id,
    row_number() over (same_amount order by joint_bid, award_id) as place,
    -- A publisher can give two companies one number, so the names are compared too.
    min(coalesce(winner_key, award_id)) over same_amount
        <> max(coalesce(winner_key, award_id)) over same_amount
        or min(winner_canonical) over same_amount
        <> max(winner_canonical) over same_amount as several_winners
from candidates
window same_amount as (partition by notice_number, lot_number, value, currency)
qualify case answer
    when 'all' then false
    when 'once' then count(*) over same_amount > 1
    else min(winner_key) over same_amount <> max(winner_key) over same_amount
end
