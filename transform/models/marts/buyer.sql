with names as (
    select buyer_id, name, count(*) as uses
    from {{ ref('int_award_buyer') }}
    group by buyer_id, name
),

named as (
    select buyer_id, name from names
    qualify row_number() over (partition by buyer_id order by uses desc, name) = 1
),

numbers as (
    select buyer_id, max(nip) as nip, max(regon) as regon
    from {{ ref('int_award_buyer') }}
    group by buyer_id
),

-- Only a confirmed link, and only when every linked row of the buyer names the same company.
companies as (
    select buyers.buyer_id, min(links.confirmed_krs) as krs
    from {{ ref('int_award_buyer') }} as buyers
    inner join {{ ref('party_link') }} as links
        on links.party_id = buyers.source || ':award:buyer:' || buyers.row_id
    group by buyers.buyer_id
    having count(distinct links.confirmed_krs) = 1
),

counts as (
    select buyer_id, count(*) as awards
    from {{ ref('award') }}
    group by buyer_id
)

select
    named.buyer_id,
    named.name,
    numbers.nip,
    numbers.regon,
    companies.krs,
    seats.locality,
    seats.voivodeship,
    coalesce(counts.awards, 0) as awards
from named
inner join numbers using (buyer_id)
left join companies using (buyer_id)
left join {{ ref('int_buyer_seat') }} as seats using (buyer_id)
left join counts using (buyer_id)
