-- Records of the pipeline, one JSON document per file in a directory per source. A directory
-- without any must not stop the build: reading no file is an error.
{% macro records(directory, columns) %}
    {% set pattern = var(directory) | replace("'", "''") ~ "/*/*.json" %}
    {% if execute and not run_query("select count(*) from glob('" ~ pattern ~ "')").rows[0][0] %}
    select
        {% for name, type in columns.items() -%}
        null::{{ type }} as "{{ name }}"{% if not loop.last %},{% endif %}
        {% endfor %}
    where false
    {% else %}
    select *
    from read_json(
        '{{ pattern }}',
        columns = {
            {%- for name, type in columns.items() %}
            '{{ name }}': '{{ type }}'{% if not loop.last %},{% endif %}
            {%- endfor %}
        }
    )
    {% endif %}
{% endmacro %}
