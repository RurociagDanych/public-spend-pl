-- A result names its contract notice with or without the "/01" version: the key leaves it out.
{% macro notice_key(number) %}left({{ number }}, 17){% endmacro %}

-- Awarded lots with a known number of offers. Zero offers on an awarded lot is a source error.
{% macro offer_lots() %}count(*) filter (outcome = 'awarded' and offers >= 1){% endmacro %}

{% macro single_offer_lots() %}count(*) filter (outcome = 'awarded' and offers = 1){% endmacro %}

-- Results after this day are in the window. It ends at the newest result, not today, so a late
-- load does not shorten it. Null without any result, which selects nothing.
{% macro outcomes_after() %}
    (
        select max(published_on) - interval {{ var('outcome_months') }} month
        from {{ ref('stg_bzp_lot_outcome') }}
    )
{%- endmacro %}
