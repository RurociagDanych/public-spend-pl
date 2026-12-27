-- One row per BZP contract notice without its version: content of the newest version, day of the
-- earliest. buyer_id is null when the notice gives no NIP.
select
    {{ notice_key('notice_number') }} as notice_key,
    notice_number,
    'nip:' || buyer_nip as buyer_id,
    buyer_voivodeship,
    order_type,
    cpv,
    min(published_on) over (
        partition by {{ notice_key('notice_number') }}
    ) as announced_on
from {{ ref('stg_bzp_contract_notice') }}
where notice_number is not null
-- The version ends the number, so the highest number is the newest version.
qualify row_number() over (
    partition by {{ notice_key('notice_number') }} order by notice_number desc
) = 1
