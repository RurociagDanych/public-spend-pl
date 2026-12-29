-- Deadlines for offers that a later notice moved, in Warsaw time. Two day files can hold the same.
select distinct
    {{ field('changed_notice_number') }} as changed_notice_number,
    try_cast({{ field('published_at') }} as timestamp) as published_at,
    try_cast({{ field('offer_deadline_at') }} as timestamp) as offer_deadline_at
from ({{ landing('bzp') }})
where kind = 'deadline_change'
