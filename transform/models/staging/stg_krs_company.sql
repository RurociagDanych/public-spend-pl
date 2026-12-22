-- The newest answer of the register per number; a later 204 or 404 removes a company.
with landed as (
    {{ landing('krs') }}
),

batches as (
    select file_stem, max(try_cast({{ field('retrieved_on') }} as date)) as retrieved_on
    from landed
    where kind = 'batch'
    group by file_stem
),

answers as (
    select
        landed.kind,
        landed.fields,
        {{ field('krs') }} as krs,
        row_number() over (
            partition by {{ field('krs') }}
            order by batches.retrieved_on desc nulls last, landed.file_stem desc
        ) as newest
    from landed
    left join batches using (file_stem)
    where
        landed.kind = 'company'
        or (landed.kind = 'lookup' and {{ field('outcome') }} <> 'error')
)

select
    krs,
    {{ identifier(field('nip')) }} as nip,
    {{ identifier(field('regon')) }} as regon,
    {{ field('name') }} as name,
    {{ field('legal_form') }} as legal_form,
    try_cast({{ field('registered_on') }} as date) as registered_on,
    {{ field('locality') }} as locality,
    {{ field('voivodeship') }} as voivodeship,
    {{ field('pkd_main') }} as pkd_main,
    {{ field('status') }} as status
from answers
where newest = 1 and kind = 'company'
