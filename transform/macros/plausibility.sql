-- The plausibility rule: a single amount above the cap of its currency, or below zero, is taken
-- for a source error. It stays in the row, flagged, and is left out of every total.
{% macro implausible(value, currency) %}
    ({{ value }} < 0 or {{ value }} > case
        when {{ currency }} = 'PLN' then {{ var('plausible_max_pln') }}
        else {{ var('plausible_max_other') }}
    end)
{%- endmacro %}
