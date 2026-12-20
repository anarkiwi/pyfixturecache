"""Transport and archive tests."""

import gzip
import hashlib
import io
import tarfile
import urllib.error
import zipfile
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from fixturecache import Cache, fetch


def response(data):
    stream = io.BytesIO(data)
    stream.geturl = lambda: "https://final"
    return stream


def test_retries(monkeypatch, tmp_path):
    monkeypatch.setattr(fetch.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(fetch.time, "sleep", Mock())
    opener = Mock(side_effect=[response(b""), OSError("busy"), response(b"success")])
    monkeypatch.setattr(fetch.urllib.request, "urlopen", opener)
    output = io.BytesIO(b"leftover contents")
    assert (
        fetch.download("https://www.example.org", output, intervals={"example.org": 1})
        == "https://final"
    )
    assert output.getvalue() == b"success"
    assert len(list(tmp_path.glob("*.lock"))) == 1


def test_http_errors(monkeypatch):
    error = urllib.error.HTTPError("https://example.org", 404, "missing", {}, None)
    opener = Mock(side_effect=[error, response(b"")])
    monkeypatch.setattr(fetch.urllib.request, "urlopen", opener)
    with pytest.raises(ValueError):
        fetch.download("file:///etc/passwd", io.BytesIO())
    with pytest.raises(urllib.error.HTTPError):
        fetch.download(error.url, io.BytesIO())
    with pytest.raises(OSError, match="empty"):
        fetch.download(error.url, io.BytesIO(), retries=1)
    assert opener.call_count == 2


def digest(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def store(tmp_path):
    return Cache(tmp_path, offline=False)


def test_mirrors(store, monkeypatch):
    opener = Mock(side_effect=[response(b"bad"), response(b"ok")])
    monkeypatch.setattr(fetch.urllib.request, "urlopen", opener)
    entry = SimpleNamespace(
        sha256=digest(b"ok"), sources=["https://first", "https://second"], archive=None
    )
    assert fetch.acquire(store, entry).read_bytes() == b"ok"
    store.offline = True
    with pytest.raises(FileNotFoundError):
        fetch.acquire(store, entry)


@pytest.mark.parametrize("kind", ["zip", "tar", "gzip"])
def test_member(store, monkeypatch, kind):
    buf = io.BytesIO()
    if kind == "zip":
        with zipfile.ZipFile(buf, "w") as archive:
            archive.writestr("dir/item", b"ok")
    elif kind == "tar":
        with tarfile.open(fileobj=buf, mode="w:gz") as archive:
            member = tarfile.TarInfo("dir/item")
            member.size = 2
            archive.addfile(member, io.BytesIO(b"ok"))
    else:
        buf.write(gzip.compress(b"ok"))
    data = buf.getvalue()
    opener = Mock(return_value=response(data))
    monkeypatch.setattr(fetch.urllib.request, "urlopen", opener)
    entry = SimpleNamespace(
        sha256=digest(b"ok"),
        sources=[],
        archive="https://example.org",
        archive_sha256=digest(data),
        member="dir/item",
    )
    store.offline = True
    with pytest.raises(FileNotFoundError):
        fetch.acquire(store, entry)
    store.offline = False
    fetch.acquire(store, entry).unlink()
    store.offline = True
    assert fetch.acquire(store, entry).read_bytes() == b"ok"
    opener.assert_called_once()
    if kind != "gzip":
        entry.member = "missing"
        with pytest.raises(ValueError, match="missing"):
            fetch.acquire(store, entry)
