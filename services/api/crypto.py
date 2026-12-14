"""Cryptographic utilities: SHA-256 hashing, canonical JSON, Ed25519 signing/verification, and safe ZIP inspection."""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import posixpath
import re
import stat
import zipfile
import zlib
from dataclasses import dataclass
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    PublicFormat,
)

SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")


def sha256_hex(data: bytes) -> str:
    """Compute lowercase hexadecimal SHA-256 digest of exact bytes."""
    return hashlib.sha256(data).hexdigest()


def is_valid_sha256_hex(value: str) -> bool:
    return bool(SHA256_HEX_RE.match(value.lower()))


def canonical_json_bytes(payload: dict[str, Any]) -> bytes:
    """Serialize dictionary to canonical UTF-8 JSON (sorted keys, fixed separators, finite numbers only)."""
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


@dataclass(frozen=True)
class KeyRegistryEntry:
    key_id: str
    public_key_b64: str
    purpose: str
    provenance: str
    revoked: bool = False


class SigningService:
    """Manages server-side Ed25519 signing and trusted public key verification."""

    def __init__(
        self,
        key_id: str,
        private_key_b64: str = "",
        require_persistent: bool = False,
    ) -> None:
        self.key_id = key_id
        if private_key_b64.strip():
            try:
                raw = base64.b64decode(private_key_b64.strip(), validate=True)
                if len(raw) != 32:
                    raise ValueError("Ed25519 private key must be exactly 32 raw bytes.")
                self._private_key = Ed25519PrivateKey.from_private_bytes(raw)
            except Exception as exc:
                raise RuntimeError(f"Invalid SIGNING_PRIVATE_KEY_B64 configuration: {exc}") from exc
            self.provenance = "configured_server_key"
        else:
            if require_persistent:
                raise RuntimeError(
                    "SIGNING_PRIVATE_KEY_B64 is required when require_persistent_signing_key=True or in hosted environments."
                )
            self._private_key = Ed25519PrivateKey.generate()
            self.provenance = "ephemeral_local_dev_only"

        self._public_key = self._private_key.public_key()
        pub_raw = self._public_key.public_bytes(Encoding.Raw, PublicFormat.Raw)
        self.public_key_b64 = base64.b64encode(pub_raw).decode("ascii")
        self.public_key_pem = self._public_key.public_bytes(
            Encoding.PEM, PublicFormat.SubjectPublicKeyInfo
        ).decode("ascii")

        self._trusted_keys: dict[str, KeyRegistryEntry] = {
            self.key_id: KeyRegistryEntry(
                key_id=self.key_id,
                public_key_b64=self.public_key_b64,
                purpose="artifact_manifest_and_report",
                provenance=self.provenance,
                revoked=False,
            )
        }

    def export_private_key_b64(self) -> str:
        raw = self._private_key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
        return base64.b64encode(raw).decode("ascii")

    def revoke_key(self, key_id: str) -> None:
        """Mark a trusted key as revoked so subsequent verifications fail closed."""
        entry = self._trusted_keys.get(key_id)
        if entry is not None:
            self._trusted_keys[key_id] = KeyRegistryEntry(
                key_id=entry.key_id,
                public_key_b64=entry.public_key_b64,
                purpose=entry.purpose,
                provenance=entry.provenance,
                revoked=True,
            )

    def get_trusted_keys(self) -> list[dict[str, Any]]:
        return [
            {
                "key_id": entry.key_id,
                "public_key_b64": entry.public_key_b64,
                "purpose": entry.purpose,
                "provenance": entry.provenance,
                "revoked": entry.revoked,
            }
            for entry in self._trusted_keys.values()
        ]

    def sign_canonical_manifest(self, manifest: dict[str, Any], context: str = "resure-ot:artifact:v1") -> str:
        """Sign context-prefixed canonical JSON bytes and return base64 signature."""
        msg = context.encode("utf-8") + b"\x00" + canonical_json_bytes(manifest)
        sig = self._private_key.sign(msg)
        return base64.b64encode(sig).decode("ascii")

    def verify_canonical_manifest(
        self,
        manifest: dict[str, Any],
        signature_b64: str,
        key_id: str,
        context: str = "resure-ot:artifact:v1",
    ) -> tuple[bool, str]:
        """Verify Ed25519 signature against trusted server key registry only."""
        entry = self._trusted_keys.get(key_id)
        if entry is None:
            return False, f"Unknown signer key_id: '{key_id}' is not in trusted key registry."
        if entry.revoked:
            return False, f"Revoked signer key_id: '{key_id}' has been revoked."

        try:
            sig_bytes = base64.b64decode(signature_b64.strip(), validate=True)
            pub_bytes = base64.b64decode(entry.public_key_b64, validate=True)
            pub_key = Ed25519PublicKey.from_public_bytes(pub_bytes)
            msg = context.encode("utf-8") + b"\x00" + canonical_json_bytes(manifest)
            pub_key.verify(sig_bytes, msg)
            return True, "Valid Ed25519 signature verified against trusted key registry."
        except (ValueError, InvalidSignature, TypeError):
            return False, "Ed25519 signature verification failed (invalid signature, malformed payload, or altered manifest)."


