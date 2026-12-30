# Data model

> Purpose: the published tables, the links between them and what enters a total.
> Audience: reviewers and users of the published data.
> Last reviewed: 2026-12-29

- [Flow](#flow)
- [Privacy rules](#privacy-rules)
- [Remaining risk](#remaining-risk)
- [Published tables](#published-tables)
- [Coverage since 2021](#coverage-since-2021)
- [Rules for totals](#rules-for-totals)
- [Seat of a buyer](#seat-of-a-buyer)
- [Buyer outcomes](#buyer-outcomes)
- [Returns of failed procedures](#returns-of-failed-procedures)
- [Open tenders](#open-tenders)
- [Yearly purchases](#yearly-purchases)
- [Links to companies](#links-to-companies)

## Flow

Each source lands filtered rows as gzipped JSON lines, one file per day (TED, BZP, KRS bulletins),
number range (KRS full run) or published list (EU Funds). dbt reads them into DuckDB: `stg_*`
models, then `party_link`, then the marts. `public_spend.duckdb` holds every model and is internal;
`portal.duckdb` holds only the tables below.

```mermaid
erDiagram
    company |o--o{ award : "winner_krs"
    company |o--o{ grant : "beneficiary_krs"
    company |o--o| buyer : "krs"
    buyer ||--o{ award : "buyer_id"
    buyer ||--o| buyer_outcome : "buyer_id"
    buyer ||--o| buyer_return : "buyer_id"
    buyer ||--o{ open_return : "buyer_id"
    buyer |o--o{ open_tender : "buyer_id"
    buyer ||--o{ purchase_calendar : "buyer_id"
```

`monthly_summary`, `source_status`, `quality`, `outcome_coverage`, `return_rate` and
`calendar_accuracy` are aggregates without keys into these.

## Privacy rules

The principle: mask what the GDPR protects, the data of identifiable natural persons, which includes
sole traders and civil partnerships. Data of legal entities, organisational units and public bodies
is not personal data. This is the project's reading, not legal advice.

| Party | Stored |
|---|---|
| Shown to be a legal entity or public body: the NIP or REGON of a company loaded from KRS, the legal form in its name, the public body class that TED or BZP gives for a buyer, a name that opens like an institution ("Gmina ..."), or a foundation, association or cooperative by name ("Fundacja ...", "Stowarzyszenie ...", "Spółdzielnia ...") | everything, even with a surname in the name |
| Named with a first name and surname, in either order, inflected or as an initial; flagged as a natural person by TED; holding a PESEL; or described as a sole trader ("prowadząca działalność") | `[masked]` in place of the name, nothing else |
| Anything else, such as a trade name or a civil partnership without a person's name | the name and country, no NIP, REGON, locality or voivodeship |

- A foundation, association or cooperative is a legal person: with its Polish word in the name it is
  stored in full, NIP and REGON included, even when named after a person. Where the word neither opens the name
  nor follows adjectives, no person may be named anywhere in it. A person named before that
  word, a second party, a civil partnership or sole trader wording still counts against it.
- An institution may carry a patron: "Szkoła im. Jana ..." is no person. The inflected form counts as
  a patron after "im." or in the name of a proven institution, and as a person everywhere else.
- When it is unclear whether words are a person's name, the party is masked. For a party that nothing
  proves to be an entity this covers a first name with any possible surname elsewhere in the name,
  initials on either side of a surname, and names in another alphabet.
  A word with the ending of a surname alone, with no first name or initial beside it, masks nothing.
- The same party is searched again for a first name written wrongly. Words glued together are split
  where a capital follows a small letter ("UsługiJan Testowy"). A word with one letter too many, left
  out or swapped with the next one ("Barabara", "Andzej", "Piort") counts as a first name directly
  beside a word with a typical surname ending. "Polska" and other country words, "Lider",
  "Konsorcjum", "Inżynierska" and "Multimedia" are no surnames here. This search changes nothing for
  a proven entity or a buyer whose name opens like an institution. In a name that holds a Polish
  legal form anywhere, or "jawna", "komandytowa" or "wspólnicy", an extra letter counts only when it
  is a doubled one.
- A general or limited partnership that lists its partners before or after its legal form is one
  entity and is stored in full.
- Contact data, addresses and long numbers inside a name are cut off with all that follows them.
- The title of a BZP contract notice is the only free text that is stored. It is left empty when the
  search for a first name and surname finds a person in it, inflected or not, or when it holds an
  e-mail address, a phone number or a PESEL, or is longer than 300 characters. A patron after "im." is
  no person here either. The wider searches for unproven parties are not used on titles.
  Of 114,666 titles of 2026 the exceptions below cut the hidden ones from 6,429 (5.6%) to about
  3,040 (2.7%).
- Four exceptions hold for titles only; a person elsewhere in the same title still hides it:
  - "m." is a place, not an initial, directly after w, we, z, ze, do, od, na, przez, dla, "k.",
    terenie, granicy, granicach, obrębie or "gm. X,". A capital "M." is one only after w, we,
    terenie, granicy, granicach and obrębie, because "dla M. Testowej" is a person.
  - A small "r." directly after four digits is a year, not an initial.
  - Up to three groups of digits and a year from 2020 to 2039, joined by dots and directly after a
    letter with a dot ("WT.zp.25.612.2026"), are a case number, not a phone number. They are not
    after "tel.", "telefon.", "fax.", "faks.", "kom.", "nr.", "wew.", "p." or "t.", nor when the
    groups before the year are as long as those of a phone number ("000.111.222", "00.111.2233").
  - Ordinary words that are also rare first names, such as "sali", "stan" and "pole"
    (`ORDINARY_WORDS` in `public_spend/privacy/trade_words.py`), are a first name only when written
    with a capital followed by small letters.
- A street, square or other place named after a person with a first name hides the title on purpose,
  except after "im.".
- A known number counts only when every NIP and REGON given is known. It does not override a
  person's name, sole trader or civil partnership wording, or a second party in the name.
- A masked party is linked to no company, has no page, and is in no search or ranking. Its values
  count in totals under the usual rules. The portal shows their number as one group.
- A row is dropped only when a party has no name at all. KRS records are never masked: that register
  holds entities, and a record whose form is not one of a proven entity is dropped.
- Manifests count `kept`, `masked` and `dropped` rows apart; the three add up to the filtered rows.

## Remaining risk

- **The official notice.** An award with a masked party keeps the notice number and its link. Anyone
  who opens the notice can read the name there. Masking keeps names out of this data set, it does not
  make a contract anonymous.
- **Missed persons.** Nicknames and most cases other than the genitive are not recognised, and a
  first name with fewer than 50 bearers in the PESEL register only beside a word with the ending of
  a surname. In a test on 200,000 random pairs of registered first names and the 2,000 commonest
  surnames of each sex, drawn by frequency, about 0.5% passed.
- **Miswritten persons.** Still shown: two mistakes in one first name, a wrong
  letter, an extra letter other than a double in a name that also holds a legal form, a misspelled
  inflected or rare first name, one written with fewer than five letters ("Ewwa"), a misspelled one
  beside a surname without a typical ending, and words glued together in capitals or small letters
  only.
- **A surname alone** ("Auto-Naprawa Testowski") is shown on purpose, without numbers.
- **Trust in the source.** A person joined to a company name before its legal form is kept, and so is
  a sole trader whose name opens like an institution or whom the publisher calls a public body, when
  no first name in the nominative gives it away.
- **Titles.** The title of an open tender can hold a name that the search misses: a surname alone, also
  after "Pan" or "Pani", a glued or misspelled first name, two initials before a surname or one after
  a name, a look-alike letter of another alphabet, some cases such as "Janowi", and an inflected name
  or an initial anywhere after "im.". So can a person whose first name is one of the ordinary words,
  written in capitals or small letters only ("STAN TESTOWY"), and one whose initial is written like
  a place ("dla m. Testowej") or a year ("2027 r. Testowy"). An e-mail address or phone number in an
  unusual spelling, or a phone number written like a case number, can pass too. The same title is in
  the official notice anyway. The published table drops it when the deadline has passed; the internal
  landing files keep it.
- **Over-masking.** A trade name that looks like a person's is masked: about 11% of the names of
  registered companies would be without their legal form.
- **Unproven companies.** A company written without its legal form is stored without numbers unless
  its NIP or REGON is among the landed KRS companies, so until then it has no link and a buyer is
  known by its name only. EU Funds lists give no number. Rows landed before the company was loaded
  change only when fetched again, or rebuilt from [kept originals](OPERATIONS.md#original-notices).
- **Kept originals.** An operator who keeps the original notices holds every name and contact in them
  unmasked, outside the landing files and the marts.

## Published tables

```sh
PUBLIC_SPEND_DATA_DIR=<data-directory> uv run python -m public_spend.marts
```

Builds every dbt model and runs its data tests in a work directory, then renames two files over the
old ones: `public_spend.duckdb`, internal, with every model, and `portal.duckdb`, the only file to
publish, with the tables below. A failed build, an unexpected column or a source that loses more
than 20% of its rows keeps the old files. The
column list is in `public_spend/marts/publish.py`. A full build reads all landing files again.

| Table | One row per |
|---|---|
| `company` | company of the register data, with its counts of linked awards and grants |
| `award` | notice, tender, lot and winner of TED and BZP; corrected notices are left out |
| `buyer` | buyer of an award, with its town and voivodeship ([rules](#seat-of-a-buyer)) |
| `buyer_outcome` | buyer with BZP lot results of the last 36 months: counts, shares and the values of similar procedures ([rules](#buyer-outcomes)) |
| `outcome_coverage` | a single row: how many lots of those months `buyer_outcome` uses, and why not the others |
| `return_rate` | reason why BZP procedures ended: how many there were and how many were announced again ([rules](#returns-of-failed-procedures)) |
| `buyer_return` | buyer with settled failed procedures: how many, and how many were announced again |
| `open_return` | failed procedure that may still be announced again |
| `open_tender` | BZP tender whose deadline for offers has not passed ([rules](#open-tenders)) |
| `purchase_calendar` | buyer and CPV class bought every year around the same day, with the day to expect next ([rules](#yearly-purchases)) |
| `calendar_accuracy` | past year: how often the rule of `purchase_calendar` would have been right |
| `grant` | project of the newest EU Funds lists |
| `monthly_summary` | month, source and currency |
| `source_status` | source: partition dates, missing days, published, masked and dropped rows |
| `quality` | source and month of the landing files: counts, gaps, empty fields, links, month check ([report](OPERATIONS.md#quality-report)) |

`award_id` and `grant_id` are derived from natural keys rather than file line numbers, so a
reordered day file or a newer quarterly EU Funds list keeps existing identifiers stable:

- `award_id` is `<source>:<md5>` over `(notice_number, tender_id, lot_number, winner_nip,
  winner_name, ordinal)`, where `ordinal` separates multiple masked winners within the same lot.
- `grant_id` is `eu_funds:<dataset_id>:<md5>` over `(contract_number, ordinal)`, where `ordinal`
  separates repeated contract numbers within one dataset.

Changing a winner's masking status or natural key fields changes that row's identifier.

Every published table and column is described in `transform/models/marts/schema.yml`: units, what null
means and which rows are left out. Internal models have one line each there or in
`transform/models/schema.yml`, the landing files in `transform/models/staging/sources.yml`.

The [rules for totals](#rules-for-totals) and the lots of a BZP procedure have dbt unit tests on
invented rows, in `transform/models/marts/unit_tests.yml`; those for the seat of a buyer
are in `unit_tests_seat.yml`, those for its [entries](#one-buyer-in-several-entries) in
`unit_tests_buyer.yml` and those for returns and yearly purchases in
`unit_tests_recurrence.yml` beside it. They check code, not data, so a build
leaves them out. The test suite runs them against the database of its artificial build:

```sh
uv run python -m pytest -q tests/test_warehouse.py -k dbt_unit_tests
```

## Coverage since 2021

Publication days 2021-01-01 to 2026-12-22, as of 2026-12-24; no day is missing
(`python -m public_spend.pipeline gaps --from 2021-01-01 --to 2026-12-22`).

| Year | Source | Days | Notices listed | Parsed | Unreadable | Awards | Winner masked | Winner linked to KRS |
|---|---|---|---|---|---|---|---|---|
| 2021 | TED | 365 | 30,580 | 30,460 | 120 | 146,450 | 15.0% | 7.3% |
| 2022 | TED | 365 | 37,665 | 37,516 | 149 | 152,491 | 16.9% | 14.1% |
| 2023 | TED | 365 | 41,379 | 41,245 | 134 | 168,686 | 16.4% | 18.3% |
| 2024 | TED | 366 | 41,629 | 41,602 | 27 | 142,940 | 15.6% | 42.8% |
| 2025 | TED | 365 | 47,548 | 47,548 | 0 | 163,646 | 15.6% | 45.3% |
| 2026 | TED | 356 | 51,022 | 51,022 | 0 | 173,552 | 16.0% | 42.9% |
| 2021 | BZP | 365 | 156,980 | 156,850 | 130 | 101,107 | 38.8% | 25.8% |
| 2022 | BZP | 365 | 265,562 | 265,038 | 524 | 190,897 | 38.6% | 26.0% |
| 2023 | BZP | 365 | 248,460 | 248,400 | 60 | 190,371 | 37.9% | 25.9% |
| 2024 | BZP | 366 | 265,432 | 265,421 | 11 | 210,774 | 36.8% | 25.6% |
| 2025 | BZP | 365 | 290,985 | 290,964 | 21 | 225,758 | 36.8% | 24.2% |
| 2026 | BZP | 356 | 259,616 | 259,598 | 18 | 203,697 | 36.6% | 23.1% |

Days, notices and unreadable are the yearly sums of `python -m public_spend.pipeline quality`;
awards and shares are by year of publication of the `award` table of `portal.duckdb`:

```sh
uv run python -c "import duckdb; print(duckdb.connect('$PUBLIC_SPEND_DATA_DIR/portal.duckdb', read_only=True).sql('select source, year(published_on) y, count(*), avg((winner_name = chr(91) || \'masked\' || chr(93))::int), count(winner_krs) / count(*) from award group by all order by all'))"
```

Company links are by NIP or REGON only, against a register that is still being loaded (78,026
companies), so they will rise. Older TED forms rarely state a number.

BZP results link to their contract notice by its exact number (`python -m public_spend.bzp report`):

| Year of result | Lot results without a number | Linked, of those with one | Awards |
|---|---|---|---|
| 2021 | 8.9% | 83.1% | 82.8% |
| 2022 | 7.0% | 93.9% | 93.0% |
| 2023 | 6.1% | 91.7% | 91.5% |
| 2024 | 5.6% | 96.9% | 96.4% |
| 2025 | 5.3% | 98.2% | 97.8% |
| 2026 | 4.6% | 97.8% | 97.4% |
| all | 6.0% | 94.6% | 94.3% |

Every listed contract notice of these days is landed, and none was dropped by the filter or
unreadable. The numbers that do not link are therefore of no contract notice that BZP listed for
those days. Hardly any is a landed result notice either, so they are unlikely to be random typing
errors; they probably name another kind of notice, which is not read. A match by buyer or subject
would be a guess and is not made.

## Rules for totals

The portal adds up amounts of several notices in two places only: the comparison with the yearly
reports of the public procurement office (UZP) at `/jakosc`, from `monthly_summary` in PLN, and the
company page, which is hidden by default. The overview and the buyer page count awards, whatever the
status of their amounts. `/jakosc` prints the rules beside the comparison; `/dane` says only how to
read the amount of one award. These rules are those behind the sums:

- Add up `summable_value` (`summable_eu_amount` for grants) only, and `summable_company_value` for
  a company, per currency. Nothing is
  converted. `value` is the amount as published, except where `value_repaired` is true;
  `value_status` says why it is not summed.
- `value_repaired`: some BZP results of autumn 2022 state the contract value without its decimal
  comma ([source fault](DATA_SOURCES.md#known-source-faults)). `stg_bzp_award` replaces the value
  (field 8.2) with the price of the chosen offer (field 6.4, landed as `offer_price` with
  `offer_currency`) when the notice was published from 2022-10-01 to 2022-12-31, both are in one
  currency and the value is exactly 100 times that price, which is not zero. Every later rule sees
  the repaired value. Any other difference stays as stated, since 6.4 is often a unit price. A
  result landed before 6.4 was read has no `offer_price` and is not repaired until its day is
  fetched again (`--replace`).
- `currency_assumed`: a BZP result published from 2021-01-01 to 2021-06-11 with an amount and no
  currency gets PLN: [most results of that time](DATA_SOURCES.md#known-source-faults) state none.
  Every later rule sees the assumed currency. Fifteen notices stay without one and enter no total;
  they are listed with the reason in `transform/macros/assumed_currency.sql`. The landing files keep
  the missing currency.
- `unconfirmed`: an amount that may be a known source fault, which its notice mostly neither proves
  nor rules out. True contracts are among them. The rule comes last, so only a row that would be
  `counted` gets this status:
  - TED: in PLN, published from 2026-02-24 to 2026-04-30, at least 100,000,000 and a whole number.
  - BZP: published from 2022-10-01 to 2022-12-31, 90 to 110 times the price of the chosen offer, both
    included, in one currency, and that price above zero. Exactly 100 times is `value_repaired`
    instead.

  Such a row has no summable amount and keeps its `value`; `monthly_summary` has their number and sum
  as `unconfirmed_records` and `unconfirmed_value`. Smaller amounts, those with grosze and other
  ratios stay in the totals even when wrong. A BZP result without an `offer_price` cannot be tested.
  A BZP copy of an unconfirmed TED row stays `also_in_ted`, so neither is summed.
- `framework`: a framework agreement gives a ceiling, not spending, so a row marked as one
  enters no total. BZP rows take the mark of the result notice (field 2.1); that of the contract
  notice is stored but not used yet. A BZP result landed before the mark was read counts as not
  marked until its day is fetched again (`--replace`). Until then BZP totals can hold ceilings
  instead of spending, and each winner of one can carry the same ceiling.
- `same_amount`: a TED notice can state its own total. When all rows of the notice add up to it,
  every row is summed. When they do with each value of a lot taken once, equal values of a lot are
  summed once, also for one winner; a company total takes it only when the winner is one. This needs
  an exact match in one currency. With such a match, different names under one NIP are different
  winners, since a notice can give two companies one number by mistake; two spellings of one name
  under it are one. Otherwise, and for rows landed before the total was stored: when
  two or more named winners of one TED notice and lot (or without a usable lot
  number) have the same value and currency, it is summed once. Such rows are mostly contracts under
  an agreement not marked as a framework, each stating the total or ceiling. The row that keeps the
  amount enters buyer and month totals but no company total, since the shares are not known. Equal
  contracts of one winner, or of masked persons only, are all summed. The rule is a guess from the
  landed fields: against the total that 76 such notices state themselves, it errs low for some
  small equal contracts of different winners and high for a few ceilings repeated by one winner.
- Joint bids: one row carries the value, so a buyer or month counts it once; the other bidders are
  `joint_partner`. The notices do not give the shares, so no company total holds a joint bid: show
  those awards beside the total. `joint_bid` marks them.
- `out_of_range`: below zero, or an award above PLN 1 billion (250 million in any other currency),
  or a grant above PLN 10 billion (2.5 billion). Many awards above that are source errors, such as
  a lost decimal comma or a NIP typed as the value, but some are real. The row stays with its
  published amount and is counted in `monthly_summary` and `source_status`. Say next to a total
  that it leaves these out; wrong amounts below the limit remain.
- An award with a masked winner counts like any other. Two masked winners of one lot stay two rows.
- `repeated`: a TED row with the procedure, winner, lot, value, currency and contract date of a row
  in a later notice, which keeps the value. Buyers list earlier contracts again in new notices.
- TED and BZP overlap: a BZP row with the buyer, winner, value, currency and contract date of a
  counted TED row is `also_in_ted`; two masked winners count as the same one there. A TED row marked as a
  `framework` is not counted, so an unmarked BZP row of the same contract stays in the totals.
  A procedure described differently in the two is not found, so
  show totals per source, as `monthly_summary` does.
- Only NIP and REGON links are published. The `*_probable_krs` columns stay empty while
  `show_probable_links` in `transform/dbt_project.yml` is false. Turn it on only after the full
  KRS run: the portal then lists those links apart, labelled, outside every total.
- A buyer is its NIP, found by the [rules below](#one-buyer-in-several-entries), else its REGON, else
  its name. All masked buyers are one buyer, `masked`. Units that publish under one NIP are one buyer.
- Months are those of publication for awards and of the project start for grants.

## One buyer in several entries

Many notices, most of them in TED, state no NIP of the buyer. `int_award_buyer` gives such an award
row a NIP in two steps:

1. By REGON, when all rows with this REGON that state a NIP state the same one.
2. Else by name and town, when all rows with both that state a NIP state the same one. Names are
   compared without case, punctuation and the spelling of the legal form, towns without case and
   outer spaces. When the row states a REGON and the rows that state the NIP do too, the first nine
   digits of one must agree; the other five only name a local unit.

- Both steps read stated numbers only, never a NIP that the other step gave, so joins do not chain.
- A masked name, a missing name or a missing town never joins. The town is that of the row: of the
  rows known by one name only, some can join and the others stay.
- Entries stay apart without a town, with several NIPs or voivodeships for the name and town, or with
  another REGON. TED states no voivodeship.
- It is a rule and no proof: two institutions of one name and town, of which only one states its NIP,
  become one buyer.
- `buyer.regon` is taken from the rows that state the NIP when one of them gives any. `buyer.krs` never
  comes from a row joined by name and town, unless its REGON is stated with the NIP too.
- A contract notice is known by its stated NIP only and is never joined. Every joined NIP is stated by
  an award row, so outcomes, returns and the calendar cover the same buyers with and without step 2.
- The ids `regon:` and `name:` of joined rows disappear. The portal redirects an old `regon:` address
  when exactly one buyer has that REGON, or else its first nine digits; an old `name:` address is
  not found.

## Seat of a buyer

The town and voivodeship are those that the notices give for the buyer. They say where it has its
seat, not where the work is done.

- `buyer.locality` and `buyer.voivodeship` come from the BZP award rows of the buyer, repeated
  results included: the most frequent value when at least 90% of the rows that state one agree, else
  null. A nationwide agency whose branches publish under one NIP can therefore have none.
- Towns are compared without case and outer spaces; the most frequent spelling is shown.
- A buyer without a BZP award row takes its town from TED by the same rule. TED states no
  voivodeship, and none is guessed from a town or a name.
- `award.buyer_voivodeship` and `open_return.buyer_voivodeship` are the value of the notice itself,
  else that of the buyer. A row of TED has only the second. The row of a branch can thus differ
  from its buyer.
- The masked group has neither. The filter lands neither for a party that nothing proves to be an
  entity ([privacy rules](#privacy-rules)).

## Buyer outcomes

`buyer_outcome` says how the BZP procedures of a buyer ended. Lot results and procedures stay
internal: only sums are published, with two approved exceptions, the tables
[`open_return`](#returns-of-failed-procedures) and [`open_tender`](#open-tenders).

- A procedure is a contract notice that a lot result names, matched by the number without its
  version. Buyer, order type and CPV division come from the newest version of the notice, the day of
  announcement from the first.
- A lot counts once. An award or cancellation goes before "unresolved", then the newest result
  counts. The dates of a procedure are those of the results kept: an earlier "unresolved" does not
  stop the clock, and a decision published again counts from its newest notice.
- The window is the 36 months up to the newest result in the data (`outcome_months` in
  `transform/dbt_project.yml`). A procedure is in it by its first result.
- `offer_lots` are awarded lots with a known number of offers, `single_offer_lots` those with exactly
  one. `no_offer_lots` were cancelled under art. 255 pkt 1, `over_budget_lots` under art. 255 pkt 3.
- Each share is the mean over procedures of the share of lots in the procedure, so a procedure
  counts once whatever its number of lots. `single_offer_share` is of `offer_lots`, the others are of
  all lots. The counts of a row therefore do not divide into its shares.
- `median_days` is the median of the days from the announcement to the first result.
- `similar_*` is the value to expect from procedures of other buyers with the same order type and CPV
  division, averaged over the procedures of this buyer. With fewer than 20 procedures of others in
  that group, those of the order type in all divisions are taken, however few. A missing order type
  or division is a group of its own. Procedures of a buyer without a NIP are not compared with.
- `similar_median_days` uses medians that include the buyer itself, unlike the shares, so it leans
  towards a buyer that has many of the procedures in its group.
- A share or median and its similar value are empty when fewer than 20 procedures of the buyer enter
  it (`outcome_min_procedures`, also the limit for a group). The counts always stay.

`outcome_coverage` counts the lots of the same window by the first reason that applies:
`without_notice_number`, `notice_not_found`, `without_buyer` (the notice gives no NIP, as for a
masked buyer), `buyer_without_award` (no row in `buyer`) and `used`. They add up to `lots`. A lot
without a notice number is placed by its own date, and a repeated one cannot be recognised.

The gaps are not random: lots without a usable notice have one offer more often. Compare
`used_single_offer_share` with `unused_single_offer_share`, both over lots, and show the coverage next
to any figure of a buyer.

## Returns of failed procedures

A procedure that failed is often announced again. These tables use the procedures of `buyer_outcome`,
in the same window, of buyers with a NIP.

- The reason is `no_offers` when all lots were cancelled under art. 255 pkt 1, `over_budget` when all
  were under pkt 3, and `awarded` when all lots were awarded, which is the comparison. A procedure
  with lots that ended differently, or for another reason, takes no part.
- A return is the earliest other contract notice of the same buyer NIP with the same 8-digit CPV code,
  dated from 7 days before to 90 days after the first result, both included. A notice has the date of
  its first version and the buyer and code of its newest. Nothing proves that it is the same
  purchase: a buyer that often buys under one code returns by chance, hence the comparison with
  `awarded`. A new notice under another code is missed.
- A procedure is settled when the 90 days after its first result are within the data. The data ends
  at the newest contract notice or the newest result, whichever is earlier.
- `return_rate` and `buyer_return` count settled procedures only. `buyer_return` leaves out buyers
  without a row in `buyer`, so its sums can be below those of `return_rate`.
- `open_return` lists the failed procedures that are neither settled nor announced again, of buyers
  with a row in `buyer`. One without a CPV code stays until its 90 days are over, since its return
  cannot be found.

`open_return` is one of the two approved exceptions to publishing lot results as sums only. Its columns are
the number of the contract notice, the buyer and its voivodeship, the CPV code, the day and reason of
the failure and the end of the wait. It holds no contractor, no lot and no number of offers. Another column, or another
table with a row per procedure, needs a new approval of the owner.

## Open tenders

`open_tender` has one row per BZP contract notice, without its version, whose current deadline for
offers is not before the newest publication day in the data. It is the second approved exception to
publishing procedures as sums only.

- Its columns are the notice number, the buyer id, name, town and voivodeship, the CPV code, the
  title, the number of lots, the estimate and its currency, the day of announcement, the day and time
  of the deadline and the day on which it was last moved. It holds no contractor, no result of a lot
  and no number of offers. Another column needs a new approval of the owner.
- The current deadline is that of the newest [notice of a change](DATA_SOURCES.md#moved-deadlines),
  else the landed one. The landed one holds every move up to the day of the fetch, so a change can be
  older than it. The two cannot be told apart, and the newest change is right in both cases. A move
  that is not landed, because its day is missing or [landed before moves were read](OPERATIONS.md#bzp)
  or its notice is unreadable, can leave an older deadline in the table; with an earlier move landed,
  even when the contract notice was fetched after it. `missing_days` of `source_status` shows only
  the first of these.
- Times are those of Warsaw. The day of the last move is known only for changes published from
  2026-12-01 on.
- The content is that of the newest version of the notice, the day of announcement that of the first.
- `buyer_id` is empty when the notice gives no NIP or the buyer has no row in `buyer`, which holds
  buyers with an award only. The name is that of the notice, and so are town and voivodeship when it
  gives them; else they are those of `buyer`.
- Left out are tenders with a masked buyer and those whose every lot is awarded or cancelled. One with
  some lots cancelled, or with an unresolved lot, stays.
- The title follows the [privacy rules](#privacy-rules) and is published only while the tender is
  open.
- A notice landed before titles and hours were read has neither until its day is fetched again or
  rebuilt from [kept originals](OPERATIONS.md#original-notices).

## Yearly purchases

`purchase_calendar` forecasts from habit; the buyer has announced nothing.

- A purchase is a buyer NIP and a CPV class, the first 5 digits of the code. Its day in a year is
  that of its first contract notice of the calendar year.
- It is steady over three consecutive years with a notice in each, at most 6 notices in the three
  together, and first notices at most 45 days of the year apart. The expected day is the middle one.
- The base years are the last three full years. From 1 December on the running year counts as one, so
  the forecast is then for the next year; a first notice later that December changes it.
- Left out are purchases already announced in the forecast year, those whose expected day is more
  than 30 days before the newest contract notice, and buyers without a row in `buyer`.
- `calendar_accuracy` applies the same rule to each past year that has three base years in the data:
  `forecasts` made, `hit_30` with the first notice within 30 days of the expected day, and `returned`
  with any notice in the year. It covers all buyers with a NIP, also those without a row in `buyer`.
  From 1 December on the running year has a row too, whose `hit_30` and `returned` can still rise.

Known limits:

- The end of the year is not wrapped: a purchase announced in late December of one year and early
  January of another looks almost a year apart and is not found.
- The limits of 7, 30, 45 and 90 days and of 6 notices were chosen while looking at the same data
  that the rates are measured on, so the rates of `return_rate` and `calendar_accuracy` can be a
  little too good. The numbers are in `transform/dbt_project.yml`.

## Links to companies

```sh
PUBLIC_SPEND_DATA_DIR=<data-directory> uv run python -m public_spend.link
PUBLIC_SPEND_DATA_DIR=<data-directory> uv run python -m public_spend.link report
```

The first command does the marts build and prints match rates. `report` prints them
again. `party_link` gives every buyer, winner and beneficiary row one state:

- `confirmed`: the NIP or REGON is that of one company of the register.
- `probable`: no identifier matched, and the name with its legal form is that of exactly one
  company of the register. Only for parties from Poland.
- `ambiguous`: several companies fit, or the identifiers and the name disagree.
- `absent`: no company fits, or the party is masked.

`confirmed_krs` and `probable_krs` are separate columns; never add them into one total. No source
lands a KRS number of a party, so the register number is the key of a link, not a way to it.

`probable` means little while the register data is a sample: a name that is unique there can belong
to many companies of the full register. Do not show these links before the full run.
