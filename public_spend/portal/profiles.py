"""The company page and the buyer page."""

from __future__ import annotations

from collections import Counter
from datetime import date
from urllib.parse import quote

from public_spend.portal import layout, outcomes, purchases, records, returns, text, unconfirmed
from public_spend.portal.cpv import cpv_name
from public_spend.portal.data import Reader
from public_spend.portal.html import Html, join, tag
from public_spend.privacy import MASKED

# The lots of a notice stand together in their order; the identifier makes the order total.
_ORDER = (
    " order by published_on desc, source, coalesce(notice_number, award_id), "
    "lot_number nulls last, award_id"
)


def _awards(reader: Reader, column: str, value: str, limit: int, offset: int = 0) -> list[dict]:
    """One page of the awards where ``column`` is ``value``, newest first, with their names."""
    # The page is cut before the joins: joining every row of a large company takes too long.
    return reader.rows(
        "select a.*, b.name as buyer_name, c.name as company_name "
        f"from (select * from award where {column} = ?{_ORDER} limit ? offset ?) as a "
        f"join buyer as b using (buyer_id) left join company as c on c.krs = a.winner_krs{_ORDER}",
        value,
        limit,
        offset,
    )


def _purchases(reader: Reader, buyer_id: str, limit: int, offset: int) -> list[dict]:
    """One page of the awards of a buyer, newest first, without a column on the contractor."""
    return reader.rows(
        "select source, notice_number, lot_number, cpv, published_on, joint_bid, value, currency, "
        "value_repaired, currency_assumed, value_status "
        f"from award where buyer_id = ?{_ORDER} limit ? offset ?",
        buyer_id,
        limit,
        offset,
    )


def _title(name: str) -> Html:
    # Register names are long and often in capitals.
    return tag("h1", name, class_="long" if len(name) > 40 else None)


def _uncounted(totals: list[dict]) -> Html | None:
    """A sentence for each source with rows but nothing to add up, instead of a zero."""
    counted = {row["source"] for row in totals if row["counted"]}
    lines = []
    for source in dict.fromkeys(r["source"] for r in totals if r["source"] not in counted):
        rows = [r for r in totals if r["source"] == source]
        records_count = sum(r["records"] for r in rows)
        joint = sum(r.get("joint", 0) for r in rows)
        over = sum(r.get("over_limit", 0) for r in rows)
        line = f"{text.SOURCES[source]}: brak kwoty do sumy. Zamówienia: {records_count}"
        line += f", w tym z ofert wspólnych: {joint}" if joint else ""
        lines.append(line + (f", w tym powyżej limitu: {over}." if over else "."))
    return tag("div", [tag("p", line) for line in lines], class_="empty") if lines else None


def _facts(pairs: list[tuple[str, object]]) -> Html:
    return tag(
        "dl",
        [
            # A legal form in capitals does not fit half a phone screen.
            tag("div", tag("dt", key), tag("dd", value), class_=len(value) > 24 and "wide")
            for key, value in pairs
            if value
        ],
        class_="register",
    )


def _buyer_link(row: dict) -> object:
    if row["buyer_name"] == MASKED:
        return text.MASKED_NAME
    href = f"/zamawiajacy/{quote(row['buyer_id'], safe=':')}"
    return tag("a", row["buyer_name"], href=href)


def _winner(row: dict) -> object:
    if row["winner_krs"]:
        return tag("a", row["winner_name"], href=f"/firmy/{row['winner_krs']}")
    return text.party(row["winner_name"], "wykonawca bez nazwy")


def company(reader: Reader, krs: str, parameters: dict) -> Html | None:
    """The body of ``/firmy/<krs>``, or None when there is no such company."""
    found = reader.one("select * from company where krs = ?", krs)
    if found is None:
        return None
    register = _facts(
        [
            ("KRS", found["krs"]),
            ("NIP", found["nip"]),
            ("REGON", found["regon"]),
            ("Forma prawna", found["legal_form"]),
            ("W rejestrze od", found["registered_on"] and text.day(found["registered_on"])),
            ("Miejscowość", found["locality"]),
            ("Województwo", found["voivodeship"]),
            ("Główne PKD", found["pkd_main"]),
            ("Stan", text.COMPANY_STATUS.get(found["status"], found["status"])),
        ]
    )
    return join(
        tag("p", "Spółka z KRS", class_="kicker"),
        _title(found["name"]),
        register,
        tag(
            "p",
            "Stan z chwili pobrania. Sprawdź w ",
            tag(
                "a",
                "wyszukiwarce KRS",
                href="https://wyszukiwarka-krs.ms.gov.pl/",
                rel="noreferrer",
            ),
            ".",
        ),
        # Sections with content first; what is missing takes one box each after them.
        sorted(
            [
                _company_awards(reader, krs, parameters),
                _company_grants(reader, krs, parameters),
            ],
            key=lambda block: block.startswith("<div"),
        ),
        _probable(reader, krs),
    )


