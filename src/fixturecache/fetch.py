"""HTTP transport and verified archive extraction."""

import fcntl
import gzip
import hashlib
import http.client
import os
import shutil
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO

from filelock import FileLock


@contextmanager
def _host_slot(host, intervals):
    interval = (intervals or {}).get(host.removeprefix("www."))
    if interval is None:
        yield
        return
    key = hashlib.sha256(host.removeprefix("www.").encode()).hexdigest()
    path = Path(tempfile.gettempdir()) / f"fixturecache-{os.getuid()}-{key}.lock"
    with os.fdopen(
        os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600),
        "r+",
        encoding="ascii",
    ) as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        last = float(lock.read() or 0)
        time.sleep(max(0, min(interval, last + interval - time.time())))
        try:
            yield
        finally:
            lock.seek(0)
            lock.truncate()
            lock.write(repr(time.time()))
            lock.flush()


def download(
    url, output: BinaryIO, *, retries=4, user_agent="pyfixturecache", intervals=None
) -> str:
    """Replace a seekable output with a nonempty HTTP response; return its final URL."""
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or retries < 1:
        raise ValueError(f"Invalid HTTP request: {url}, attempts={retries}")
    request = urllib.request.Request(url, headers={"User-Agent": user_agent})
    for attempt in range(retries):
        output.seek(0)
        output.truncate()
        try:
            with (
                _host_slot(parsed.hostname, intervals),
                urllib.request.urlopen(request, timeout=60) as response,
            ):
                shutil.copyfileobj(response, output)
                if not output.tell():
                    raise OSError("empty HTTP response")
                return response.geturl()
        except (OSError, http.client.HTTPException) as exc:
            if isinstance(exc, urllib.error.HTTPError):
                exc.close()
                if exc.code < 500 and exc.code not in (408, 429):
                    raise
            if attempt + 1 == retries:
                raise OSError(f"{url}: {exc}") from exc
            time.sleep(min(2**attempt, 5))
    raise AssertionError("unreachable")


@contextmanager
def _staged(cache):
    with tempfile.NamedTemporaryFile(dir=cache.root, delete=False) as output:
        try:
            yield output
        finally:
            Path(output.name).unlink(missing_ok=True)


def _fetch(cache, url, digest):
    with _staged(cache) as output:
        download(url, output, intervals=cache.intervals)
        output.flush()
        return cache.install(Path(output.name), digest)


@contextmanager
def _member(path, name):
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive, archive.open(name) as source:
            yield source
    elif tarfile.is_tarfile(path):
        with tarfile.open(path) as bundle:
            item = bundle.getmember(name)
            if not item.isfile():
                raise ValueError(f"{name} is not a regular file")
            with bundle.extractfile(item) as source:
                yield source
    else:
        with gzip.open(path, "rb") as source:
            yield source


def _extract(cache, entry):
    with FileLock(cache.root / f"archive-{entry.archive_sha256}.lock"):
        path = cache.get(entry.archive_sha256)
        if path is None:
            if cache.offline:
                raise FileNotFoundError(entry.archive)
            path = _fetch(cache, entry.archive, entry.archive_sha256)
    try:
        with (
            _member(path, entry.member) as source,
            _staged(cache) as output,
        ):
            shutil.copyfileobj(source, output)
            output.flush()
            return cache.install(Path(output.name), entry.sha256)
    except (KeyError, EOFError, zipfile.BadZipFile, tarfile.TarError) as exc:
        raise ValueError(f"{entry.member}: {exc}") from exc


def acquire(cache, entry) -> Path:
    """Try direct mirrors, then a pinned archive or a cached copy."""
    failure = FileNotFoundError(entry.sha256)
    if not cache.offline:
        for url in entry.sources:
            try:
                return _fetch(cache, url, entry.sha256)
            except (OSError, ValueError) as exc:
                failure = exc
    if entry.archive:
        return _extract(cache, entry)
    raise failure
