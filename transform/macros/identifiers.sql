-- Checksums were applied before landing. One repeated digit passes them and names nobody, and a
-- 14 digit REGON ending in five zeros is the 9 digit one padded.
{% macro identifier(value) %}
    case
        when regexp_full_match({{ value }}, '0+|1+|2+|3+|4+|5+|6+|7+|8+|9+') then null
        when length({{ value }}) = 14 and {{ value }} like '%00000' then left({{ value }}, 9)
        else {{ value }}
    end
{%- endmacro %}
