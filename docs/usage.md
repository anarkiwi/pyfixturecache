# Fixture cache usage

## Recover from an upstream outage

For one pinned fixture, supply the ID and a local copy. For a full checkout or
an existing `.tunecache`, scan by content. Paths and filenames may differ.

```sh
export FIXTURECACHE_OFFLINE=1
fixturecache prime fixtures.toml player /local/backup/renamed.bin
fixturecache prime fixtures.toml --from-dir /local/upstream
fixturecache missing fixtures.toml
fixturecache verify fixtures.toml
```

Directory priming skips symlinks, Git metadata directories and the destination
cache. It retains matches and exits 1 if any declared files are still missing.
A pinned archive can supply members offline. Single-file priming only checks
the selected ID. Neither form changes pins. Use `add` for a new ID from a
trusted file. Omit `--url` for local-only files or repeat it for mirrors.
Adding a fixture rewrites the TOML and discards comments.

## Manifest

```toml
[fixtures.sample]
filename = "sample.txt"
sha256 = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
sources = ["https://example.org/sample.txt"]
```

This example pins the three bytes `abc`. Specify `archive` (HTTP or HTTPS URL),
`archive_sha256` and `member` together to use an archive as a fallback after
direct sources. Use the exact member path for ZIP and TAR. For a single gzip
stream the member name is descriptive. Use trusted sources and bundles.

## Resolution

`FIXTURECACHE_DIR` defaults to `.fixturecache` under the working directory.
`FIXTURECACHE_SOURCES` is a colon-separated list of local trees.
`fetch` checks verified objects and local trees before HTTP. Set
`FIXTURECACHE_OFFLINE=1` to disable HTTP. `verify`, `missing` and `path`
only inspect cached objects. Treat returned paths as read-only. They have
digest-based names without file extensions.

```python
from fixturecache import Cache, Manifest

cache = Cache(intervals={"example.org": 2.0})
manifest = Manifest.load("fixtures.toml")
cache.prime_sources(manifest)
path = cache.resolve(manifest["sample"])
```

For bulk use, call `prime_sources` once before resolving individual entries.
Intervals are seconds between requests for the same configured host, shared
by processes using the same user and temporary directory. For custom providers
call `cache.put_file(path, expected_sha256=entry.sha256)` after acquisition.
Missing fixtures raise `MissingFixture`. A checksum mismatch raises
`ValueError`. The pytest plugin loads `--fixture-manifest` (default
`fixtures.toml`) and skips unavailable fixtures unless `--fixture-required`
is set. Integrity failures fail the test.

## Transfer

```sh
fixturecache export fixtures.toml --output fixtures.tar.gz
fixturecache import fixtures.tar.gz
fixturecache verify fixtures.toml
```

Export includes the resolved objects for the manifest. Import verifies every
object against its digest name. Verify against a trusted manifest afterwards.
Only transfer or cache content you have permission to share.

## GitHub Actions

Install the CLI first. Pin the action to a release or commit. The action
restores objects, runs fetch by default, and exports `FIXTURECACHE_DIR`.
Set `fetch: 'false'` for restore-only use before running a custom provider.

```yaml
- run: pip install pyfixturecache pytest
- uses: anarkiwi/pyfixturecache@v0.1.0
  with:
    manifest: tests/fixtures.toml
- run: pytest --fixture-manifest tests/fixtures.toml --fixture-required
  env:
    FIXTURECACHE_OFFLINE: "1"
```

GitHub caches can expire and may be readable by pull requests. Keep private
fixtures on controlled runners. A locally primed cache must be transferred
or mounted separately for a fresh runner.
