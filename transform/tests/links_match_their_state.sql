select party_id
from {{ ref('party_link') }}
where
    (confirmed_krs is not null) <> (state = 'confirmed')
    or (probable_krs is not null) <> (state = 'probable')
