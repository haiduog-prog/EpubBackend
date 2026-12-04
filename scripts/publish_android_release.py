#!/usr/bin/env python3
"""Publish an Android APK for the in-app updater (no third-party dependencies).

Chạy trên VPS, trong thư mục repo. Mặc định ghi vào <repo>/storage/releases/android,
thư mục này được mount vào container tại /app/storage.
Logic nằm ở app/modules/app_updates/release_store.py (dùng chung với trang quản trị).
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.modules.app_updates.release_store import ReleaseError, publish_release  # noqa: E402

DEFAULT_RELEASES_DIR = REPO_ROOT / "storage" / "releases" / "android"


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Publish an Android APK release.")
    p.add_argument("apk", help="Path to the signed APK")
    p.add_argument("--version-code", type=int, default=None, help="Default: read from the APK")
    p.add_argument("--version-name", default=None, help="Default: read from the APK")
    p.add_argument("--min-supported-code", type=int, default=None)
    group = p.add_mutually_exclusive_group()
    group.add_argument("--changelog", default=None)
    group.add_argument("--changelog-file", default=None)
    p.add_argument("--releases-dir", default=None)
    p.add_argument("--package", default=os.getenv("ANDROID_PACKAGE_NAME") or None, help="Expected applicationId (default: env ANDROID_PACKAGE_NAME)")
    p.add_argument("--fdroid-incoming", default=None, help="F-Droid incoming dir (default: env FDROID_INCOMING_DIR, else <repo>/fdroid/incoming if it exists)")
    p.add_argument("--keep", type=int, default=3)
    p.add_argument("--force", action="store_true", help="Allow version_code <= current (rollback)")
    return p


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

    changelog = args.changelog or ""
    if args.changelog_file:
        try:
            changelog = Path(args.changelog_file).read_text(encoding="utf-8").strip()
        except OSError as exc:
            return fail(f"Cannot read changelog file: {exc}")

    releases_dir = Path(args.releases_dir) if args.releases_dir else DEFAULT_RELEASES_DIR
    fdroid_dir_arg = args.fdroid_incoming or os.getenv("FDROID_INCOMING_DIR") or ""
    fdroid_dir = Path(fdroid_dir_arg) if fdroid_dir_arg else REPO_ROOT / "fdroid" / "incoming"
    fdroid_dir_opt = fdroid_dir if fdroid_dir.is_dir() else None
    fdroid_skipped = None
    if fdroid_dir_opt is not None and not args.package:
        fdroid_dir_opt = None
        fdroid_skipped = "ANDROID_PACKAGE_NAME chưa đặt (dùng --package hoặc biến môi trường)"
    fdroid_info: dict = {}
    pruned: list[str] = []
    try:
        manifest = publish_release(
            apk,
            releases_dir,
            version_code=args.version_code,
            version_name=args.version_name,
            min_supported_code=args.min_supported_code,
            changelog=changelog,
            keep=args.keep,
            force=args.force,
            pruned_out=pruned,
            expected_package=args.package,
            fdroid_incoming_dir=fdroid_dir_opt,
            fdroid_out=fdroid_info,
        )
    except ReleaseError as exc:
        return fail(str(exc))

    print(
        f"Published {manifest['file']} "
        f"(version_code={manifest['version_code']}, version_name={manifest['version_name']})"
    )
    print(f"  sha256: {manifest['sha256']}")
    print(f"  size:   {manifest['size']} bytes")
    print(f"  min_supported_code: {manifest['min_supported_code']}")
    print(f"  dir:    {releases_dir}")
    if fdroid_info.get("queued"):
        print(f"  fdroid: queued {fdroid_info['file']} (service fdroid will index it within ~20s)")
    elif fdroid_skipped:
        print(f"  fdroid: NOT queued: {fdroid_skipped}", file=sys.stderr)
    elif fdroid_info.get("error"):
        print(f"  fdroid: NOT queued: {fdroid_info['error']}", file=sys.stderr)
    if pruned:
        print(f"  pruned: {', '.join(pruned)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
