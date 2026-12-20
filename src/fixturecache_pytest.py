"""Resolve named fixtures for pytest suites."""

import pytest


def pytest_addoption(parser):
    """Declare fixture resolution options."""
    group = parser.getgroup("fixturecache")
    group.addoption(
        "--fixture-manifest", default="fixtures.toml", help="Fixture manifest path"
    )
    group.addoption(
        "--fixture-required", action="store_true", help="Fail on unavailable fixtures"
    )


@pytest.fixture(scope="session")
def fixture_cache(pytestconfig):
    """Return a callable resolving a manifest name to a cached path."""
    from fixturecache import Cache, Manifest, MissingFixture

    cache = Cache()
    manifest = Manifest.load(pytestconfig.getoption("fixture_manifest"))
    cache.prime_sources(manifest)
    unavailable = (
        pytest.fail if pytestconfig.getoption("fixture_required") else pytest.skip
    )

    def resolve(name):
        try:
            return cache.resolve(manifest[name])
        except MissingFixture as exc:
            unavailable(f"{name}: {exc}")

    return resolve
