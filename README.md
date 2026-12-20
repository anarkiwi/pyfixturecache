# pyfixturecache

SHA-256 pinned test fixtures for Linux and Python 3.12+. Resolve files from
local checkouts, HTTP mirrors, ZIP, TAR or gzip. Commit the TOML manifest and
ignore `.fixturecache/`. Keep fixture bytes and transfer bundles out of Git.

## Install and use

```sh
pip install pyfixturecache
fixturecache add fixtures.toml --id player --file ~/src/player.bin --url https://example.org/player.bin
fixturecache prime fixtures.toml --from-dir ~/src/upstream
fixturecache fetch fixtures.toml
fixturecache verify fixtures.toml
fixturecache path fixtures.toml player
FIXTURECACHE_OFFLINE=1 pytest --fixture-required
```

```python
def test_player(fixture_cache):
    assert fixture_cache("player").stat().st_size > 0
```

See the [usage guide](docs/usage.md) for local priming, transfer, Python and CI.

## Development

```sh
pip install -e '.[dev]'
black --check src tests
pylint src tests
pysayme check
pytest -n auto -p no:pysayme --cov=fixturecache --cov=fixturecache_pytest --cov-fail-under=86
python -m build
twine check --strict dist/*
```
