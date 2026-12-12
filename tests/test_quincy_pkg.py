"""TDD test for the .quincy package format: a versioned, integrity-checked ZIP
transport over staged content, with a license sidecar and round-trip unpack."""
import hashlib
import json
import stat
import zipfile
from pathlib import Path

import pytest

from quincy_studio.packaging.quincy_pkg import PackageIntegrityError, pack, unpack, _FORMAT_VERSION


def _staged(tmp_path: Path) -> Path:
    src = tmp_path / "staged"
    (src / "cat0000").mkdir(parents=True)
    (src / "cat0000" / "01.ias").write_text("[{[P:/cat0000/S00.snd][B:]}]")
    (src / "Version.txt").write_text("117\n")
    return src


def test_pack_writes_manifest_and_roundtrips_names(tmp_path):
    dest = tmp_path / "card.quincy"
    pack(_staged(tmp_path), dest, title="Mačka",
         license={"license": "non-commercial", "provenance": "user-authored"})
    pkg = unpack(dest)
    assert pkg.manifest["title"] == "Mačka"
    assert pkg.manifest["format_version"] == _FORMAT_VERSION
    assert pkg.manifest["language"] == "sk"
    assert "cat0000/01.ias" in pkg.names()
    assert "Version.txt" in pkg.names()
    assert pkg.license["license"] == "non-commercial"


def test_integrity_verifies_and_detects_tampering(tmp_path):
    dest = tmp_path / "card.quincy"
    pack(_staged(tmp_path), dest, title="Mačka")
    assert unpack(dest).verify_integrity() is True

    # Rebuild the zip with every metadata file verbatim but ONE byte of the ias
    # content changed; integrity must then fail.
    with zipfile.ZipFile(dest) as zin:
        names = zin.namelist()
        payload = {n: zin.read(n) for n in names}
    content = payload["cat0000/01.ias"]
    payload["cat0000/01.ias"] = content[:-1] + (b"X" if content[-1:] != b"X" else b" ")
    tampered = tmp_path / "tampered.quincy"
    with zipfile.ZipFile(tampered, "w") as zout:
        for name in names:
            zout.writestr(name, payload[name])
    assert unpack(tampered).verify_integrity() is False


def _pack_a_card(tmp_path: Path) -> Path:
    src = tmp_path / "s"
    (src / "cat0000").mkdir(parents=True)
    (src / "cat0000" / "01.ias").write_text("x")
    dest = tmp_path / "base.quincy"
    pack(src, dest, title="T")
    return dest


def _zip_with_manifest_version(src_zip: Path, dest: Path, version: str) -> Path:
    # Re-zip a packed file but rewrite manifest.json with a different version,
    # keeping every other member (incl. integrity.sha256) verbatim.
    import json
    with zipfile.ZipFile(src_zip) as zin:
        members = {n: zin.read(n) for n in zin.namelist()}
    members["manifest.json"] = json.dumps({
        "format_version": version, "id": "x", "title": "T",
        "language": "sk", "file_count": 1,
        "created_utc": "2026-01-01T00:00:00+00:00",
    }).encode()
    with zipfile.ZipFile(dest, "w") as zout:
        for name, data in members.items():
            zout.writestr(name, data)
    return dest


def test_unpack_older_format_version_is_backward_compatible(tmp_path):
    dest = _zip_with_manifest_version(
        _pack_a_card(tmp_path), tmp_path / "old.quincy", "0.9")
    pkg = unpack(dest)
    assert pkg.manifest["format_version"] == "0.9"
    assert "cat0000/01.ias" in pkg.names()


def test_verify_integrity_false_when_integrity_missing(tmp_path):
    # Build a zip with manifest + content but NO integrity.sha256.
    src = tmp_path / "s"
    (src / "cat0000").mkdir(parents=True)
    (src / "cat0000" / "01.ias").write_text("x")
    dest = tmp_path / "noint.quincy"
    with zipfile.ZipFile(dest, "w") as z:
        z.write(src / "cat0000" / "01.ias", "cat0000/01.ias")
        z.writestr("manifest.json", '{"format_version":"1.0","title":"T"}')
    assert unpack(dest).verify_integrity() is False


def test_verify_integrity_detects_extra_unsigned_file(tmp_path):
    # A zip that keeps every recorded file matching but ADDS an unsigned content
    # member must not verify -- integrity covers the whole content set, not just
    # the listed files.
    dest = tmp_path / "card.quincy"
    pack(_staged(tmp_path), dest, title="Mačka")
    with zipfile.ZipFile(dest) as zin:
        names = zin.namelist()
        payload = {n: zin.read(n) for n in names}
    payload["evil/extra.txt"] = b"Injected alongside matching files."
    forged = tmp_path / "forged.quincy"
    with zipfile.ZipFile(forged, "w") as zout:
        for name, data in payload.items():
            zout.writestr(name, data)
    assert unpack(forged).verify_integrity() is False


def test_unpack_raises_on_corrupt_metadata(tmp_path):
    from quincy_studio.packaging.quincy_pkg import PackageIntegrityError

    dest = tmp_path / "bad.quincy"
    with zipfile.ZipFile(dest, "w") as z:
        z.writestr("manifest.json", "{ not valid json")
        z.writestr("cat0000/01.ias", "x")
    with pytest.raises(PackageIntegrityError):
        unpack(dest)


def test_unpack_wraps_unreadable_zip_as_package_error(tmp_path):
    invalid = tmp_path / "invalid.quincy"
    invalid.write_bytes(b"truncated ZIP")
    with pytest.raises(PackageIntegrityError, match="invalid.quincy"):
        unpack(invalid)


def test_verified_archive_can_read_checked_content(tmp_path):
    package = unpack(_pack_a_card(tmp_path))
    with package.verified_archive() as archive:
        assert archive.read("cat0000/01.ias") == b"x"


@pytest.mark.parametrize("name, mode", [
    ("../outside.txt", stat.S_IFREG),
    ("cat0000\\outside.txt", stat.S_IFREG),
    ("cat0000/nul .txt", stat.S_IFREG),
    ("cat0000/link.txt", stat.S_IFLNK),
    ("CAT0000/extra.txt", stat.S_IFREG),
    ("cat0000/01.ias/extra.txt", stat.S_IFREG),
])
def test_verified_archive_rejects_unsafe_members_even_with_valid_hashes(tmp_path, name, mode):
    path = _pack_a_card(tmp_path)
    with zipfile.ZipFile(path) as source:
        entries = {item: source.read(item) for item in source.namelist()}
    data = b"../outside.txt"
    hashes = json.loads(entries["integrity.sha256"])
    hashes[name] = hashlib.sha256(data).hexdigest()
    entries["integrity.sha256"] = json.dumps(hashes).encode()
    with zipfile.ZipFile(path, "w") as archive:
        for item, payload in entries.items():
            archive.writestr(item, payload)
        info = zipfile.ZipInfo(name)
        info.create_system = 3
        info.external_attr = (mode | 0o644) << 16
        archive.writestr(info, data)

    with pytest.raises(PackageIntegrityError, match="member"):
        with unpack(path).verified_archive():
            pytest.fail("Unsafe members were exposed")
