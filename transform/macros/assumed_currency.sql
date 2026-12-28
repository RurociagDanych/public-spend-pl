-- BZP results published until 2021-06-11 mostly give the amount without a currency. Such an amount
-- is taken as PLN.
-- The notices listed here stay without a currency: the original states its estimate in another one,
-- or, in the last, an amount 1,960 times that estimate.
{% macro lacks_only_currency(notice_number, published_on, value, currency) %}
    coalesce(
        {{ value }} is not null
        and {{ currency }} is null
        and {{ published_on }} between date '2021-01-01' and date '2021-06-11'
        and coalesce({{ notice_number }}, '') not in (
            '2021/BZP 00014144/01',
            '2021/BZP 00019098/01',
            '2021/BZP 00022464/01',
            '2021/BZP 00027824/01',
            '2021/BZP 00032294/01',
            '2021/BZP 00035667/01',
            '2021/BZP 00036205/01',
            '2021/BZP 00043349/01',
            '2021/BZP 00048531/01',
            '2021/BZP 00058196/01',
            '2021/BZP 00059486/01',
            '2021/BZP 00064183/01',
            '2021/BZP 00078925/01',
            '2021/BZP 00080492/01',
            '2021/BZP 00036328/01'
        ),
        false
    )
{%- endmacro %}
