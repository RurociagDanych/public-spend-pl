# Agent guide

## Commands

- Setup: see [README.md](README.md#setup).
- Full check: `uv run python -m gates check`.

## Gates

- Never bypass a hook or weaken a rule to get green.
- The private denylist lives outside the repository (`PUBLIC_SPEND_DENYLIST` or
  `git config gates.denylist`), one entry per line, matched as a whole token. Never commit it.
  Without it every local gate fails; CI checks the generic patterns only.
- A new file type needs a reviewed addition to `gates/checks.py`.
- The e-mail allowlist in `gates/personal.py` changes only after review.

## Fixtures

- Invented values only, never a trimmed real response.
- Persons are named like `Osoba Testowa`.
- NIP starts with `000`; KRS numbers are `0009000000` or above.
- REGON starts with `99`, outside the regional prefixes `01`-`97`. `00` is not safe: it holds
  old real numbers.
- E-mail uses `example.com` or a `.test` domain; phone numbers start with `000`.
- Build values that a gate must reject at runtime in the test, not as literals.

## Conventions

- One module per responsibility, no catch-all modules; for example `gates/forbidden.py` holds
  forbidden strings and `gates/personal.py` personal data.
- Split a source file before it exceeds about 600 lines.
- Public modules, classes and functions have short docstrings. Comments explain why.
- Conventional Commits, subject at most 72 characters, no AI or co-author trailers.
