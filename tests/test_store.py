"""Local sources and acquisition under contention."""

import gzip
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import pytest

from fixturecache import Cache, Entry, Manifest, MissingFixture, fetch


def test_local_sources(tmp_path, monkeypatch):
    tree = tmp_path / "checkout"
    tree.mkdir()
    monkeypatch.setenv("FIXTURECACHE_SOURCES", str(tree))
    monkeypatch.setenv("FIXTURECACHE_OFFLINE", "1")
    monkeypatch.setattr(
        fetch.urllib.request, "urlopen", lambda *_a, **_kw: pytest.fail("network")
    )
    original = tree / "data"
    original.write_bytes(b"local")
    entry = Entry.from_file(original, ["https://down.invalid/item"])
    original.rename(tree / "renamed")
    cache = Cache(tmp_path / "store")
    path = cache.resolve(entry)
    assert path.read_bytes() == b"local"
    path.write_bytes(b"corrupt")
    with pytest.raises(MissingFixture):
        cache.resolve(entry)
    cache.prime({"data": entry}, tree)
    assert path.read_bytes() == b"local"
    with pytest.raises(ValueError):
        cache.put_file(path, "0" * 64)
    assert cache.get("0" * 64) is None


def test_local_archive(tmp_path):
    original = tmp_path / "song"
    original.write_bytes(b"abc")
    archive = tmp_path / "release"
    archive.write_bytes(gzip.compress(original.read_bytes()))
    entry = Entry(
        Entry.from_file(original).sha256,
        archive="https://host/song.gz",
        archive_sha256=Entry.from_file(archive).sha256,
        member="song",
    )
    original.unlink()
    cache = Cache(tmp_path / "store")
    cache.prime({"song": entry}, tmp_path)
    assert cache.get(entry.sha256).read_bytes() == b"abc"


def test_concurrent(tmp_path, monkeypatch):
    source = tmp_path / "original"
    source.write_bytes(b"shared")
    entry = Entry.from_file(source, ["https://host/file"])

    def transfer(_url, output, **_kwargs):
        output.write(source.read_bytes())

    mock = Mock(side_effect=transfer)
    monkeypatch.setattr(fetch, "download", mock)

    def resolve(_index):
        return Cache(tmp_path, offline=False, sources=()).resolve(entry).read_bytes()

    with ThreadPoolExecutor(4) as pool:
        assert list(pool.map(resolve, range(8))) == [b"shared"] * 8
    mock.assert_called_once()


@pytest.mark.parametrize(
    "text",
    [
        "[fixture]",
        "[fixtures.x]\nsha256='../escape'",
        "[fixtures.x]\nunknown=1",
        "[fixtures.x]\nsha256='" + "a" * 64 + "'\nsources=['file:///tmp/test']",
        "[fixtures.x]\nsha256='" + "a" * 64 + "'\nmember='test'",
    ],
)
def test_invalid_manifest(tmp_path, text):
    path = tmp_path / "bad.toml"
    path.write_text(text)
    with pytest.raises(ValueError):
        Manifest.load(path)
