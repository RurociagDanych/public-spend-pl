-- The day of the newest contract notice, null without any.
{% macro last_notice_on() %}(select max(announced_on) from {{ ref('int_bzp_notice') }}){% endmacro %}

-- The newest base year of a forecast. In December, when 31 more days reach the next year, that is
-- the current year: the forecast is then for the next one.
{% macro last_base_year() %}(year({{ last_notice_on() }} + 31) - 1){% endmacro %}
