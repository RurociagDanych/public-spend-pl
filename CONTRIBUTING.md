# Contributing

Pull requests are welcome. You do not need a private denylist or `gates setup` to run tests or
lint locally.

## Running checks

Requires [uv](https://docs.astral.sh/uv/) and Linux x64.

```sh
uv run pytest
uv run ruff check .
```

CI runs `uv run --frozen python -m gates check`, which adds secret, personal data, file type and
commit message checks over every commit in the pull request. In CI, the owner git identity check
and private denylist check are skipped so external contributors can open pull requests with their
own git identity.

## Running full gates locally (optional)

`uv run python -m gates setup --denylist <path>` installs the `.githooks` hooks and downloads
gitleaks. Local hooks enforce the maintainer git identity and require a non-empty denylist file
stored outside the repository (configured via `PUBLIC_SPEND_DENYLIST` or
`git config gates.denylist`, one token per line; a line with `!` allows one exact name, see
[Gates](AGENTS.md#gates)). In a fork you can point it at your own private tokens or a one-line
placeholder file outside the repository.

## Conventions

- **Commit messages:** Conventional Commits (`type(scope): subject`), subject at most 72
  characters, no AI or co-author trailers. This also holds for a merge or squash commit made on
  GitHub, whose default text can fail it.
- **Fixtures and privacy:** Invented values only, never trimmed real responses or real personal
  data. Follow the fixture and privacy rules in [AGENTS.md](AGENTS.md).
- **File types:** Allowed extensions are `.py`, `.md`, `.toml`, `.yml`, `.yaml`, `.sql` under
  `transform/`, and metadata-free PNG screenshots under `docs/`.
