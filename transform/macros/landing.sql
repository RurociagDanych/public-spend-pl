-- Rows of the landing files of one source, with the file and line they came from.
{% macro landing(source) %}
    {% set pattern = var("landing") | replace("'", "''") ~ "/" ~ source ~ "/*.jsonl.gz" %}
    {#- A source that was never fetched must not stop the others: reading no file is an error. #}
    {% if execute and not run_query("select count(*) from glob('" ~ pattern ~ "')").rows[0][0] %}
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
        row_number() over (partition by filename) as line,
        json_extract_string(json, '$.kind') as kind,
        json_extract(json, '$.fields') as fields,
        try_cast(json_extract_string(json, '$.count') as bigint) as drop_count
    from read_ndjson_objects('{{ pattern }}', filename = true)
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
