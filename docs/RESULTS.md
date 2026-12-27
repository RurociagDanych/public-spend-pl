# Results and how to reproduce them

> Purpose: give the SQL behind each number in the [README](../README.md).
> Audience: reviewers.
> Last reviewed: 2026-12-27

All numbers are from data up to 2026-12-26. A later build gives other numbers.

## How to run

You need a data directory with the two built databases ([daily run](OPERATIONS.md#daily-run),
[backfill from 2021](OPERATIONS.md#backfill)). `portal.duckdb` is the published file.
`public_spend.duckdb` holds every model and is internal: print sums only.

```sh
export PUBLIC_SPEND_DATA_DIR=<data-directory>
```

## Size (data to 2026-12-26)

- 2.07 million awards from BZP and TED since 2021.
- 1.5 million lot results from BZP since 2021. Only BZP has them.
- 28,851 buyers in the portal.

```sh
uv run python - <<'EOF'
import os, duckdb
d = os.environ["PUBLIC_SPEND_DATA_DIR"]
portal = duckdb.connect(f"{d}/portal.duckdb", read_only=True)
print(portal.sql("select count(*) from award"))
print(portal.sql("select count(*) from buyer"))
internal = duckdb.connect(f"{d}/public_spend.duckdb", read_only=True)
print(internal.sql("select count(*) from stg_bzp_lot_outcome"))
EOF
```

## Returns within 90 days (data to 2026-12-26, results of the last 36 months)

| How the procedure ended | Announced again | Of | Share |
|---|---|---|---|
| Cancelled, offers over budget | 17,948 | 23,373 | 77% |
| Cancelled, no offers | 7,981 | 12,431 | 64% |
| Ordinary award, for comparison | 62,422 | 247,196 | 25% |

```sh
uv run python - <<'EOF'
import os, duckdb
d = os.environ["PUBLIC_SPEND_DATA_DIR"]
portal = duckdb.connect(f"{d}/portal.duckdb", read_only=True)
print(portal.sql("select * from return_rate"))
EOF
```

The share is `returned_90 / procedures`. A return is a notice of the same buyer and CPV code. It does
not prove that the purchase is the same. The 90 days were chosen while looking at the same data, so the
shares can be a little too good ([rules](DATA_MODEL.md#returns-of-failed-procedures)).

## Yearly purchases (2026, data to 2026-12-26)

A simple rule named the date within 30 days for 66% of 9,022 purchases (5,934). The year was not
over. The thresholds were chosen while looking at the same data, so the share can be a little too
good ([rule](DATA_MODEL.md#yearly-purchases)).

```sh
uv run python - <<'EOF'
import os, duckdb
d = os.environ["PUBLIC_SPEND_DATA_DIR"]
portal = duckdb.connect(f"{d}/portal.duckdb", read_only=True)
print(portal.sql("select * from calendar_accuracy"))
EOF
```

Read the row of 2026: `hit_30 / forecasts`.

## Buyer comparison (data to 2026-12-26)

A buyer page compares the buyer with similar procedures of others from 20 procedures up. That is
4,671 of 15,685 buyers with results ([rules](DATA_MODEL.md#buyer-outcomes)).

```sh
uv run python - <<'EOF'
import os, duckdb
d = os.environ["PUBLIC_SPEND_DATA_DIR"]
portal = duckdb.connect(f"{d}/portal.duckdb", read_only=True)
print(portal.sql("select count(*), count(cancelled_share) from buyer_outcome"))
EOF
```

## Lots left out of the buyer pages (data to 2026-12-26)

11% of BZP lots of the last 36 months are left out. They have one offer more often: 51% against 33%.

```sh
uv run python - <<'EOF'
import os, duckdb
d = os.environ["PUBLIC_SPEND_DATA_DIR"]
portal = duckdb.connect(f"{d}/portal.duckdb", read_only=True)
print(portal.sql("select * from outcome_coverage"))
EOF
```

The share left out is `(lots - used) / lots`.

## Outside check (our data to 2026-12-26)

[Atlas Przetargow](https://atlasprzetargow.pl/blog/ile-ofert-wplywa-w-przetargu-publicznym)
published offer statistics of BZP on its own. Awarded lots with 1 to 50 offers:

| Period | Lots here | Lots there | Mean offers here / there | One offer here / there |
|---|---|---|---|---|
| 2025 | 219,332 | 219,410 | 2.96 / 2.96 | 35.7% / 35.8% |
| 2026 to 10 September | 139,231 | 136,789 | 3.16 / 3.16 | 33.3% / 33.3% |

```sh
uv run python - <<'EOF'
import os, duckdb
d = os.environ["PUBLIC_SPEND_DATA_DIR"]
internal = duckdb.connect(f"{d}/public_spend.duckdb", read_only=True)
print(internal.sql("""
    select year(published_on), count(*), avg(offers), avg((offers = 1)::int)
    from stg_bzp_lot_outcome
    where outcome = 'awarded' and offers between 1 and 50
        and published_on between '2025-01-01' and '2026-09-10'
    group by 1
"""))
EOF
```

## A negative result: predicting lots with no offer

A LightGBM model was to predict, on the day of the notice, that a construction lot gets no offer.
The bar was fixed first: AUC-PR at least 15% above a simple past rate, and a 95% interval of the
difference above zero.

| Test | Notices | Lots | Result | Verdict |
|---|---|---|---|---|
| First | 2025-10-01 to 2026-05-31 | 29,798 | +57.4% | passed |
| Confirmation | 2026-06-01 to 2026-08-24 | 15,360 | AUC-PR 0.094 against 0.083, +13.0%, interval -0.001 to 0.026 | failed |

The first test passed mostly because the baseline was tuned badly. The confirmation used later
notices and a baseline fixed in advance. So nothing in the portal uses the model, and its code is not
in the repository. The numbers were measured on 2026-12-24 on results up to 2026-12-22 and cannot be
reproduced from here.
