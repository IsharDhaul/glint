"""One member of a large zip, read without parsing the whole central directory.

`zipfile.ZipFile` builds a `ZipInfo` for every entry when it opens an archive. SEC's bulk
`submissions.zip` has about a million, so opening it took 5 to 15 s, on every filing-text request,
to read one company's index of about 160 KB (fix/filing-text-latency). Here the central directory
is searched for the member's name as bytes (memory-mapped, about 20 ms for 88 MB), and only that
entry and its local header are parsed.

The bytes returned are the ones `ZipFile.read` returns: the same entry (the last one of that name,
as `zipfile` picks), decompressed and CRC-checked. Anything this reader doesn't handle (an
encrypted entry, a method other than stored or deflate, a multi-disk archive, an end record it
can't place) falls back to `zipfile`, which is slow but complete.
"""

import mmap
import struct
import zipfile
import zlib
from pathlib import Path

_EOCD = b"PK\x05\x06"
_EOCD_SIZE = 22
_ZIP64_LOCATOR = b"PK\x06\x07"
_ZIP64_LOCATOR_SIZE = 20
_ZIP64_EOCD = b"PK\x06\x06"
_CENTRAL = b"PK\x01\x02"
_CENTRAL_SIZE = 46
_LOCAL = b"PK\x03\x04"
_LOCAL_SIZE = 30
_ZIP64_EXTRA = 0x0001
_U32_MAX = 0xFFFFFFFF
_U16_MAX = 0xFFFF
_STORED, _DEFLATED = 0, 8
_ENCRYPTED = 0x1


class _UnhandledError(Exception):
    """The archive needs something only `zipfile` does: fall back to it."""


def _central_directory(mm: mmap.mmap) -> tuple[int, int]:
    """(offset, size) of the central directory, from the end record (zip64 when present)."""
    size = len(mm)
    eocd = mm.rfind(_EOCD, max(0, size - _EOCD_SIZE - _U16_MAX), size)
    if eocd < 0:
        raise _UnhandledError("no end of central directory record")
    disk, cd_disk, _, _, cd_size, cd_offset, _ = struct.unpack(
        "<HHHHIIH", mm[eocd + 4 : eocd + _EOCD_SIZE]
    )
    locator = eocd - _ZIP64_LOCATOR_SIZE
    if locator >= 0 and mm[locator : locator + 4] == _ZIP64_LOCATOR:
        _, z64_offset, disks = struct.unpack("<IQI", mm[locator + 4 : locator + 20])
        if disks > 1 or mm[z64_offset : z64_offset + 4] != _ZIP64_EOCD:
            raise _UnhandledError("multi-disk or misplaced zip64 end record")
        disk, cd_disk = struct.unpack("<II", mm[z64_offset + 16 : z64_offset + 24])
        cd_size, cd_offset = struct.unpack("<QQ", mm[z64_offset + 40 : z64_offset + 56])
    if disk != 0 or cd_disk != 0:
        raise _UnhandledError("multi-disk archive")
    if mm[cd_offset : cd_offset + 4] != _CENTRAL:
        raise _UnhandledError("central directory not where the end record says (prepended data?)")
    return cd_offset, cd_size


def _zip64_extra(extra: bytes, usize: int, csize: int, offset: int) -> tuple[int, int, int]:
    """Replace the 32-bit fields that are 0xFFFFFFFF by the zip64 extra field's values."""
    i = 0
    while i + 4 <= len(extra):
        tag, n = struct.unpack("<HH", extra[i : i + 4])
        if tag == _ZIP64_EXTRA:
            values = iter(struct.unpack(f"<{n // 8}Q", extra[i + 4 : i + 4 + n // 8 * 8]))
            usize = next(values) if usize == _U32_MAX else usize
            csize = next(values) if csize == _U32_MAX else csize
            offset = next(values) if offset == _U32_MAX else offset
            return usize, csize, offset
        i += 4 + n
    raise _UnhandledError("zip64 sizes without a zip64 extra field")


def _find(mm: mmap.mmap, name: bytes, cd_offset: int, cd_size: int) -> int | None:
    """Offset of the last central directory header naming `name` exactly."""
    found: int | None = None
    end = cd_offset + cd_size
    at = mm.find(name, cd_offset, end)
    while at >= 0:
        header = at - _CENTRAL_SIZE
        if header >= cd_offset and mm[header : header + 4] == _CENTRAL:
            (nlen,) = struct.unpack("<H", mm[header + 28 : header + 30])
            if nlen == len(name):
                found = header
        at = mm.find(name, at + 1, end)
    return found


def _read_entry(mm: mmap.mmap, header: int, name: bytes) -> bytes:
    (flags, method, _, _, crc, csize, usize, nlen, elen) = struct.unpack(
        "<HHHHIIIHH", mm[header + 8 : header + 32]
    )
    (offset,) = struct.unpack("<I", mm[header + 42 : header + 46])
    if flags & _ENCRYPTED or method not in (_STORED, _DEFLATED):
        raise _UnhandledError("encrypted or not stored/deflated")
    if _U32_MAX in (usize, csize, offset):
        extra_at = header + _CENTRAL_SIZE + nlen
        usize, csize, offset = _zip64_extra(mm[extra_at : extra_at + elen], usize, csize, offset)
    if mm[offset : offset + 4] != _LOCAL:
        raise zipfile.BadZipFile(f"bad local file header for {name!r}")
    lnlen, lelen = struct.unpack("<HH", mm[offset + 26 : offset + 30])
    if mm[offset + _LOCAL_SIZE : offset + _LOCAL_SIZE + lnlen] != name:
        raise zipfile.BadZipFile(f"local header names another file than {name!r}")
    start = offset + _LOCAL_SIZE + lnlen + lelen
    raw = mm[start : start + csize]
    data = raw if method == _STORED else zlib.decompress(raw, -zlib.MAX_WBITS)
    if len(data) != usize or zlib.crc32(data) != crc:
        raise zipfile.BadZipFile(f"bad CRC-32 or size for {name!r}")
    return data


def _read_with_zipfile(zip_path: Path, member: str) -> bytes | None:
    with zipfile.ZipFile(zip_path) as zf:
        try:
            return zf.read(member)
        except KeyError:
            return None


def read_member(zip_path: Path, member: str) -> bytes | None:
    """`member`'s bytes, or None when the archive has no member of that name."""
    try:
        name = member.encode("ascii")  # SEC's names are ASCII; others go through zipfile
    except UnicodeEncodeError:
        return _read_with_zipfile(zip_path, member)
    with zip_path.open("rb") as fh:
        if zip_path.stat().st_size == 0:
            raise zipfile.BadZipFile(f"{zip_path} is empty")
        with mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as mm:
            try:
                cd_offset, cd_size = _central_directory(mm)
                header = _find(mm, name, cd_offset, cd_size)
                return None if header is None else _read_entry(mm, header, name)
            except _UnhandledError:
                pass
    return _read_with_zipfile(zip_path, member)