def _company_awards(reader: Reader, krs: str, parameters: dict) -> Html:
    totals = reader.rows(
        "select source, currency, count(*) as records, "
        "sum(summable_company_value) as value, count(summable_company_value) as counted, "
        "count(*) filter (joint_bid) as joint "
        "from award where winner_krs = ? group by all order by source desc, currency",
        krs,
    )
    count = sum(row["records"] for row in totals)
    if not count:
        return layout.empty(
            "Zamówienia publiczne: brak zamówień powiązanych numerem NIP lub REGON.",
            "To nie dowodzi, że spółka ich nie ma: dane obejmują ograniczony okres, "
            "a część ogłoszeń nie podaje numerów.",
        )
    figures = [
        layout.total(
            row["source"],
            text.short_money(row["value"], row["currency"]),
            text.in_sum(row["counted"], row["records"]),
            row["joint"] and f"Obok sumy, zamówienia z ofert wspólnych: {row['joint']}",
        )
        for row in totals
        if row["counted"]
    ]
    current, limit, offset = layout.page_slice(parameters["u"], count)
    rows = _awards(reader, "winner_krs", krs, limit, offset)
    return tag(
        "section",
        tag("h2", "Zamówienia publiczne", id="u"),
        figures and tag("div", figures, class_="totals"),
        _uncounted(totals),
        layout.sum_notes(),
        records.listing([records.award(r, _buyer_link(r), company=True) for r in rows]),
        layout.pages(f"/firmy/{krs}", parameters, "u", current, count),
    )


def _company_grants(reader: Reader, krs: str, parameters: dict) -> Html:
    totals = reader.rows(
        "select currency, count(*) as records, sum(summable_value) as value, "
        "sum(summable_eu_amount) as eu, count(summable_value) as counted "
        'from "grant" where beneficiary_krs = ? group by currency order by currency',
        krs,
    )
    count = sum(row["records"] for row in totals)
    if not count:
        return layout.empty(
            "Fundusze Europejskie: nie wiadomo, czy ta spółka ma projekty UE.",
            "Listy projektów nie podają NIP, więc nie da się tego ustalić.",
        )
    figures = [
        layout.total(
            "eu_funds",
            text.short_money(row["value"], row["currency"]),
            f"w tym z UE: {text.short_money(row['eu'], row['currency'])}",
            text.in_sum(row["counted"], row["records"], "projektu", "projektów"),
        )
        for row in totals
        if row["counted"]
    ]
    current, limit, offset = layout.page_slice(parameters["d"], count)
    rows = reader.rows(
        'select * from "grant" where beneficiary_krs = ? '
        "order by started_on desc nulls last, grant_id limit ? offset ?",
        krs,
        limit,
        offset,
    )
    return tag(
        "section",
        tag("h2", "Projekty z Funduszy Europejskich", id="d"),
        figures
        and tag("div", figures, class_="totals")
        or tag("p", "Żaden projekt nie ma kwoty, którą można zsumować.", class_="detail"),
        layout.notes(text.GRANT_LIMIT_NOTE),
        records.listing([records.grant(row) for row in rows]),
        layout.pages(f"/firmy/{krs}", parameters, "d", current, count),
    )


def _probable(reader: Reader, krs: str) -> Html | None:
    """Links by name, present in the file only when the marts switch publishes them."""
    awards = _awards(reader, "winner_probable_krs", krs, layout.PAGE_SIZE)
    grants = reader.rows(
        'select * from "grant" where beneficiary_probable_krs = ? '
        "order by started_on desc nulls last, grant_id limit ?",
        krs,
        layout.PAGE_SIZE,
    )
    if not awards and not grants:
        return None
    return tag(
        "section",
        tag("h2", "Prawdopodobne powiązania (tylko po nazwie)"),
        tag(
            "p",
            "Niepotwierdzone numerem i niewliczane do żadnej sumy. Mogą dotyczyć innego "
            f"podmiotu. Pokazujemy najwyżej {layout.PAGE_SIZE} najnowszych z każdej listy.",
            class_="warning",
        ),
        records.listing(
            [records.award(r, _buyer_link(r), company=True, probable=True) for r in awards]
            + [records.grant(r, probable=True) for r in grants]
        ),
    )


