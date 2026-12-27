-- Rows of the landing files of one source, with their file and a number within it. The number
-- follows the content, not the file position: a parallel read gives no stable position, and ids
-- made of it must be the same on every build. Equal rows are interchangeable.
{% macro landing(name) %}
    {#- The quoted path of the files, see models/staging/sources.yml. #}
    {% set files = source("landing", name) %}
    {#- A source that was never fetched must not stop the others: reading no file is an error. #}
    {% if execute and not run_query("select count(*) from glob(" ~ files ~ ")").rows[0][0] %}
    select
        null::varchar as file_stem,
        null::bigint as line,
        null::varchar as kind,
        null::json as fields,
        null::bigint as drop_count
    where false
    {% else %}
    select
        -- The stem must lose both suffixes: EU Funds reads its resource id from the end of it.
        regexp_replace(parse_filename(filename, false, 'system'), '\.jsonl\.gz$', '') as file_stem,
        row_number() over (partition by filename order by json::varchar) as line,
        json_extract_string(json, '$.kind') as kind,
        json_extract(json, '$.fields') as fields,
        try_cast(json_extract_string(json, '$.count') as bigint) as drop_count
    from read_ndjson_objects({{ files }}, filename = true)
    {% endif %}
{% endmacro %}

{% macro field(name) %}json_extract_string(fields, '$.{{ name }}'){% endmacro %}

{% macro amount(name) %}try_cast({{ field(name) }} as decimal(20, 4)){% endmacro %}

{% macro party(role) %}
    {{ field(role ~ '_name') }} as {{ role }}_name,
    {{ identifier(field(role ~ '_nip')) }} as {{ role }}_nip,
    {{ identifier(field(role ~ '_regon')) }} as {{ role }}_regon,
    {{ field(role ~ '_country') }} as {{ role }}_country
{%- endmacro %}
