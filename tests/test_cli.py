"""Integration tests for local ingestion, verification and transfer."""

import io
import tarfile
from pathlib import Path

import pytest

from fixturecache.cli import main

pytest_plugins = ("pytester",)


@pytest.fixture
def registered(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("FIXTURECACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("FIXTURECACHE_OFFLINE", "1")
    monkeypatch.delenv("FIXTURECACHE_SOURCES", raising=False)
    Path("original").write_bytes(b"fixture")
    args = [
        "add",
        str(Path("fixtures.toml").resolve()),
        "--file",
        "original",
        "--id",
        "song",
    ]
    assert main(args) == 0
    return args


def test_prime(registered, capsys):
    assert main(registered) == 1
    assert main(["path", "fixtures.toml", "song"]) == 0
    path = Path(capsys.readouterr().out.strip())
    assert path.read_bytes() == b"fixture"
    path.unlink()
    assert main(["path", "fixtures.toml", "song"]) == 1
    assert main(["missing", "fixtures.toml"]) == 1
    assert capsys.readouterr().out == "song\n"
    assert main(["fetch", "fixtures.toml"]) == 1
    prime = ["prime", "fixtures.toml"]
    assert main(prime) == 1
    assert main(prime + ["song", "fixtures.toml"]) == 1
    assert not path.exists()
    assert main(prime + ["song", "original"]) == 0
    assert path.read_bytes() == b"fixture"
    path.unlink()
    Path("tree").mkdir()
    Path("original").rename("tree/renamed")
    assert main(prime + ["--from-dir", "tree"]) == 0
    assert main(["fetch", "fixtures.toml"]) == 0
    assert path.read_bytes() == b"fixture"


@pytest.mark.usefixtures("registered")
def test_transfer(monkeypatch):
    export = ["export", "fixtures.toml", "--output", "fixtures.tar.gz"]
    assert main(export) == 0
    monkeypatch.setenv("FIXTURECACHE_DIR", str(Path.cwd() / "empty"))
    assert main(export) == 1
    assert main(["import", "fixtures.tar.gz"]) == 0
    assert main(["verify", "fixtures.toml"]) == 0


@pytest.mark.parametrize("name", ["../escape", "a" * 64])
def test_invalid_bundle(tmp_path, monkeypatch, name):
    monkeypatch.setenv("FIXTURECACHE_DIR", str(tmp_path / "cache"))
    path = tmp_path / "bad.tar.gz"
    with tarfile.open(path, "w:gz") as archive:
        member = tarfile.TarInfo(name)
        member.size = 1
        archive.addfile(member, io.BytesIO(b"x"))
    assert main(["import", str(path)]) == 1


def test_plugin(pytester, monkeypatch, registered):
    manifest = registered[1]
    suite = pytester.makepyfile("""
        def test_read(fixture_cache):
            assert fixture_cache("song").read_bytes() == b"fixture"
    """)
    args = ["--fixture-manifest", manifest, str(suite)]
    pytester.runpytest(*args).assert_outcomes(passed=1)
    monkeypatch.setenv("FIXTURECACHE_DIR", str(pytester.path / "empty"))
    pytester.runpytest(*args).assert_outcomes(skipped=1)
    pytester.runpytest(*args, "--fixture-required").assert_outcomes(failed=1)
