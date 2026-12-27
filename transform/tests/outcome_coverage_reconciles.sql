-- One row whose parts add up to all lots, and whose used lots are those of buyer_outcome.
select count(*) as coverage_rows
from {{ ref('outcome_coverage') }}
having count(*) <> 1
    or sum(lots) <> sum(
        without_notice_number + notice_not_found + without_buyer + buyer_without_award + used
    )
    or sum(used) <> (select coalesce(sum(lots), 0) from {{ ref('buyer_outcome') }})
