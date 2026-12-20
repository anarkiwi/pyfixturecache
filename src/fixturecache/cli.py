"""Manage hash-pinned fixture manifests and local objects."""

import argparse
import shutil
import sys
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory

from tqdm import tqdm

from .manifest import Entry, Manifest, validate
from .store import Cache, MissingFixture


def _parser():
    parser = argparse.ArgumentParser(prog="fixturecache", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("import", help="verify and ingest a cache bundle").add_argument(
        "bundle", type=Path
    )
    for name, help_text in (
        ("add", "register and cache a local file"),
        ("prime", "populate from a local file or directory"),
        ("fetch", "resolve all entries"),
        ("verify", "check cached objects without downloading"),
        ("missing", "list missing or corrupt entries"),
        ("path", "print the cached object path"),
        ("export", "bundle cached objects as tar.gz"),
    ):
        sub = commands.add_parser(name, help=help_text)
        sub.add_argument("manifest", type=Path)
        if name == "add":
            sub.add_argument("--id", required=True)
            sub.add_argument("--file", type=Path, required=True)
            sub.add_argument("--url", action="append", default=[])
        elif name == "prime":
            sub.add_argument("id", nargs="?")
            sub.add_argument("file", type=Path, nargs="?")
            sub.add_argument("--from-dir", type=Path)
        elif name == "path":
            sub.add_argument("id")
        elif name == "export":
            sub.add_argument("--output", type=Path, required=True)
    return parser


def _bundle(cache, manifest, output):
    hashes = {entry.sha256 for entry in manifest.values()}
    with TemporaryDirectory(dir=output.parent) as directory:
        temp = Path(directory) / "bundle"
        with tarfile.open(str(temp), "w|gz") as archive:
            for digest in tqdm(sorted(hashes), desc="Export"):
                path = cache.get(digest)
                if path is None:
                    raise MissingFixture(digest)
                archive.add(path, arcname=digest, recursive=False)
        temp.replace(output)


def _ingest(cache, bundle):
    with (
        TemporaryDirectory(dir=cache.root) as directory,
        tarfile.open(bundle, "r|gz") as archive,
    ):
        temp = Path(directory) / "object"
        for member in tqdm(archive, desc="Import"):
            if not member.isfile():
                raise ValueError(f"Invalid bundle member: {member.name!r}")
            validate(member.name)
            with archive.extractfile(member) as source, temp.open("wb") as target:
                shutil.copyfileobj(source, target)
            cache.install(temp, member.name)


def _check(cache, manifest, action):
    if action == "fetch":
        cache.prime_sources(manifest)
    failures = 0
    for name, entry in tqdm(manifest.items(), desc=action):
        try:
            if action == "fetch":
                cache.resolve(entry)
            elif cache.get(entry.sha256) is None:
                raise MissingFixture(entry.sha256)
        except MissingFixture as exc:
            failures += 1
            if action == "missing":
                print(name)
            else:
                print(f"{name}: {exc}", file=sys.stderr)
    return int(bool(failures))


def _run(args, cache):
    if args.command == "import":
        _ingest(cache, args.bundle)
        return 0
    if args.command == "add":
        manifest = (
            Manifest.load(args.manifest) if args.manifest.exists() else Manifest()
        )
        if args.id in manifest:
            raise ValueError(f"Already registered: {args.id}")
        entry = Entry.from_file(args.file, sources=tuple(args.url))
        cache.put_file(args.file, expected_sha256=entry.sha256)
        manifest[args.id] = entry
        manifest.save(args.manifest)
        return 0
    manifest = Manifest.load(args.manifest)
    if args.command == "export":
        _bundle(cache, manifest, args.output)
        return 0
    if args.command == "path":
        path = cache.get(manifest[args.id].sha256)
        if path is None:
            raise MissingFixture(args.id)
        print(path)
        return 0
    if args.command == "prime":
        if args.from_dir and not args.id:
            cache.prime(manifest, args.from_dir)
        elif args.file and not args.from_dir:
            cache.put_file(args.file, expected_sha256=manifest[args.id].sha256)
            return 0
        else:
            raise ValueError("Specify ID FILE or --from-dir DIRECTORY")
    return _check(cache, manifest, args.command)


def main(argv=None):
    """Run a fixturecache command."""
    args = _parser().parse_args(argv)
    try:
        return _run(args, Cache())
    except (
        MissingFixture,
        KeyError,
        OSError,
        ValueError,
        tarfile.TarError,
        EOFError,
    ) as exc:
        print(f"fixturecache: {exc}", file=sys.stderr)
        return 1
