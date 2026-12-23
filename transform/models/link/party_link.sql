-- One state per party. An identifier match is confirmed; a name and legal form match is probable
-- and sits in its own column, so a total over confirmed_krs can never include it. Anything that
-- points to two companies stays unlinked.
with parties as (
    select * from {{ ref('stg_party') }}
),

companies as (
    select
        krs,
        nip,
        regon,
        {{ canonical_name('name') }} as canonical,
        case legal_form
            when 'SPÓŁKA Z OGRANICZONĄ ODPOWIEDZIALNOŚCIĄ' then 'spzoo'
            when 'SPÓŁKA AKCYJNA' then 'sa'
            when 'PROSTA SPÓŁKA AKCYJNA' then 'psa'
            when 'SPÓŁKA JAWNA' then 'spj'
            when 'SPÓŁKA KOMANDYTOWA' then 'spk'
            when 'SPÓŁKA KOMANDYTOWO-AKCYJNA' then 'ska'
            when 'SPÓŁKA EUROPEJSKA' then 'se'
            when 'SPÓŁDZIELNIA' then 'spółdzielnia'
            when 'FUNDACJA' then 'fundacja'
            when 'STOWARZYSZENIE' then 'stowarzyszenie'
        end as form
    from {{ ref('stg_krs_company') }}
),

company_names as (
    select
        krs,
        form,
        case
            when {{ closing_form('canonical') }} = form
                then left(canonical, length(canonical) - length(form) - 1)
            else canonical
        end as core
    from companies
    where form is not null
),

identifier_hits as (
    select parties.party_id, companies.krs, 'nip' as via
    from parties
    inner join companies on parties.nip = companies.nip
    union all
    select parties.party_id, companies.krs, 'regon' as via
    from parties
    inner join companies on parties.regon = companies.regon
),

by_identifier as (
    select
        party_id,
        count(distinct krs) as companies,
        min(krs) as krs,
        count(distinct krs) filter (via = 'nip') as nip_companies,
        count(distinct krs) filter (via = 'regon') as regon_companies
    from identifier_hits
    group by party_id
),

-- A party from abroad is never matched by name against the Polish register, a masked one never.
named as (
    select party_id, {{ canonical_name('name') }} as canonical
    from parties
    where coalesce(upper(country), 'PL') in ('PL', 'POL') and not {{ is_masked('name') }}
),

-- A foundation, association or cooperative says its form inside the name, not at its end.
party_names as (
    select
        party_id,
        coalesce(
            {{ closing_form('canonical') }},
            nullif(
                regexp_extract(canonical, '(^| )(fundacja|stowarzyszenie|spółdzielnia)( |$)', 2),
                ''
            )
        ) as form,
        case
            when {{ closing_form('canonical') }} is null then canonical
            else regexp_replace(canonical, ' [a-z]+$', '')
        end as core
    from named
),

by_name as (
    select
        party_names.party_id,
        count(distinct company_names.krs) as companies,
        min(company_names.krs) as krs
    from party_names
    inner join company_names
        on party_names.core = company_names.core and party_names.form = company_names.form
    group by party_names.party_id
),

candidates as (
    select
        parties.*,
        by_identifier.companies as identifier_companies,
        by_identifier.nip_companies,
        by_identifier.regon_companies,
        by_name.companies as name_companies,
        coalesce(by_identifier.krs, by_name.krs) as candidate_krs
    from parties
    left join by_identifier using (party_id)
    left join by_name using (party_id)
),

-- The candidate's own numbers against the party's: a 14 digit REGON is a unit of its first nine.
checked as (
    select
        candidates.*,
        coalesce(candidates.nip <> companies.nip, false)
        or coalesce(left(candidates.regon, 9) <> left(companies.regon, 9), false) as contradicted
    from candidates
    left join companies on candidates.candidate_krs = companies.krs
),

decided as (
    select
        *,
        case
            when identifier_companies > 1 and nip_companies = 1 and regon_companies = 1
                then 'identifier_conflict'
            when identifier_companies > 1 then 'identifier_shared'
            when identifier_companies = 1 and contradicted then 'identifier_conflict'
            when identifier_companies = 1 and nip_companies = 1 and regon_companies = 1
                then 'nip_regon'
            when identifier_companies = 1 and nip_companies = 1 then 'nip'
            when identifier_companies = 1 then 'regon'
            when name_companies > 1 then 'name_shared'
            when name_companies = 1 and contradicted then 'name_identifier_conflict'
            when name_companies = 1 then 'name_form'
            else 'none'
        end as method
    from checked
)

select
    party_id,
    source,
    record,
    role,
    row_id,
    case
        when method in ('nip', 'regon', 'nip_regon') then 'confirmed'
        when method = 'name_form' then 'probable'
        when method = 'none' then 'absent'
        else 'ambiguous'
    end as state,
    method,
    case when method in ('nip', 'regon', 'nip_regon') then candidate_krs end as confirmed_krs,
    case when method = 'name_form' then candidate_krs end as probable_krs
from decided
