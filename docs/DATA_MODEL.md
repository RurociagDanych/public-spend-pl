# Data model

> Purpose: the published tables, the links between them and what enters a total.
> Audience: reviewers and users of the published data.
> Last reviewed: 2026-12-23

- [Flow](#flow)
- [Published tables](#published-tables)
- [Rules for totals](#rules-for-totals)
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
```

`monthly_summary` and `source_status` are aggregates without keys into these.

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
| `buyer` | buyer of an award |
| `grant` | project of the newest EU Funds lists |
| `monthly_summary` | month, source and currency |
| `source_status` | source: partition dates, missing days, published and dropped rows |

## Rules for totals

- Add up `summable_value` (`summable_eu_amount` for grants) only, and `summable_company_value` for
  a company, per currency. Nothing is
  converted. `value` is the amount as published; `value_status` says why it is not summed.
- `framework`: a framework agreement gives a ceiling, not spending, so a TED row marked as one
  enters no total. BZP rows carry no such mark, so BZP totals can hold ceilings.
- Joint bids: one row carries the value, so a buyer or month counts it once; the other bidders are
  `joint_partner`. The notices do not give the shares, so no company total holds a joint bid: show
  those awards beside the total. `joint_bid` marks them.
- `out_of_range`: below zero, or an award above PLN 1 billion (250 million in any other currency),
  or a grant above PLN 10 billion (2.5 billion). Many awards above that are source errors, such as
  a lost decimal comma or a NIP typed as the value, but some are real. The row stays with its
  published amount and is counted in `monthly_summary` and `source_status`. Say next to a total
  that it leaves these out; wrong amounts below the limit remain.
- An award to a party the filter takes for a sole trader is not stored, so it is missing from the
  total of its buyer. The name rules can miss one.
- `repeated`: a TED row with the procedure, winner, lot, value, currency and contract date of a row
  in a later notice, which keeps the value. Buyers list earlier contracts again in new notices.
- TED and BZP overlap: a BZP row with the buyer, winner, value, currency and contract date of a
  counted TED row is `also_in_ted`. A procedure described differently in the two is not found, so
  show totals per source, as `monthly_summary` does.
- Only NIP and REGON links are published. The `*_probable_krs` columns stay empty while
  `show_probable_links` in `transform/dbt_project.yml` is false. Turn it on only after the full
  KRS run: the portal then lists those links apart, labelled, outside every total.
- A buyer is its NIP; a REGON seen with one NIP only counts as that NIP; without a number it is
  its name. Units that publish under one NIP are one buyer.
- Months are those of publication for awards and of the project start for grants.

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
- `absent`: no company fits.

`confirmed_krs` and `probable_krs` are separate columns; never add them into one total. No source
lands a KRS number of a party, so the register number is the key of a link, not a way to it.

`probable` means little while the register data is a sample: a name that is unique there can belong
to many companies of the full register. Do not show these links before the full run.