@dataclass(frozen=True)
class ArchiveInspectionResult:
    safe: bool
    entry_count: int
    total_expanded_bytes: int
    entries: list[str]
    errors: list[str]


def inspect_zip_safety(
    raw_bytes: bytes,
    max_entries: int = 200,
    max_expanded_bytes: int = 50 * 1024 * 1024,
) -> ArchiveInspectionResult:
    """
    Bounded, non-executing ZIP archive safety inspection.
    Rejects path traversal, absolute paths, symlinks, nested archives, and duplicate normalized paths.
    """
    errors: list[str] = []
    entries: list[str] = []
    seen_paths: set[str] = set()
    total_expanded = 0

    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes), mode="r") as zf:
            infos = zf.infolist()
            if len(infos) > max_entries:
                errors.append(f"Archive entry count {len(infos)} exceeds limit {max_entries}.")
                return ArchiveInspectionResult(False, len(infos), 0, [], errors)

            for info in infos:
                name = info.filename
                unix_mode = (info.external_attr >> 16) & 0xFFFF
                if stat.S_ISLNK(unix_mode):
                    errors.append(f"Symlink entry rejected: {name}")
                    continue

                if name.startswith("/") or name.startswith("\\") or (len(name) >= 2 and name[1] == ":"):
                    errors.append(f"Absolute path rejected: {name}")
                    continue

                normalized = posixpath.normpath(name.replace("\\", "/"))
                if normalized == ".." or normalized.startswith("../") or "/../" in normalized:
                    errors.append(f"Path traversal rejected: {name}")
                    continue

                if normalized in seen_paths:
                    errors.append(f"Duplicate normalized path rejected: {normalized}")
                    continue
                seen_paths.add(normalized)

                lower_name = normalized.lower()
                if lower_name.endswith((".zip", ".tar", ".gz", ".tgz", ".7z", ".rar")):
                    errors.append(f"Nested archive rejected: {name}")
                    continue

                if info.file_size < 0:
                    errors.append(f"Invalid negative file size in archive: {name}")
                    continue

                total_expanded += info.file_size
                if total_expanded > max_expanded_bytes:
                    errors.append(
                        f"Expanded archive size {total_expanded} exceeds limit {max_expanded_bytes} bytes."
                    )
                    break

                entries.append(normalized)
    except (zipfile.BadZipFile, zlib.error, ValueError, RuntimeError):
        errors.append("Invalid or corrupted ZIP archive.")
        return ArchiveInspectionResult(False, 0, 0, [], errors)

    return ArchiveInspectionResult(
        safe=len(errors) == 0,
        entry_count=len(entries),
        total_expanded_bytes=total_expanded,
        entries=entries,
        errors=errors,
    )


def constant_time_hex_equal(a: str, b: str) -> bool:
    return hmac.compare_digest(a.lower().encode("ascii"), b.lower().encode("ascii"))
