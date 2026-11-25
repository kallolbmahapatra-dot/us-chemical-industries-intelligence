"""Turn PEM trust anchors held in environment variables into private files.

Hosting platforms keep secrets in environment variables, but the provider adapters need *file
paths* for private certificate authorities (``CII_IIT_CA_BUNDLE_PATH`` and friends). At container
start the entrypoint calls ``materialize_pem_files``, which

* reads ``CII_*_PEM`` (PEM text, or the base64 of PEM text, for dashboards that mangle newlines),
* checks that it holds only certificates (a private key in a CA variable is refused),
* parses every certificate with the TLS library,
* writes it to a ``0600`` file inside a ``0700`` directory the process owns, and
* returns the matching ``*_PATH`` assignments.

Certificates are never committed and never baked into an image. Error messages name variables
only: they never contain certificate text, and nothing here logs or prints content.
"""

from __future__ import annotations

import base64
import binascii
import os
import re
import ssl
import stat
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

DEFAULT_DIRECTORY = "/run/cii"
DIRECTORY_VARIABLE = "CII_RUNTIME_SECRETS_DIR"
MAX_PEM_BYTES = 64 * 1024
MAX_CERTIFICATES = 10

_BLOCK = re.compile(
    r"-----BEGIN (?P<label>[A-Z0-9 ]+)-----(?P<body>[A-Za-z0-9+/=\s]*?)-----END (?P=label)-----"
)
_ANY_BEGIN = re.compile(r"-----BEGIN ([A-Z0-9 ]+)-----")


class PemError(ValueError):
    """A PEM variable is unusable. The message names variables and never carries content."""


@dataclass(frozen=True, slots=True)
class PemTarget:
    pem_variable: str
    path_variable: str
    file_name: str
    #: A value of the path variable that means "use the default" and may therefore coexist.
    neutral_path_value: str | None = None


TARGETS: tuple[PemTarget, ...] = (
    PemTarget("CII_IIT_CA_BUNDLE_PEM", "CII_IIT_CA_BUNDLE_PATH", "iit-chat-ca.crt"),
    PemTarget(
        "CII_IIT_EMBEDDING_CA_BUNDLE_PEM", "CII_IIT_EMBEDDING_CA_BUNDLE_PATH", "iit-embedding-ca.crt"
    ),
    PemTarget(
        "CII_DATABASE_SSL_ROOT_CERT_PEM",
        "CII_DATABASE_SSL_ROOT_CERT",
        "database-ca.crt",
        neutral_path_value="system",
    ),
)


def decode_pem(variable: str, raw: str) -> str:
    """Return normalized PEM text for ``raw`` (PEM, or base64 of PEM). Raises ``PemError``."""
    text = raw.strip()
    if "-----BEGIN" not in text:
        try:
            text = base64.b64decode("".join(text.split()), validate=True).decode("ascii")
        except (binascii.Error, UnicodeDecodeError, ValueError):
            raise PemError(f"{variable} is neither PEM text nor base64-encoded PEM text") from None
    if "\n" not in text and "\\n" in text:
        text = text.replace("\\n", "\n")  # a dashboard stored the newlines as the two characters \n
    if len(text.encode("utf-8")) > MAX_PEM_BYTES:
        raise PemError(f"{variable} is larger than {MAX_PEM_BYTES} bytes")
    labels = _ANY_BEGIN.findall(text)
    if not labels:
        raise PemError(f"{variable} contains no PEM block")
    if any(label != "CERTIFICATE" for label in labels):
        raise PemError(f"{variable} must contain CERTIFICATE blocks only")
    blocks = [match.group(0) for match in _BLOCK.finditer(text)]
    if len(blocks) != len(labels):
        raise PemError(f"{variable} contains a malformed PEM block")
    if len(blocks) > MAX_CERTIFICATES:
        raise PemError(f"{variable} holds more than {MAX_CERTIFICATES} certificates")
    normalized = "\n".join(_rewrap(block) for block in blocks) + "\n"
    try:
        ssl.create_default_context(cadata=normalized)
    except (ssl.SSLError, ValueError):
        raise PemError(f"{variable} does not hold valid certificates") from None
    return normalized


def _rewrap(block: str) -> str:
    match = _BLOCK.fullmatch(block)
    assert match is not None
    body = "".join(match.group("body").split())
    lines = [body[i : i + 64] for i in range(0, len(body), 64)]
    return "\n".join(["-----BEGIN CERTIFICATE-----", *lines, "-----END CERTIFICATE-----"])


def _private_directory(directory: Path) -> None:
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = directory.lstat()
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        raise PemError(f"{DIRECTORY_VARIABLE} must be a real directory")
    if info.st_uid != os.getuid():
        raise PemError(f"{DIRECTORY_VARIABLE} must be owned by the service user")
    if stat.S_IMODE(info.st_mode) & 0o077:
        directory.chmod(0o700)


def _write_private(path: Path, text: str) -> None:
    temporary = path.with_name(f".{path.name}.tmp")
    descriptor = os.open(
        temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600
    )
    with os.fdopen(descriptor, "w", encoding="ascii") as handle:
        handle.write(text)
    os.replace(temporary, path)


def materialize_pem_files(
    env: Mapping[str, str],
    *,
    directory: Path | None = None,
    targets: tuple[PemTarget, ...] = TARGETS,
) -> dict[str, str]:
    """Write every configured ``CII_*_PEM`` to a private file; return the ``*_PATH`` updates.

    Returns an empty mapping when no PEM variable is set. Setting both a PEM variable and a
    non-default path variable is an error: it would be unclear which one the operator meant.
    """
    chosen = directory or Path(env.get(DIRECTORY_VARIABLE, "").strip() or DEFAULT_DIRECTORY)
    updates: dict[str, str] = {}
    prepared = False
    for target in targets:
        raw = env.get(target.pem_variable, "").strip()
        if not raw:
            continue
        existing = env.get(target.path_variable, "").strip()
        if existing and existing != target.neutral_path_value:
            raise PemError(
                f"{target.pem_variable} and {target.path_variable} are both set; set only one"
            )
        text = decode_pem(target.pem_variable, raw)
        if not prepared:
            _private_directory(chosen)
            prepared = True
        destination = chosen / target.file_name
        _write_private(destination, text)
        updates[target.path_variable] = str(destination)
    return updates


__all__ = [
    "DEFAULT_DIRECTORY",
    "DIRECTORY_VARIABLE",
    "TARGETS",
    "PemError",
    "PemTarget",
    "decode_pem",
    "materialize_pem_files",
]
