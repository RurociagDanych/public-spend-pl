-- Every company of the register data, with what is linked to it by NIP or REGON only.
with won as (
    select winner_krs as krs, count(*) as awards_won
    from {{ ref('award') }}
    group by winner_krs
),

received as (
    select beneficiary_krs as krs, count(*) as grants_received
    from {{ ref('grant') }}
    group by beneficiary_krs
)

select
    companies.krs,
    companies.nip,
    companies.regon,
    companies.name,
    companies.legal_form,
    companies.registered_on,
    companies.locality,
    companies.voivodeship,
    companies.pkd_main,
    companies.status,
    coalesce(won.awards_won, 0) as awards_won,
    coalesce(received.grants_received, 0) as grants_received
from {{ ref('stg_krs_company') }} as companies
left join won using (krs)
left join received using (krs)
