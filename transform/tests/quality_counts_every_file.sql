-- Every landing file has its manifest entry and is counted in one month of the quality mart.
with landed as (
    select source, count(*) as files from {{ ref('int_landed_file') }} group by source
),

counted as (
    select source, sum(files) as files, sum(files - uncounted_files) as with_entry
    from {{ ref('quality') }}
    group by source
),

manifests as (
    {{ records('manifests', {'source_name': 'varchar', 'partition': 'varchar'}) }}
)

select source from landed
left join counted using (source)
where landed.files is distinct from counted.files
union all
select source from {{ ref('int_landed_file') }} as f
anti join manifests as m on m.source_name = f.source and m."partition" = f.file_stem
