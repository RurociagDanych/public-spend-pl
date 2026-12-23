-- Every listed landing file is counted in one month of the quality mart.
with landed as (
    select source, count(*) as files from {{ ref('int_landed_file') }} group by source
),

counted as (
    select source, sum(files) as files
    from {{ ref('quality') }}
    group by source
)

select source from landed
left join counted using (source)
where landed.files is distinct from counted.files
