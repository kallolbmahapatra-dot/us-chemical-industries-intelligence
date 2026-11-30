"""PEM variables become private files; nothing about a certificate ever reaches a message."""

from __future__ import annotations

import base64
import os
import re
import stat
from pathlib import Path

import pytest

from cii.deploy.pem import MAX_CERTIFICATES, TARGETS, PemError, decode_pem, materialize_pem_files
from tests.helpers import TEST_CA_BUNDLE

_BLOCK = re.compile(r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", re.DOTALL)
_CERTS = _BLOCK.findall(Path(TEST_CA_BUNDLE).read_text(encoding="ascii"))
ONE = _CERTS[0]
TWO = ONE + "\n" + _CERTS[1]
CHAT_PEM, CHAT_PATH = "CII_IIT_CA_BUNDLE_PEM", "CII_IIT_CA_BUNDLE_PATH"
EMB_PEM, EMB_PATH = "CII_IIT_EMBEDDING_CA_BUNDLE_PEM", "CII_IIT_EMBEDDING_CA_BUNDLE_PATH"
DB_PEM, DB_PATH = "CII_DATABASE_SSL_ROOT_CERT_PEM", "CII_DATABASE_SSL_ROOT_CERT"
KEY_BLOCK = "-----BEGIN " + "PRIVATE KEY-----\nQUJD\n-----END " + "PRIVATE KEY-----"


def test_pem_text_is_written_to_a_private_file(tmp_path: Path) -> None:
    updates = materialize_pem_files({CHAT_PEM: ONE}, directory=tmp_path / "s")
    written = Path(updates[CHAT_PATH])
    assert written.read_text(encoding="ascii").count("BEGIN CERTIFICATE") == 1
    assert stat.S_IMODE(written.stat().st_mode) == 0o600
    assert stat.S_IMODE(written.parent.stat().st_mode) == 0o700


def test_chat_and_embedding_certificates_go_to_separate_files(tmp_path: Path) -> None:
    updates = materialize_pem_files({CHAT_PEM: ONE, EMB_PEM: TWO, DB_PEM: ONE}, directory=tmp_path)
    assert set(updates) == {CHAT_PATH, EMB_PATH, DB_PATH}
    assert len(set(updates.values())) == 3  # never one shared file
    assert Path(updates[EMB_PATH]).read_text(encoding="ascii").count("BEGIN CERTIFICATE") == 2


def test_base64_and_escaped_newline_forms_are_accepted(tmp_path: Path) -> None:
    encoded = base64.b64encode(ONE.encode("ascii")).decode("ascii")
    escaped = ONE.replace("\n", "\\n")
    for raw in (encoded, escaped, "  " + ONE + "\n\n"):
        assert decode_pem(CHAT_PEM, raw).startswith("-----BEGIN CERTIFICATE-----\n")


def test_nothing_is_written_when_no_variable_is_set(tmp_path: Path) -> None:
    target = tmp_path / "never"
    assert materialize_pem_files({"PATH": "/usr/bin"}, directory=target) == {}
    assert not target.exists()


@pytest.mark.parametrize(
    "raw",
    [
        KEY_BLOCK,  # a private key in a CA variable
        ONE + "\n" + KEY_BLOCK,  # a certificate with a key appended
        "not pem and not base64 !!",
        "-----BEGIN CERTIFICATE-----\n!!!!\n-----END CERTIFICATE-----",
        "-----BEGIN CERTIFICATE-----\nQUJD\n-----END CERTIFICATE-----",  # base64, not a certificate
        "\n".join([ONE] * (MAX_CERTIFICATES + 1)),
        "A" * 70000,
    ],
)
def test_unusable_values_are_refused_without_echoing_them(raw: str, tmp_path: Path) -> None:
    with pytest.raises(PemError) as caught:
        materialize_pem_files({CHAT_PEM: raw}, directory=tmp_path)
    message = str(caught.value)
    assert CHAT_PEM in message
    assert raw[:20] not in message and "QUJD" not in message


def test_a_pem_and_a_path_variable_together_are_ambiguous(tmp_path: Path) -> None:
    with pytest.raises(PemError, match="both set"):
        materialize_pem_files({CHAT_PEM: ONE, CHAT_PATH: "/elsewhere.crt"}, directory=tmp_path)


def test_database_path_variable_may_keep_its_neutral_default(tmp_path: Path) -> None:
    updates = materialize_pem_files({DB_PEM: ONE, DB_PATH: "system"}, directory=tmp_path)
    assert updates[DB_PATH].endswith("database-ca.crt")


def test_a_loose_directory_is_tightened_and_a_symlink_refused(tmp_path: Path) -> None:
    loose = tmp_path / "loose"
    loose.mkdir(mode=0o755)
    materialize_pem_files({CHAT_PEM: ONE}, directory=loose)
    assert stat.S_IMODE(loose.stat().st_mode) == 0o700
    link = tmp_path / "link"
    os.symlink(loose, link)
    with pytest.raises(PemError, match="real directory"):
        materialize_pem_files({CHAT_PEM: ONE}, directory=link)


def test_the_files_can_be_rewritten_on_restart(tmp_path: Path) -> None:
    materialize_pem_files({CHAT_PEM: ONE}, directory=tmp_path)
    updates = materialize_pem_files({CHAT_PEM: TWO}, directory=tmp_path)
    assert Path(updates[CHAT_PATH]).read_text(encoding="ascii").count("BEGIN CERTIFICATE") == 2


def test_every_target_names_distinct_files() -> None:
    assert len({t.file_name for t in TARGETS}) == len(TARGETS)
