# Public Spend PL

A read-only portal on Polish companies, public tenders and EU funds, built on public sources.
Work in progress: the repository holds its cleanliness gates, the privacy filter and the base of
the fetch step. No source has a collector yet.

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

Filtered rows land in compressed files, one per source and day or number range. A rerun skips
finished partitions; `--replace` fetches them again. Response bodies are never written to disk.

## Docs

- [Data sources](docs/DATA_SOURCES.md): publishers, terms, limits and attribution.

## License

[MIT](LICENSE) for the code. The data keeps the terms of its sources.
