-- One row per winner and lot; of a joint bid only one row carries the value.
-- A notice in two day files counts once: older landing files also hold the next day.
with awards as (
    select * from ({{ landing('bzp') }})
    where kind = 'award'
    qualify file_stem = max(file_stem) over (
        partition by coalesce({{ field('notice_number') }}, file_stem || ':' || line)
    )
),

staged as (
select
    file_stem || ':' || line as row_id,
    {{ field('notice_number') }} as notice_number,
    {{ field('contract_notice_number') }} as contract_notice_number,
    try_cast({{ field('joint_bid') }} as boolean) as joint_bid,
    -- Null in files landed before the mark was read.
    try_cast({{ field('framework') }} as boolean) as framework,
    try_cast({{ field('lot_number') }} as integer) as lot_number,
    {{ field('cpv') }} as cpv,
    {{ amount('value') }} as value,
    {{ field('currency') }} as currency,
    -- Null in files landed before the price of the chosen offer was read.
    {{ amount('offer_price') }} as offer_price,
    {{ field('offer_currency') }} as offer_currency,
    try_cast({{ field('published_on') }} as date) as published_on,
    try_cast({{ field('concluded_on') }} as date) as concluded_on,
    {{ party('buyer') }},
    {{ field('buyer_locality') }} as buyer_locality,
    {{ field('buyer_voivodeship') }} as buyer_voivodeship,
    {{ party('winner') }}
from awards
),

assumed as (
    select * replace (case when currency_assumed then 'PLN' else currency end as currency)
    from (
        select
            *,
            {{ lacks_only_currency('notice_number', 'published_on', 'value', 'currency') }}
                as currency_assumed
        from staged
    )
),

-- In autumn 2022 many notices lost the decimal comma of the contract value. Correct ones stand on
-- the same days, so only exactly 100 times the price of the chosen offer proves the loss. A value
-- near that is doubtful: the comma may be lost and the price not be that of the whole contract.
compared as (
    select
        * exclude (comparable),
        coalesce(comparable and value = offer_price * 100, false) as value_repaired,
        coalesce(
            comparable
            and value <> offer_price * 100
            and value between offer_price * 90 and offer_price * 110,
            false
        ) as value_doubtful
    from (
        select
            *,
            published_on between date '2022-10-01' and date '2022-12-31'
            and currency = offer_currency
            and offer_price > 0 as comparable
        from assumed
    )
),

repaired as (
    select * replace (case when value_repaired then offer_price else value end as value)
    from compared
)

-- A result published again under a new number: only the latest of the equal rows counts.
select
    *,
    contract_notice_number is not null
    and notice_number < max(notice_number) over (
        partition by
            contract_notice_number, lot_number, winner_name, winner_nip, value, concluded_on
    ) as superseded
from repaired