def _no_outlook(reader: Reader, buyer_id: str) -> Html | None:
    """Why the page has no sections on returns and yearly purchases, None when it has them."""
    # Both are known by NIP only.
    if not buyer_id.startswith("nip:"):
        return tag(
            "p",
            "Ogłoszenia nie podają numeru NIP tego zamawiającego, więc nie da się sprawdzić, "
            "czy jego nieudane przetargi wracają ani kiedy zwykle kupuje.",
            class_="empty",
        )
    tables = ("buyer_return", "open_return", "purchase_calendar")
    if not any(reader.one(f"select 1 from {name} where buyer_id = ?", buyer_id) for name in tables):
        return tag(
            "p",
            "Dane krajowe (BZP) nie wystarczają, żeby pokazać, czy nieudane przetargi tego "
            "zamawiającego wracają ani kiedy zwykle kupuje, co nie znaczy, że takich przetargów "
            "lub zakupów nie było.",
            class_="empty",
        )
    return None


def _contents(outlook: bool) -> Html:
    """Links to the sections of the buyer page, those on returns and purchases with ``outlook``."""
    # Shorter than the headings: all four have to fit two lines of a phone.
    links = [
        (outcomes.ANCHOR, "Wyniki przetargów"),
        outlook and (returns.ANCHOR, "Co może wrócić"),
        outlook and (purchases.ANCHOR, "Stałe zakupy"),
        ("u", "Zamówienia"),
    ]
    items = [tag("li", tag("a", link[1], href=f"#{link[0]}")) for link in links if link]
    return tag("nav", tag("ul", items), aria_label="Na tej stronie")


def _orders(count: int) -> str:
    noun = text.plural(count, "zamówienie", "zamówienia", "zamówień")
    return f"{text.number(count)} {noun}"


def _card(row: dict) -> Html:
    """The sum of a buyer in one source and currency."""
    counted, over = row["counted"], row["over_limit"]
    if counted == row["records"]:
        # "282 z 282" would read as the whole list, which can hold rows that are in no card.
        in_sum = f"W sumie: {_orders(counted)}"
    else:
        in_sum = text.in_sum(counted, row["records"])
    noun = "zamówienia" if over == 1 else "zamówień"
    return layout.total(
        row["source"],
        text.short_money(row["value"], row["currency"]),
        over and f"bez {text.number(over)} {noun} powyżej limitu",
        unconfirmed.link(row["unconfirmed"], row["currency"]),
        in_sum,
        f"Ogłoszenia: {text.day(row['first'])} - {text.day(row['last'])}",
    )


def _unconfirmed_only(totals: list[dict]) -> list[Html]:
    """The amounts that wait in a source and currency without a card."""
    return [
        tag(
            "p",
            f"{text.SOURCES[row['source']]}. ",
            unconfirmed.link(row["unconfirmed"], row["currency"]),
        )
        for row in totals
        if not row["counted"] and row["unconfirmed"] is not None
    ]


def _same_name(reader: Reader, found: dict) -> Html | None:
    """Links to the largest other entries under the very same name, whatever number they have."""
    rows = reader.rows(
        "select b.* from buyer_name as own join buyer_name as same using (folded) "
        "join buyer as b on b.buyer_id = same.buyer_id "
        "where own.buyer_id = ? and b.buyer_id <> own.buyer_id and b.name <> ? "
        "order by b.awards desc, b.buyer_id limit 3",
        found["buyer_id"],
        MASKED,
    )
    if not rows:
        return None
    links = []
    for row in rows:
        if row["nip"]:
            number = f"NIP {row['nip']}"
        else:
            number = f"REGON {row['regon']}" if row["regon"] else "bez numeru"
        facts = [row["name"], text.seat(row["locality"], row["voivodeship"]), number]
        href = f"/zamawiajacy/{quote(row['buyer_id'], safe=':')}"
        links += [
            "; " if links else "",
            tag("a", ", ".join(filter(None, facts)), href=href),
            f" ({_orders(row['awards'])})",
        ]
    return tag("p", "Ten sam zapis nazwy ma też: ", links, ". To nie musi być ten sam urząd.")


