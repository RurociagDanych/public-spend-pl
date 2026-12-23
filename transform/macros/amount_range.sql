-- A single amount below zero or above the limit of its record and currency enters no total. Above
-- the limit source errors outweigh real contracts, and the sources give no way to tell them apart.
{% macro out_of_range(record, value, currency) %}
    ({{ value }} < 0 or {{ value }} > case
        when {{ currency }} = 'PLN' then {{ var(record ~ '_max_pln') }}
        else {{ var(record ~ '_max_other') }}
    end)
{%- endmacro %}
