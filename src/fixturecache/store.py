"""Content-addressed fixture storage."""

import os
import shutil
from pathlib import Path
from tempfile import NamedTemporaryFile

from filelock import FileLock
from tqdm import tqdm

from .fetch import acquire
from .manifest import digest, validate


class MissingFixture(FileNotFoundError):
    """No usable source for a fixture."""


class Cache:
    def __init__(self, root=None, *, offline=None, sources=None, intervals=None):
        self.root = (
            Path(root or os.getenv("FIXTURECACHE_DIR", ".fixturecache"))
            .expanduser()
            .resolve()
        )
        self.root.mkdir(parents=True, exist_ok=True)
        self.offline = (
            offline
            if offline is not None
            else os.getenv("FIXTURECACHE_OFFLINE", "0").lower()
            in ("1", "yes", "true", "on")
        )
        if sources is None:
            sources = filter(
                None, os.getenv("FIXTURECACHE_SOURCES", "").split(os.pathsep)
            )
        self.sources = tuple(Path(s).expanduser() for s in sources)
        self.intervals = intervals or {}
        self._searched = set()

    def _path(self, sha256):
        return self.root / "objects" / "sha256" / validate(sha256)[:2] / sha256[2:]

    def get(self, sha256):
        path = self._path(sha256)
        return path if path.is_file() and digest(path) == sha256 else None

    def install(self, path, expected_sha256):
        """Verify and consume a staged file on the cache filesystem."""
        dest = self._path(expected_sha256)
        actual = digest(path)
        if actual != expected_sha256:
            raise ValueError(f"{path}: SHA-256 {actual}, expected {expected_sha256}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        Path(path).replace(dest)
        return dest

    def put_file(self, path, expected_sha256):
        with NamedTemporaryFile(dir=self.root, delete=False) as out:
            tmp = Path(out.name)
            try:
                shutil.copyfile(path, tmp)
                return self.install(tmp, expected_sha256)
            finally:
                tmp.unlink(missing_ok=True)

    def prime(self, manifest, directory):
        """Scan once for missing objects, including any pinned source archives."""
        wanted = {e.sha256 for e in manifest.values() if self.get(e.sha256) is None}
        archives = {
            e.archive_sha256
            for e in manifest.values()
            if e.sha256 in wanted and e.archive_sha256
        }
        archives = {h for h in archives if self.get(h) is None}
        if not wanted:
            return
        directory = Path(directory).resolve()
        if not directory.is_dir():
            raise NotADirectoryError(directory)
        if directory != self.root:
            self._scan(directory, wanted, archives)
        for entry in manifest.values():
            if (
                entry.sha256 in wanted
                and entry.archive
                and self.get(entry.archive_sha256)
            ):
                Cache(self.root, offline=True, sources=()).resolve(entry)
                wanted.discard(entry.sha256)

    def _scan(self, directory, wanted, archives):
        with tqdm(desc=str(directory), unit="file") as progress:
            for parent, dirs, files in os.walk(directory):
                base = Path(parent)
                dirs[:] = [d for d in dirs if d != ".git" and base / d != self.root]
                for name in files:
                    path = base / name
                    if path.is_symlink() or not path.is_file():
                        continue
                    sha = digest(path)
                    progress.update()
                    if sha in wanted or sha in archives:
                        self.put_file(path, sha)
                        wanted.discard(sha)
                        archives.discard(sha)
                        if not wanted:
                            return

    def prime_sources(self, manifest):
        if self.sources:
            pending = {
                k: v for k, v in manifest.items() if v.sha256 not in self._searched
            }
            if pending:
                for directory in self.sources:
                    self.prime(pending, directory)
                self._searched.update(e.sha256 for e in pending.values())

    def resolve(self, entry):
        path = self.get(entry.sha256)
        if path:
            return path
        self.prime_sources({"fixture": entry})
        with FileLock(self.root / "locks" / f"{entry.sha256}.lock"):
            path = self.get(entry.sha256)
            if path:
                return path
            try:
                return acquire(self, entry)
            except OSError as exc:
                raise MissingFixture(f"{entry.sha256}: {exc}") from exc
