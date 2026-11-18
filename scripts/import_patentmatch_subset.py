"""Import a hash-pinned official test ZIP; optionally download via its public share."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from patent_agent.patentmatch import ARCHIVE_SHA256, digest, import_archive


def download_archive(destination: Path) -> None:
    # Only this explicit importer accesses the public distribution; research and
    # evaluation commands do not search/download external data. Never log tokens.
    if destination.exists():
        raise ValueError("Archive already exists")
    request = Request("https://my.hidrive.com/api/share/token", data=b"id=rwfam92omy")
    with urlopen(request, timeout=30) as response:
        token = json.load(response)["access_token"]
    request = Request("https://my.hidrive.com/api/file?path=%2Fpatentmatch_test_ultrabalanced.zip",
                      headers={"Authorization": "Bearer " + token})
    with urlopen(request, timeout=30) as response:
        raw = response.read(30 * 1024 * 1024 + 1)
    if len(raw) > 30 * 1024 * 1024 or digest(raw) != ARCHIVE_SHA256:
        raise ValueError("Downloaded archive size/hash mismatch")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("xb") as stream:
        stream.write(raw)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ROOT / "artifacts/patentmatch_test_ultrabalanced.zip")
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "data/patentmatch_small")
    parser.add_argument("--query-count", type=int, default=12)
    args = parser.parse_args()
    if args.download:
        if not args.archive.resolve().is_relative_to((ROOT / "artifacts").resolve()):
            parser.error("Downloaded archives must stay in ignored artifacts/")
        download_archive(args.archive)
    manifest = import_archive(args.archive, args.output_dir, args.query_count)
    print(f"Imported {manifest['query_count']} claims and {manifest['pair_count']} pairs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
