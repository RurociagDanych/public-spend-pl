-- Internal award model: one row per notice, tender, lot and winner, keeping file_stem so quality
-- can attribute every award row to its exact landing file without exposing file_stem in portal.
-- Each rule that compares rows has its own model; this one turns their answers into value_status.
with marked as (
    select
        award.*,
        coalesce(same_amount.several_winners, false) as several_winners,
        case
            when in_ted.award_id is not null then 'also_in_ted'
            when repeated.award_id is not null then 'repeated'
            when same_amount.place > 1 then 'same_amount'
            else award.own_status
        end as value_status
    from {{ ref('int_award_row') }} as award
    left join {{ ref('int_award_in_ted') }} as in_ted using (award_id)
    left join {{ ref('int_award_repeated') }} as repeated using (award_id)
    left join {{ ref('int_award_same_amount') }} as same_amount using (award_id)
),

-- Last of all rules: only an amount that would be summed can wait for a confirmation.
judged as (
    select
        * replace (
            case
                when value_status = 'counted' and value_doubtful then 'unconfirmed'
                else value_status
            end as value_status
        )
    from marked
)

select
    award_id,
    split_part(row_id, ':', 1) as file_stem,
    source,
    notice_number,
    lot_number,
    cpv,
    published_on,
    awarded_on,
    concluded_on,
    buyer_id,
    buyer_voivodeship,
    winner_name,
    winner_krs,
    winner_probable_krs,
    joint_bid,
    framework,
    value,
    currency,
    value_repaired,
    currency_assumed,
    case when value_status = 'counted' then value end as summable_value,
    case when value_status = 'counted' and not joint_bid and not several_winners then value end
        as summable_company_value,
    value_status
from judged
