"""Best-effort reader for package / versionCode / versionName in an APK (stdlib only).

Parses the binary AndroidManifest.xml (Android binary XML, "AXML"). Any problem
yields None; this module never raises from `read_apk_version`.

The string pool is decoded lazily (only the indices the `<manifest>` element
needs) and every slice is bounded by the pool chunk, so a hostile APK cannot make
the parser allocate much memory.
"""
from __future__ import annotations

import struct
import zipfile
from pathlib import Path
from typing import NamedTuple, Optional

_MAX_MANIFEST_BYTES = 16 * 1024 * 1024
_MAX_POOL_STRINGS = 1_000_000
_MAX_DECODED_BYTES = 1024 * 1024  # total budget for decoded strings
_MAX_CHUNKS_SCANNED = 10_000
_MAX_ATTRS = 256

_CHUNK_XML = 0x0003
_CHUNK_STRING_POOL = 0x0001
_CHUNK_START_ELEMENT = 0x0102
_UTF8_FLAG = 0x100

_TYPE_STRING = 0x03
_TYPE_INT_DEC = 0x10
_TYPE_INT_HEX = 0x11


class ApkInfo(NamedTuple):
    package: Optional[str]
    version_code: Optional[int]
    version_name: Optional[str]


class _Bad(Exception):
    """Malformed or over-budget AXML."""


class _StringPool:
    def __init__(self, data: bytes, start: int, header_size: int, chunk_size: int) -> None:
        count, _style_count, flags, strings_start, _styles_start = struct.unpack_from(
            "<IIIII", data, start + 8
        )
        if count > _MAX_POOL_STRINGS:
            raise _Bad("string pool too large")
        self.data = data
        self.chunk_end = start + chunk_size
        offsets_pos = start + header_size
        if offsets_pos + 4 * count > self.chunk_end:
            raise _Bad("offset table out of range")
        self.offsets = struct.unpack_from(f"<{count}I", data, offsets_pos)
        self.base = start + strings_start
        self.is_utf8 = bool(flags & _UTF8_FLAG)
        self.cache: dict[int, str] = {}
        self.budget = _MAX_DECODED_BYTES

    def __len__(self) -> int:
        return len(self.offsets)

    def _len8(self, pos: int) -> tuple[int, int]:
        if pos + 1 > self.chunk_end:
            raise _Bad("length out of range")
        first = self.data[pos]
        if first & 0x80:
            if pos + 2 > self.chunk_end:
                raise _Bad("length out of range")
            return ((first & 0x7F) << 8) | self.data[pos + 1], pos + 2
        return first, pos + 1

    def _len16(self, pos: int) -> tuple[int, int]:
        if pos + 2 > self.chunk_end:
            raise _Bad("length out of range")
        (first,) = struct.unpack_from("<H", self.data, pos)
        if first & 0x8000:
            if pos + 4 > self.chunk_end:
                raise _Bad("length out of range")
            (second,) = struct.unpack_from("<H", self.data, pos + 2)
            return ((first & 0x7FFF) << 16) | second, pos + 4
        return first, pos + 2

    def get(self, idx: int) -> Optional[str]:
        if not 0 <= idx < len(self.offsets):
            return None
        cached = self.cache.get(idx)
        if cached is not None:
            return cached
        pos = self.base + self.offsets[idx]
        if pos >= self.chunk_end:
            raise _Bad("string offset out of range")
        if self.is_utf8:
            _chars, pos = self._len8(pos)
            nbytes, pos = self._len8(pos)
            codec = "utf-8"
        else:
            nchars, pos = self._len16(pos)
            nbytes = nchars * 2
            codec = "utf-16-le"
        if nbytes > self.chunk_end - pos:
            raise _Bad("string longer than the pool")
        self.budget -= nbytes
        if self.budget < 0:
            raise _Bad("decoded string budget exceeded")
        text = self.data[pos:pos + nbytes].decode(codec, errors="replace")
        self.cache[idx] = text
        return text


def _parse_axml(data: bytes) -> Optional[ApkInfo]:
    xml_type, _hdr, _size = struct.unpack_from("<HHI", data, 0)
    if xml_type != _CHUNK_XML:
        return None
    pos = 8
    pool: Optional[_StringPool] = None
    scanned = 0
    while pos + 8 <= len(data) and scanned < _MAX_CHUNKS_SCANNED:
        scanned += 1
        chunk_type, header_size, chunk_size = struct.unpack_from("<HHI", data, pos)
        if chunk_size < 8 or pos + chunk_size > len(data):
            return None
        if chunk_type == _CHUNK_STRING_POOL:
            pool = _StringPool(data, pos, header_size, chunk_size)
        elif chunk_type == _CHUNK_START_ELEMENT and pool is not None:
            chunk_end = pos + chunk_size
            ext = pos + header_size
            _ns, name_idx, attr_start, attr_size, attr_count = struct.unpack_from("<iiHHH", data, ext)
            if pool.get(name_idx) == "manifest":
                if attr_size < 20 or attr_count > _MAX_ATTRS:
                    return None
                attrs = ext + attr_start
                if attrs + attr_count * attr_size > chunk_end:
                    return None
                package: Optional[str] = None
                code: Optional[int] = None
                name: Optional[str] = None
                for i in range(attr_count):
                    base = attrs + i * attr_size
                    _ans, attr_name_idx, raw_idx, _vsize, _res0, data_type, value = struct.unpack_from(
                        "<iiiHBBI", data, base
                    )
                    attr_name = pool.get(attr_name_idx)
                    if attr_name == "versionCode":
                        if data_type in (_TYPE_INT_DEC, _TYPE_INT_HEX):
                            code = value
                    elif attr_name in ("versionName", "package"):
                        text: Optional[str] = None
                        if data_type == _TYPE_STRING:
                            text = pool.get(raw_idx if raw_idx >= 0 else value)
                        if attr_name == "versionName":
                            name = text
                        else:
                            package = text
                return ApkInfo(package, code, name)
        pos += chunk_size
    return None


def read_apk_version(apk_path: Path) -> Optional[ApkInfo]:
    """Return ApkInfo(package, version_code, version_name) from the APK manifest.

    Each field is None when it could not be read independently; the whole result is
    None when the manifest is missing or not parseable.
    """
    try:
        with zipfile.ZipFile(apk_path) as zf:
            info = zf.getinfo("AndroidManifest.xml")
            if info.file_size > _MAX_MANIFEST_BYTES:
                return None
            data = zf.read(info)
        result = _parse_axml(data)
        if result is None:
            return None
        code = result.version_code if result.version_code and result.version_code > 0 else None
        return ApkInfo(result.package, code, result.version_name)
    except Exception:  # noqa: BLE001 - best effort by contract
        return None
