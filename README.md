# Public Spend PL

A read-only portal on Polish companies, public tenders and EU funds, built on public sources.
Work in progress: the repository holds its cleanliness gates, the privacy filter and the base of
the fetch step. KRS, BZP, TED and EU Funds have collectors, and a dbt project on DuckDB links
their parties to register companies.

## Setup

Requires [uv](https://docs.astral.sh/uv/) and Linux x64.

```sh
git config user.name RurociagDanych
git config user.email 98613664+RurociagDanych@users.noreply.github.com
uv run python -m gates setup --denylist <path-to-private-denylist>
```

Setup enables the versioned hooks and downloads the pinned, checksum-verified gitleaks.

## Check

```sh
uv run python -m gates check
```

Runs ruff, the tests, and the gates over every commit. CI runs the same command.

## Fetch

```sh
PUBLIC_SPEND_DATA_DIR=<data-directory> uv run python -m public_spend <krs|eu_funds|bzp|ted>
```

Filtered rows land in compressed files, one per source and day, number range or list file. A rerun skips
finished partitions; `--replace` fetches them again. Response bodies are never written to disk.

## EU Funds

```sh
PUBLIC_SPEND_DATA_DIR=<data-directory> uv run python -m public_spend eu_funds
```

Lands the newest project list of 2014-2020 and of 2021-2027, one file each, named after the dataset,
its data date and the file number; an unchanged list is not downloaded again. Each file is a full
list: load only the newest one of a dataset. A `project` row holds `value` and `eu_amount` in
`currency`, and the voivodeships where the project is carried out. The `rows` counter equals the
project rows plus the `drops` counts plus the `rows_unreadable` counter (rows naming no
beneficiary). The lists give no NIP, so a company without a legal form in its name is dropped. A
local government listed with its unit (`Gmina X / its school`) is stored as the local government
only. Schools and preschools listed alone are dropped, because natural persons can run them. The
source file is held in memory only; the run needs about 0.5 GB.

## TED

```sh
PUBLIC_SPEND_DATA_DIR=<data-directory> uv run python -m public_spend ted
```

Lands the award notices of Polish buyers of the last 365 finished days, one file per publication
day, with one row per winner and lot. A rerun resumes and adds the days that are new. A row of a
joint tender carries the value only once: join its parties by `publication_number` and
`tender_id`. A row whose `changes_notice` is set corrects an earlier notice, which stays stored.
Each winner of a `framework` agreement can carry the same ceiling: the `stg_ted_award` model counts
equal values once per notice and lot in `countable_value`, which also leaves out corrected notices.

## BZP

```sh
export PUBLIC_SPEND_DATA_DIR=<data-directory>
uv run python -m public_spend bzp
uv run python -m public_spend bzp --last 7 --replace
uv run python -m public_spend.bzp report
```

The first command lands the contract and result notices of the last 365 finished days, one file per
publication day in UTC, at 24 requests a minute: about three hours. A rerun resumes it. A day whose
list differs from the statistics of the publisher, or holds a notice of another day, is not written;
the run goes on and exits 1, and the next run asks for that day again. Run the second command nightly to fetch the last seven days again.
A contract notice is kept as first published, so a deadline may have changed later.

Result notices give one `award` row per lot and winner and one internal `lot_outcome` row per lot,
also for cancelled lots and dropped winners. A row of a joint bid is flagged `joint_bid` and only
the first one carries the value. `report` prints counts: failures by reason and how many results
link to a landed contract notice by its number.

## KRS

```sh
export PUBLIC_SPEND_DATA_DIR=<data-directory>
uv run python -m public_spend.krs sample
uv run python -m public_spend.krs report
uv run python -m public_spend.krs refresh --from <YYYY-MM-DD> [--to <YYYY-MM-DD>]
```

`sample` fetches 10,000 fixed random numbers of the register of entrepreneurs at one request per
second, about three hours; a rerun resumes it. It stops at the first HTTP 403 or 429. `report`
reads the sample files, and exits 1 when their field or personal-data scan fails. `refresh`
refetches the numbers listed in the daily bulletins.

## Link

```sh
PUBLIC_SPEND_DATA_DIR=<data-directory> uv run python -m public_spend.link
PUBLIC_SPEND_DATA_DIR=<data-directory> uv run python -m public_spend.link report
```

The first command builds the dbt project in `transform/` from the landing files into
`public_spend.duckdb` in the data directory, runs its data tests and prints match rates.
`report` prints them again. `party_link` gives every buyer, winner and beneficiary row one state:

- `confirmed`: the NIP or REGON is that of one company of the register.
- `probable`: no identifier matched, and the name with its legal form is that of exactly one
  company of the register. Only for parties from Poland.
- `ambiguous`: several companies fit, or the identifiers and the name disagree.
- `absent`: no company fits.

`confirmed_krs` and `probable_krs` are separate columns; never add them into one total. No source
lands a KRS number of a party, so the register number is the key of a link, not a way to it.

`probable` means little while the register data is a sample: a name that is unique there can belong
to many companies of the full register. Do not show these links before the full run.

## Docs

- [Data sources](docs/DATA_SOURCES.md): publishers, terms, limits and attribution.

## License

[MIT](LICENSE) for the code. The data keeps the terms of its sources.
