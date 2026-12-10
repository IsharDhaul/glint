"""`read_member` returns what `ZipFile.read` returns, for every member, on every layout."""

import warnings
import zipfile
from pathlib import Path

import pytest

from glint.filingtext import zipmember
from glint.filingtext.zipmember import read_member

PAYLOADS = {
    "CIK0000320193.json": b'{"cik": "320193", "name": "Apple Inc."}' * 50,
    "CIK0000320193-submissions-001.json": b'{"filingDate": []}',
    "xCIK0000796343.json": b"suffix trap",  # ends with another member's name
    "CIK0000796343.json": b"",  # an empty member
    "nested/CIK0000001.json": bytes(range(256)) * 40,
}


def _write(path: Path, *, comment: bytes = b"") -> Path:
    """Deflated and stored members alternately; `comment` is the first entry's own comment, which
    sits inside the central directory."""
    with zipfile.ZipFile(path, "w") as zf:
        for i, (name, data) in enumerate(PAYLOADS.items()):
            info = zipfile.ZipInfo(name, (2026, 12, 4, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED if i % 2 == 0 else zipfile.ZIP_STORED
            info.comment = comment if i == 0 else b""
            zf.writestr(info, data)
    return path


def _agrees(path: Path, extra_names: tuple[str, ...] = ("CIK9999999999.json", "CIK0000320193")):
    with zipfile.ZipFile(path) as zf:
        names = {i.filename for i in zf.infolist()}
        for name in names:
            assert read_member(path, name) == zf.read(name), name
    for name in extra_names:
        assert name not in names and read_member(path, name) is None


def _no_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_a: object) -> None:
        raise AssertionError("fell back to zipfile")

    monkeypatch.setattr(zipmember, "_read_with_zipfile", boom)


def test_plain_zip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _no_fallback(monkeypatch)
    _agrees(_write(tmp_path / "a.zip"))


def test_an_entry_comment_naming_a_member_is_not_a_match(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _no_fallback(monkeypatch)
    _agrees(_write(tmp_path / "a.zip", comment=b"CIK9999999999.json"))


def test_zip64_end_record_and_extra_fields(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """SEC's file has a zip64 end record (over 65,535 entries); the limits are lowered here so a
    small archive carries one, and zip64 sizes and offsets in every entry."""
    monkeypatch.setattr(zipfile, "ZIP_FILECOUNT_LIMIT", 2)
    monkeypatch.setattr(zipfile, "ZIP64_LIMIT", 8)
    path = _write(tmp_path / "z64.zip")
    monkeypatch.undo()
    raw = path.read_bytes()
    assert b"PK\x06\x06" in raw and b"PK\x06\x07" in raw
    _no_fallback(monkeypatch)
    _agrees(path)


def test_duplicate_names_take_the_last_entry_like_zipfile(tmp_path: Path) -> None:
    path = tmp_path / "dup.zip"
    with warnings.catch_warnings(), zipfile.ZipFile(path, "w") as zf:
        warnings.simplefilter("ignore")  # zipfile warns on a duplicate name
        zf.writestr("CIK1.json", b"first")
        zf.writestr("CIK1.json", b"second")
    assert read_member(path, "CIK1.json") == b"second"


def test_what_it_does_not_handle_goes_to_zipfile(tmp_path: Path) -> None:
    path = _write(tmp_path / "a.zip")
    calls: list[str] = []
    real = zipmember._read_with_zipfile  # pyright: ignore[reportPrivateUsage]

    def spy(p: Path, member: str) -> bytes | None:
        calls.append(member)
        return real(p, member)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(zipmember, "_read_with_zipfile", spy)
        assert read_member(path, "naïve.json") is None  # not ASCII
        bz = tmp_path / "bz.zip"
        with zipfile.ZipFile(bz, "w", zipfile.ZIP_BZIP2) as zf:
            zf.writestr("CIK1.json", b"bzip2")
        assert read_member(bz, "CIK1.json") == b"bzip2"  # neither stored nor deflated
        prepended = tmp_path / "pre.zip"
        prepended.write_bytes(b"#!/bin/sh\n" + path.read_bytes())  # offsets shifted
        assert read_member(prepended, "CIK0000320193.json") == PAYLOADS["CIK0000320193.json"]
    assert calls == ["naïve.json", "CIK1.json", "CIK0000320193.json"]


def test_a_damaged_member_fails_like_zipfile(tmp_path: Path) -> None:
    path = tmp_path / "a.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("CIK1.json", b"stored bytes", zipfile.ZIP_STORED)
    raw = path.read_bytes()
    path.write_bytes(raw.replace(b"stored bytes", b"stored bytez", 1))
    with pytest.raises(zipfile.BadZipFile):
        read_member(path, "CIK1.json")
    empty = tmp_path / "empty.zip"
    empty.write_bytes(b"")
    with pytest.raises(zipfile.BadZipFile):
        read_member(empty, "CIK1.json")
