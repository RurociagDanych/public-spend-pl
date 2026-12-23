-- One row per landing file with its day: the date in the name, or the day a KRS number range was
-- retrieved. Listed from the directory: a finished day without a row, such as a weekend of TED,
-- has a file.
with listed as (
    {% for source in ['bzp', 'eu_funds', 'krs', 'ted'] %}
    select
        '{{ source }}' as source,
        regexp_replace(parse_filename(file, false, 'system'), '\.jsonl\.gz$', '') as file_stem
    from glob('{{ var("landing") | replace("'", "''") }}/{{ source }}/*.jsonl.gz')
    {% if not loop.last %}union all{% endif %}
    {% endfor %}
),

retrieved as (
    select
        'krs' as source,
        file_stem,
        max(try_cast({{ field('retrieved_on') }} as date)) as retrieved_on
    from ({{ landing('krs') }})
    group by file_stem
)

select
    source,
    file_stem,
    coalesce(
        try_cast(nullif(regexp_extract(file_stem, '\d{4}-\d{2}-\d{2}'), '') as date),
        retrieved_on
    ) as day
from listed
left join retrieved using (source, file_stem)