def _left_out(reader: Reader, buyer_id: str, count: int) -> Html | None:
    """How many of the ``count`` rows of a buyer are in no sum, by reason; None without any."""
    rows = reader.rows(
        "select value_status, value from award where buyer_id = ? and summable_value is null",
        buyer_id,
    )
    if not rows:
        return None
    reasons = "; ".join(
        f"{text.VALUE_STATUS[status].removesuffix(', poza sumą')}: {text.number(number)}"
        for status, number in Counter(map(text.value_status, rows)).most_common()
    )
    return tag(
        "p",
        f"Zamówienia na liście: {text.number(count)}. "
        f"W sumach: {text.number(count - len(rows))}. "
        f"Poza sumami: {text.number(len(rows))} ({reasons}).",
    )


def buyer(
    reader: Reader, buyer_id: str, parameters: dict, today: date, contractors: bool
) -> Html | None:
    """The body of ``/zamawiajacy/<id>``, or None when there is no such buyer."""
    found = reader.one("select * from buyer where buyer_id = ?", buyer_id)
    if found is None:
        return None
    outcome = reader.one("select * from buyer_outcome where buyer_id = ?", buyer_id)
    totals = reader.rows(
        "select source, currency, count(*) as records, sum(summable_value) as value, "
        "count(summable_value) as counted, "
        "count(*) filter (value_status = 'out_of_range') as over_limit, "
        "sum(value) filter (value_status = 'unconfirmed') as unconfirmed, "
        "min(published_on) filter (summable_value is not null) as first, "
        "max(published_on) filter (summable_value is not null) as last "
        "from award where buyer_id = ? "
        "group by all order by source desc, currency",
        buyer_id,
    )
    count = sum(row["records"] for row in totals)
    figures = [_card(row) for row in totals if row["counted"]]
    current, limit, offset = layout.page_slice(parameters["u"], count)
    if contractors:
        rows = _awards(reader, "buyer_id", buyer_id, limit, offset)
        items = [records.award(row, _winner(row), company=False) for row in rows]
        masked = reader.rows(
            f"select {layout.MASKED_SUMS} from award "
            "where winner_name = ? and buyer_id = ? group by all order by all",
            MASKED,
            buyer_id,
        )
        note = None
    else:
        items = [
            records.award(row, cpv_name(row["cpv"]) or "Przedmiot nieznany", company=False)
            for row in _purchases(reader, buyer_id, limit, offset)
        ]
        masked = []
        note = f"{text.CONTRACTORS_LEFT_OUT} "
    no_outlook = _no_outlook(reader, buyer_id)
    seat = text.seat(found["locality"], found["voivodeship"])
    unknown = not (seat or found["nip"] or found["regon"])
    return join(
        tag("p", "Zamawiający", class_="kicker"),
        _title(found["name"]),
        _facts(
            [
                ("Siedziba i numer", unknown and "Ogłoszenia nie podają numeru ani siedziby."),
                ("Siedziba", seat),
                ("NIP", found["nip"]),
                ("REGON", found["regon"]),
                (
                    "Spółka w KRS",
                    contractors
                    and found["krs"]
                    and tag("a", found["krs"], href=f"/firmy/{found['krs']}"),
                ),
                *outcomes.facts(outcome),
            ]
        ),
        _contents(outlook=no_outlook is None),
        _same_name(reader, found),
        outcomes.section(reader, outcome),
        no_outlook
        or [
            returns.section(reader, buyer_id, parameters, today),
            purchases.section(reader, buyer_id, today),
        ],
        tag(
            "section",
            tag("h2", "Udzielone zamówienia", id="u"),
            figures and tag("div", figures, class_="totals"),
            _uncounted(totals),
            _unconfirmed_only(totals),
            _left_out(reader, buyer_id, count),
            layout.masked_group(masked),
            layout.sum_notes(),
            tag(
                "p",
                f"{text.ENTRY_NOTE} ",
                note,
                layout.method_link("slowniczek"),
                class_="detail",
            ),
            records.listing(items)
            if items
            else layout.empty("Brak zamówień w tym wydaniu danych."),
            layout.pages(
                f"/zamawiajacy/{quote(buyer_id, safe=':')}", parameters, "u", current, count
            ),
        ),
    )
