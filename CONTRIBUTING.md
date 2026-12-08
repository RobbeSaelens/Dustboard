# Contributing

Bug reports and ideas: use the issue templates. Code changes are welcome through pull requests.

Setup, layout and the feature API are in [docs/DEVELOPING.md](docs/DEVELOPING.md). Before opening a pull request:

```bash
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check .
.venv/bin/pytest -q
```

- User-visible changes need a line in `dustboard/docs/CHANGELOG.md` (and the manual if a feature changed).
- Never put real passwords, robot ids, home layouts or tokens in code, tests, screenshots or issues.
- Releases are cut by the maintainer: see [docs/RELEASING.md](docs/RELEASING.md).

## Documentation is part of the change

Update `dustboard/docs/manual.md` and `dustboard/docs/CHANGELOG.md` in the same pull request as any change a user can see or run. A change without matching manual text is not finished. The checklist is in [docs/DEVELOPING.md](docs/DEVELOPING.md#keep-the-manual-in-sync-required) and `pytest` enforces the parts it can.
