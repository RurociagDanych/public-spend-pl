-- The marker of a masked person, public_spend.privacy.MASKED; a test keeps the two equal.
{% macro is_masked(name) %}({{ name }} = '[masked]'){% endmacro %}

-- One spelling per name: lower case, no quotes, dots or commas, and each legal form as one word.
-- Diacritics stay: dropping them would join different names.
{% macro canonical_name(value) %}
    {#- Longer forms first: "spółka komandytowo-akcyjna" holds "spółka" and "akcyjna". -#}
    {%- set forms = [
        ('spółka +komandytowo[- ]+akcyjna|sp +k +a|s +k +a|ska', 'ska'),
        ('prosta +spółka +akcyjna|p +s +a|psa', 'psa'),
        ('spółka +komandytowa|sp +komandytowa|sp +k|spk', 'spk'),
        ('spółka +jawna|sp +jawna|sp +j|spj', 'spj'),
        (
            'spółka +z +ograniczoną +odpowiedzialnością|(spółka|sp) +z +o +o'
            ~ '|(spółka|sp) +z +oo|sp +zoo|sp +zo +o|spzoo',
            'spzoo'
        ),
        ('spółka +akcyjna|s +a|sa', 'sa'),
    ] -%}
    {%- set text = "lower(" ~ value ~ ")" -%}
    {%- set text = "regexp_replace(" ~ text ~ ", '[\"''„”“«»’`.,]', ' ', 'g')" -%}
    {%- set text = "regexp_replace(" ~ text ~ ", ' *[-‐‑‒–—−] *', '-', 'g')" -%}
    {#- Doubled spaces let two neighbouring words each match with their own space. A namespace,
        because a plain set inside a loop is lost after it. -#}
    {%- set ns = namespace(text="' ' || replace(" ~ text ~ ", ' ', '  ') || ' '") -%}
    {%- for spellings, form in forms -%}
        {%- set ns.text = "regexp_replace(" ~ ns.text ~ ", ' (" ~ spellings ~ ") ', ' " ~ form ~ " ', 'g')" -%}
    {%- endfor -%}
    {%- set text = "trim(regexp_replace(" ~ ns.text ~ ", ' +', ' ', 'g'))" -%}
    regexp_replace(
        {{ text }},
        '( w (likwidacji|upadłości( likwidacyjnej)?|restrukturyzacji))+$', ''
    )
{%- endmacro %}

-- The legal form written at the end of a canonical name.
{% macro closing_form(canonical) %}
    nullif(regexp_extract({{ canonical }}, ' (spzoo|sa|psa|spj|spk|ska|se)$', 1), '')
{%- endmacro %}
