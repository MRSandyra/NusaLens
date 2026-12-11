from pathlib import Path
import sys

from cryptography.exceptions import InvalidTag
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_local_restore import decrypt, encrypt, recheck_name


def test_backup_round_trip_and_tampering(tmp_path):
    plain, encrypted, restored, tampered = [tmp_path / name for name in ["plain", "encrypted", "restored", "bad"]]
    plain.write_bytes(b"unit test backup" * 100)
    encrypt(plain, encrypted, b"x" * 32)
    decrypt(encrypted, restored, b"x" * 32)
    assert plain.read_bytes() == restored.read_bytes()
    with pytest.raises(InvalidTag):
        decrypt(encrypted, tampered, b"x" * 32, corrupt_tag=True)


def test_restore_target_must_be_a_new_drill_database():
    assert recheck_name("nusalens_restore_012345abcdef")
    for target in ["nusalens", "postgres", "nusalens_restore_", "nusalens_restore_../../data", "nusalens_restore_012345abcdeg"]:
        assert not recheck_name(target)
