-- Every settled procedure is in return_rate, every failed one of a published buyer in buyer_return
-- or, while neither settled nor returned, in open_return.
with ended as (
    select returns.*, buyer.buyer_id is not null as published
    from {{ ref('int_bzp_return') }} as returns
    left join {{ ref('buyer') }} as buyer on returns.buyer_id = buyer.buyer_id
),

counts as (
    select
        count(*) filter (settled) as settled,
        count(returned_on) filter (settled) as returned,
        count(*) filter (settled and published and reason <> 'awarded') as failed,
        count(returned_on) filter (settled and published and reason <> 'awarded')
            as failed_returned,
        count(*) filter (
            not settled and published and reason <> 'awarded' and returned_on is null
        ) as still_open
    from ended
),

rates as (
    select
        count(*) as reasons,
        sum(procedures) as procedures,
        sum(returned_90) as returned_90,
        bool_or(returned_30 > returned_90 or returned_90 > procedures) as reversed
    from {{ ref('return_rate') }}
),

buyers as (
    select
        coalesce(sum(failed_procedures), 0) as failed,
        coalesce(sum(returned_90), 0) as returned
    from {{ ref('buyer_return') }}
)

select counts.*
from counts, rates, buyers
where rates.reasons <> 3
    or rates.procedures <> counts.settled
    or rates.returned_90 <> counts.returned
    or rates.reversed
    or buyers.failed <> counts.failed
    or buyers.returned <> counts.failed_returned
    or counts.still_open <> (select count(*) from {{ ref('open_return') }})
