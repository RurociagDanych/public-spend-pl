-- Quality per source and month of the landing files. Counts come from the partition manifests
-- (as in a run manifest, a file without a source count is only counted as such, so a month of
-- such files has no counts), record shares
-- from the marts, the month check from the backfill. Months without a file have a row too.
with files as (
    select source, file_stem, day, date_trunc('month', day)::date as month
    from {{ ref('int_landed_file') }}
),

manifests as (
    {{ records('manifests', {
        'source_name': 'varchar', 'partition': 'varchar', 'source': 'bigint', 'parsed': 'bigint',
        'kept': 'bigint', 'masked': 'bigint', 'errors': 'bigint', 'reconciles': 'boolean',
        'filter_version': 'integer', 'dropped': 'json'
    }) }}
),

counts as (
    select
        files.source,
        files.month,
        count(*) as files,
        count(distinct files.day) as days,
        count(*) filter (manifests.source is null) as uncounted_files,
        count(*) filter (manifests.source is not null and not reconciles) as unreconciled_files,
        count(*) filter (
            manifests.filter_version is null
            or manifests.filter_version < {{ var('filter_version') }}
        ) as older_filter_files,
        {% for name, column in [('listed', 'manifests.source'), ('parsed', 'parsed'),
            ('kept', 'kept'), ('masked', 'masked'), ('errors', 'errors')] %}
        sum({{ column }}) filter (manifests.source is not null) as {{ name }},
        {% endfor %}
        {% for name, reason in [('malformed', 'malformed'), ('pesel', 'pesel'),
            ('mixed', 'mixed_or_consortium'), ('no_legal_form', 'no_legal_form')] %}
        case when count(manifests.source) > 0 then coalesce(sum(
            try_cast(json_extract_string(dropped, '$.{{ reason }}') as bigint)
        ) filter (manifests.source is not null), 0) end as dropped_{{ name }}
        {%- if not loop.last %},{% endif %}
        {% endfor %},
        -- Reasons of older rules, such as those from before masking.
        case when count(manifests.source) > 0 then coalesce(sum(list_sum([
            try_cast(json_extract_string(dropped, '$.' || reason) as bigint)
            for reason in json_keys(dropped)
            if reason not in ('malformed', 'pesel', 'mixed_or_consortium', 'no_legal_form')
        ])) filter (manifests.source is not null), 0) end as dropped_other
    from files
    left join manifests
        on manifests.source_name = files.source and manifests."partition" = files.file_stem
    group by files.source, files.month
),

-- Map published awards and grants back to their landing file stem via notice or dataset id.
notice_files as (
    select
        'ted' as source,
        publication_number as notice_number,
        min(split_part(row_id, ':', 1)) as file_stem
    from {{ ref('stg_ted_award') }}
    where not superseded and publication_number is not null
    group by publication_number
    union all
    select
        'bzp',
        notice_number,
        max(split_part(row_id, ':', 1))
    from {{ ref('stg_bzp_award') }}
    where not superseded and notice_number is not null
    group by notice_number
),

dataset_files as (
    select distinct
        split_part(row_id, '-', 1) as dataset_id,
        split_part(row_id, ':', 1) as file_stem
    from {{ ref('stg_eu_funds_project') }}
),

rows as (
    select
        award.source,
        coalesce(notice_files.file_stem, strftime(award.published_on, '%Y-%m-%d')) as file_stem,
        award.value,
        award.winner_name as party,
        award.cpv,
        award.concluded_on as day_of_contract,
        award.winner_krs as krs,
        award.value_status
    from {{ ref('award') }} as award
    left join notice_files using (source, notice_number)
    union all
    select
        'eu_funds',
        dataset_files.file_stem,
        "grant".value,
        "grant".beneficiary_name,
        null,
        "grant".started_on,
        "grant".beneficiary_krs,
        "grant".value_status
    from {{ ref('grant') }} as "grant"
    inner join dataset_files on split_part("grant".grant_id, ':', 2) = dataset_files.dataset_id
),

shares as (
    select
        source,
        month,
        count(*) as records,
        count(*) filter (value is null) / count(*) as value_empty_share,
        count(*) filter (party is null) / count(*) as party_empty_share,
        case when source <> 'eu_funds' then count(*) filter (cpv is null) / count(*) end
            as cpv_empty_share,
        count(*) filter (day_of_contract is null) / count(*) as date_empty_share,
        count(krs) / count(*) as linked_share,
        count(*) filter (value_status = 'out_of_range') as out_of_range
    from rows
    inner join files using (source, file_stem)
    group by source, month
),

month_checks as (
    select
        source_name as source,
        try_cast(month || '-01' as date) as month,
        case
            when status = 'held' then 'held'
            when len(problems) > 0 then 'accepted'
            else 'passed'
        end as month_check,
        nullif(array_to_string(problems, '; '), '') as problems
    from (
        {{ records('month_checks', {
            'source_name': 'varchar', 'month': 'varchar', 'status': 'varchar',
            'problems': 'varchar[]'
        }) }}
    )
),

-- TED and BZP are loaded over one range of days, so a day or month that only one of them lacks
-- counts as missing there.
daily_range as (
    select min(day) as first_day, max(day) as last_day
    from files
    where source in ('ted', 'bzp')
),

starts as (
    select source, month from files
    union all
    select source, month from month_checks
    union all
    select dated.source, shared.month
    from (values ('ted'), ('bzp')) as dated (source)
    cross join (
        select least(
            (select date_trunc('month', first_day)::date from daily_range),
            (select min(month) from month_checks)
        ) as month
    ) as shared
    where shared.month is not null
),

spans as (
    select
        source,
        min(month) as first_month,
        (select max(month) from starts) as last_month
    from starts
    group by source
),

months as (
    select
        source,
        unnest(generate_series(first_month, last_month, interval 1 month))::date as month
    from spans
)

select
    months.source,
    months.month,
    month_checks.month_check,
    month_checks.problems,
    coalesce(counts.files, 0) as files,
    -- Null for a month outside the loaded range: nothing was due there.
    case
        when months.source in ('ted', 'bzp')
            and months.month <= daily_range.last_day
            and last_day(months.month) >= daily_range.first_day
            then date_diff(
                'day',
                greatest(months.month, daily_range.first_day),
                least(last_day(months.month), daily_range.last_day)
            ) + 1 - coalesce(counts.days, 0)
    end as missing_days,
    counts.listed,
    counts.parsed,
    counts.kept,
    counts.masked,
    counts.dropped_malformed,
    counts.dropped_pesel,
    counts.dropped_mixed,
    counts.dropped_no_legal_form,
    counts.dropped_other,
    counts.errors,
    counts.uncounted_files,
    counts.unreconciled_files,
    counts.older_filter_files,
    shares.records,
    shares.value_empty_share,
    shares.party_empty_share,
    shares.cpv_empty_share,
    shares.date_empty_share,
    shares.linked_share,
    shares.out_of_range
from months
cross join daily_range
left join counts using (source, month)
left join shares using (source, month)
left join month_checks using (source, month)
