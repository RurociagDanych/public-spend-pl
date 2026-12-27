-- Town and voivodeship of a buyer: the most frequent value when at least 90% of the rows that state
-- one agree, else null. Branches of one institution state different ones, and none is then right.
with stated as (
    select buyer_id, trim(locality) as locality, voivodeship
    from {{ ref('int_award_buyer') }}
    -- TED speaks only for a buyer that BZP does not know.
    qualify source = 'bzp' or not bool_or(source = 'bzp') over (partition by buyer_id)
),

facts as (
    -- Towns are compared without case.
    select buyer_id, 'locality' as fact, lower(locality) as value, locality as spelling
    from stated
    where locality <> ''
    union all
    select buyer_id, 'voivodeship', voivodeship, voivodeship
    from stated
    where voivodeship is not null
),

spellings as (
    select
        buyer_id,
        fact,
        spelling,
        count(*) as uses,
        sum(count(*)) over (partition by buyer_id, fact, value) as value_uses,
        sum(count(*)) over (partition by buyer_id, fact) as all_uses
    from facts
    group by buyer_id, fact, value, spelling
),

-- Only one value can reach 90%, so what is left to choose is its spelling.
agreed as (
    select buyer_id, fact, spelling
    from spellings
    where 10 * value_uses >= 9 * all_uses
    qualify row_number() over (partition by buyer_id, fact order by uses desc, spelling) = 1
)

select
    buyer_id,
    max(spelling) filter (fact = 'locality') as locality,
    max(spelling) filter (fact = 'voivodeship') as voivodeship
from agreed
group by buyer_id
