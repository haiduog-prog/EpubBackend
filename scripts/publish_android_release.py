#!/usr/bin/env python3
"""Publish an Android APK for the in-app updater (stdlib only, does not import `app`).

Chạy trên VPS, trong thư mục repo. Mặc định ghi vào <repo>/storage/releases/android,
thư mục này được mount vào container tại /app/storage.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RELEASES_DIR = REPO_ROOT / "storage" / "releases" / "android"
_APK_FILE_RE = re.compile(r"^app-(?P<name>[A-Za-z0-9._-]+)-(?P<code>\d+)\.apk$")


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Publish an Android APK release.")
    p.add_argument("apk", help="Path to the signed APK")
    p.add_argument("--version-code", type=int, required=True)
    p.add_argument("--version-name", required=True)
    p.add_argument("--min-supported-code", type=int, default=None)
    group = p.add_mutually_exclusive_group()
    group.add_argument("--changelog", default=None)
    group.add_argument("--changelog-file", default=None)
    p.add_argument("--releases-dir", default=None)
    p.add_argument("--keep", type=int, default=3)
    p.add_argument("--force", action="store_true", help="Allow version_code <= current (rollback)")
    return p


def _atomic_write_bytes(dest: Path, data: bytes) -> None:
    fd, tmp = tempfile.mkstemp(prefix=dest.name + ".", suffix=".tmp", dir=str(dest.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, dest)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _read_previous(manifest_path: Path) -> Optional[dict]:
    if not manifest_path.is_file():
        return None
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _prune(releases_dir: Path, keep: int, current_name: str) -> list[str]:
    found: list[tuple[int, str]] = []
    for entry in releases_dir.iterdir():
        match = _APK_FILE_RE.match(entry.name)
        if match and entry.is_file():
            found.append((int(match.group("code")), entry.name))
    found.sort(reverse=True)
    removed: list[str] = []
    for _code, name in found[max(keep, 1):]:
        if name == current_name:
            continue
        (releases_dir / name).unlink()
        removed.append(name)
    return removed


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _build_parser().parse_args(argv)

    def fail(msg: str) -> int:
        print(f"Error: {msg}", file=sys.stderr)
        return 1

    apk = Path(args.apk)
    if not apk.is_file():
        return fail(f"APK not found: {apk}")
    if apk.suffix.lower() != ".apk":
        return fail("File must end with .apk")
    with apk.open("rb") as fh:
        if fh.read(4) != b"PK\x03\x04":
            return fail("File is not a valid APK (missing ZIP signature)")
    if args.version_code <= 0:
        return fail("--version-code must be a positive integer")
    if args.keep < 1:
        return fail("--keep must be at least 1")

    safe_name = re.sub(r"[^A-Za-z0-9._-]", "-", args.version_name).strip("-.")
    if not safe_name:
        return fail("--version-name has no usable characters")

    changelog = args.changelog or ""
    if args.changelog_file:
        try:
            changelog = Path(args.changelog_file).read_text(encoding="utf-8").strip()
        except OSError as exc:
            return fail(f"Cannot read changelog file: {exc}")

    releases_dir = Path(args.releases_dir) if args.releases_dir else DEFAULT_RELEASES_DIR
    releases_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = releases_dir / "latest.json"

    previous = _read_previous(manifest_path)
    prev_code = previous.get("version_code") if previous else None
    if isinstance(prev_code, int) and args.version_code <= prev_code and not args.force:
        return fail(
            f"version_code {args.version_code} <= current {prev_code}. Use --force to roll back."
        )

    min_supported = args.min_supported_code
    if min_supported is None:
        prev_min = previous.get("min_supported_code") if previous else None
        min_supported = prev_min if isinstance(prev_min, int) and not isinstance(prev_min, bool) else 0
    if min_supported < 0 or min_supported > args.version_code:
        return fail("min_supported_code must be between 0 and version_code")

    target_name = f"app-{safe_name}-{args.version_code}.apk"
    target = releases_dir / target_name
    fd, tmp_name = tempfile.mkstemp(prefix=target_name + ".", suffix=".tmp", dir=str(releases_dir))
    os.close(fd)
    try:
        shutil.copyfile(apk, tmp_name)
        os.replace(tmp_name, target)
    except BaseException:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise

    manifest = {
        "version_code": args.version_code,
        "version_name": args.version_name,
        "min_supported_code": min_supported,
        "file": target_name,
        "sha256": _sha256_of(target),
        "size": target.stat().st_size,
        "changelog": changelog,
        "released_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    _atomic_write_bytes(
        manifest_path,
        (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
    )

    removed = _prune(releases_dir, args.keep, target_name)

    print(f"Published {target_name} (version_code={args.version_code}, version_name={args.version_name})")
    print(f"  sha256: {manifest['sha256']}")
    print(f"  size:   {manifest['size']} bytes")
    print(f"  min_supported_code: {min_supported}")
    print(f"  dir:    {releases_dir}")
    if removed:
        print(f"  pruned: {', '.join(removed)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
