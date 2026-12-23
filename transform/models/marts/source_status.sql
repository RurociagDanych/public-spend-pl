-- Freshness and counts per source. Dates are those of the landed partitions, so a source that
-- is still loading shows its missing days. Filter drops cover every record kind of a source.
{% set sources = [('bzp', 'award'), ('eu_funds', 'project'), ('krs', 'company'), ('ted', 'award')] %}
with landed as (
    {% for source, record in sources %}
    select
        '{{ source }}' as source,
        file_stem,
        kind,
        kind = '{{ record }}' as is_record,
        '[masked]' in (
            {{ field('buyer_name') }}, {{ field('winner_name') }}, {{ field('beneficiary_name') }}
        ) as is_masked,
        coalesce({{ field('counter') }}, '') as counter,
        try_cast({{ field('count') }} as bigint) as counted,
        try_cast({{ field('retrieved_on') }} as date) as retrieved_on,
        -- A drops row has its count beside the kind, a counter row under fields.
        drop_count
    from ({{ landing(source) }})
    {% if not loop.last %}union all{% endif %}
    {% endfor %}
),

-- Listed from the directory: a finished day without a row, such as a weekend of TED, has a file.
listed as (
    {% for source, _ in sources %}
    select
        '{{ source }}' as source,
        regexp_replace(parse_filename(file, false, 'system'), '\.jsonl\.gz$', '') as file_stem
    from glob('{{ var("landing") | replace("'", "''") }}/{{ source }}/*.jsonl.gz')
    {% if not loop.last %}union all{% endif %}
    {% endfor %}
),

files as (
    select
        source,
        file_stem,
        coalesce(
            try_cast(nullif(regexp_extract(file_stem, '\d{4}-\d{2}-\d{2}'), '') as date),
            max(retrieved_on)
        ) as day
    from listed
    left join landed using (source, file_stem)
    group by source, file_stem
),

spans as (
    select
        source,
        count(*) as files,
        min(day) as first_date,
        max(day) as last_date,
        case
            when source in ('bzp', 'ted')
                then date_diff('day', min(day), max(day)) + 1 - count(distinct day)
        end as missing_days
    from files
    group by source
),

counts as (
    select
        source,
        count(*) filter (is_record) as landed_records,
        count(*) filter (is_record and is_masked) as masked_records,
        coalesce(sum(drop_count) filter (kind = 'drops'), 0) as dropped_by_filter,
        coalesce(
            sum(counted) filter (
                kind = 'counter' and (counter like 'fail\_%' escape '\' or counter = 'rows_unreadable')
            ),
            0
        ) as unreadable
    from landed
    group by source
),

published as (
    select source, count(*) as records, count(*) filter (value_status = 'out_of_range') as flagged
    from {{ ref('award') }}
    group by source
    union all
    select 'eu_funds', count(*), count(*) filter (value_status = 'out_of_range')
    from {{ ref('grant') }}
    union all
    select 'krs', count(*), 0 from {{ ref('company') }}
)

select
    spans.source,
    spans.files,
    spans.first_date,
    spans.last_date,
    spans.missing_days,
    counts.landed_records,
    coalesce(published.records, 0) as published_records,
    -- Superseded, repeated or replaced by a newer list or register answer.
    counts.landed_records - coalesce(published.records, 0) as superseded_or_repeated,
    counts.masked_records,
    counts.dropped_by_filter,
    counts.unreadable,
    coalesce(published.flagged, 0) as out_of_range_values
from spans
inner join counts using (source)
left join published using (source)
