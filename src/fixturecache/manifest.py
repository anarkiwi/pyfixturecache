"""Portable fixture declarations."""

import hashlib
import re
import tomllib
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

import tomli_w


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validate(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
        raise ValueError(f"Expected lowercase SHA-256, got {value!r}")
    return value


@dataclass(frozen=True)
class Entry:
    sha256: str
    filename: str | None = None
    sources: tuple[str, ...] = ()
    archive: str | None = None
    archive_sha256: str | None = None
    member: str | None = None

    def __post_init__(self):
        validate(self.sha256)
        if not isinstance(self.sources, (list, tuple)):
            raise ValueError("sources must be an array")
        object.__setattr__(self, "sources", tuple(self.sources))
        fields = (self.archive, self.archive_sha256, self.member)
        if any(v is not None for v in fields):
            if not all(isinstance(v, str) and v for v in fields):
                raise ValueError(
                    "archive, archive_sha256 and member must be supplied together"
                )
            validate(self.archive_sha256)
        for url in (*self.sources, *([self.archive] if self.archive else [])):
            if (
                not isinstance(url, str)
                or urlsplit(url).scheme not in ("http", "https")
                or not urlsplit(url).hostname
            ):
                raise ValueError(f"Expected HTTP(S) URL, got {url!r}")
        if self.filename is not None and (
            not isinstance(self.filename, str)
            or self.filename in ("", ".", "..")
            or Path(self.filename).name != self.filename
        ):
            raise ValueError("Expected a filename")

    @classmethod
    def from_file(cls, path, sources=()):
        return cls(digest(path), Path(path).name, sources)


class Manifest(dict):
    @classmethod
    def load(cls, path):
        with Path(path).open("rb") as stream:
            data = tomllib.load(stream)
        if set(data) != {"fixtures"} or not isinstance(data["fixtures"], dict):
            raise ValueError("Expected a [fixtures] table")
        try:
            return cls(
                (name, Entry(**fields)) for name, fields in data["fixtures"].items()
            )
        except TypeError as exc:
            raise ValueError(f"Invalid fixture declaration: {exc}") from exc

    def save(self, path):
        rows = {
            key: {k: v for k, v in asdict(entry).items() if v is not None and v != ()}
            for key, entry in self.items()
        }
        data = tomli_w.dumps({"fixtures": rows})
        with NamedTemporaryFile(dir=Path(path).parent, delete=False) as out:
            tmp = Path(out.name)
            try:
                out.write(data.encode())
                out.flush()
                tmp.replace(path)
            finally:
                tmp.unlink(missing_ok=True)
