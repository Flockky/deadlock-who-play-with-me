"""TLS certificates for the local HTTPS bridge.

Deadlock's in-game HTML panel (CitadelHTMLPanel) only loads ``https://`` URLs
(plain http and data: URLs end up as about:blank). The sensor therefore talks
to the app over ``https://127.0.0.1:27342``.

The certificate is issued by a private local CA generated on this machine:
- the CA key/cert live in the app data directory and never leave the machine;
- the server certificate is valid for 127.0.0.1 and localhost;
- the CA certificate is added to the current user's Trusted Root store so the
  game's embedded browser accepts the connection.

Nothing here is used for anything except the loopback bridge.
"""
from __future__ import annotations

import datetime as dt
import ipaddress
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from . import config

CA_COMMON_NAME = "Deadlock Teammates Local Bridge CA"
CA_ORG = "Deadlock Teammates"
SERVER_DAYS = 360
CA_DAYS = 3650
RENEW_BEFORE_DAYS = 14
CA_RENEW_BEFORE_DAYS = 30


def cert_dir() -> Path:
    override = os.environ.get("DT_CERT_DIR")
    if override:
        path = Path(override)
    else:
        path = config.data_dir() / "certs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _expiry(cert: Any) -> dt.datetime:
    value = getattr(cert, "not_valid_after_utc", None)
    if value is not None:
        return value
    return cert.not_valid_after.replace(tzinfo=dt.timezone.utc)


def _write(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _has_loopback_san(cert: Any) -> bool:
    from cryptography import x509

    try:
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    except x509.ExtensionNotFound:
        return False
    ips = [str(ip) for ip in san.get_values_for_type(x509.IPAddress)]
    dns = [str(name).lower() for name in san.get_values_for_type(x509.DNSName)]
    return "127.0.0.1" in ips and "localhost" in dns


def _create_ca() -> tuple[Any, Any]:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name(
        [
            x509.NameAttribute(NameOID.COMMON_NAME, CA_COMMON_NAME),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, CA_ORG),
        ]
    )
    now = _now()
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=CA_DAYS))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .sign(key, hashes.SHA256())
    )
    return key, cert


def _create_server(ca_key: Any, ca_cert: Any) -> tuple[Any, Any]:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name(
        [
            x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, CA_ORG),
        ]
    )
    now = _now()
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(ca_cert.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=SERVER_DAYS))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=True,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(
            x509.SubjectAlternativeName(
                [
                    x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
                    x509.DNSName("localhost"),
                ]
            ),
            critical=False,
        )
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    return key, cert


def _save_key(path: Path, key: Any) -> None:
    from cryptography.hazmat.primitives import serialization

    _write(
        path,
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ),
    )


def _save_cert(path: Path, cert: Any) -> None:
    from cryptography.hazmat.primitives import serialization

    _write(path, cert.public_bytes(serialization.Encoding.PEM))


def ensure_certs() -> dict[str, Path]:
    """Create (or renew) the local CA and server certificate.

    Returns paths: ``ca_cert``, ``ca_cer`` (DER for certutil), ``ca_key``,
    ``server_cert``, ``server_key``.
    """
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization

    directory = cert_dir()
    ca_cert_path = directory / "ca.crt"
    ca_key_path = directory / "ca.key"
    ca_cer_path = directory / "ca.cer"
    server_cert_path = directory / "server.crt"
    server_key_path = directory / "server.key"

    now = _now()
    ca_key = None
    ca_cert = None
    if ca_cert_path.exists() and ca_key_path.exists():
        try:
            loaded_cert = x509.load_pem_x509_certificate(ca_cert_path.read_bytes())
            loaded_key = serialization.load_pem_private_key(ca_key_path.read_bytes(), password=None)
            if _expiry(loaded_cert) > now + dt.timedelta(days=CA_RENEW_BEFORE_DAYS):
                ca_cert, ca_key = loaded_cert, loaded_key
        except Exception:  # noqa: BLE001 - regenerate broken files
            ca_cert, ca_key = None, None

    if ca_cert is None or ca_key is None:
        ca_key, ca_cert = _create_ca()
        _save_key(ca_key_path, ca_key)
        _save_cert(ca_cert_path, ca_cert)
        _write(ca_cer_path, ca_cert.public_bytes(serialization.Encoding.DER))

    server_ok = False
    if server_cert_path.exists() and server_key_path.exists():
        try:
            srv = x509.load_pem_x509_certificate(server_cert_path.read_bytes())
            srv_key = serialization.load_pem_private_key(server_key_path.read_bytes(), password=None)
            srv.verify_directly_issued_by(ca_cert)
            if (
                _expiry(srv) > now + dt.timedelta(days=RENEW_BEFORE_DAYS)
                and srv.subject != ca_cert.subject
                and _has_loopback_san(srv)
                and srv.public_key().public_numbers() == srv_key.public_key().public_numbers()
            ):
                server_ok = True
        except Exception:  # noqa: BLE001 - renew below
            server_ok = False

    if not server_ok:
        server_key, server_cert = _create_server(ca_key, ca_cert)
        _save_key(server_key_path, server_key)
        _save_cert(server_cert_path, server_cert)

    return {
        "dir": directory,
        "ca_cert": ca_cert_path,
        "ca_cer": ca_cer_path,
        "ca_key": ca_key_path,
        "server_cert": server_cert_path,
        "server_key": server_key_path,
    }


def is_ca_trusted_windows(ca_cert: Path) -> bool:
    """Return True if our CA thumbprint is in the current user's Root store."""
    if os.name != "nt":
        return False
    thumbprint = ca_thumbprint(ca_cert)
    if not thumbprint:
        return False
    try:
        import winreg

        key = "Software\\Microsoft\\SystemCertificates\\Root\\Certificates\\" + thumbprint
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key):
            return True
    except OSError:
        return False


def install_ca_windows(ca_cer: Path, ca_cert: Path | None = None) -> bool:
    """Add the local CA to the current user's Trusted Root store (Windows).

    The first time Windows shows its standard "install certificate" prompt.
    When the CA is already trusted this is a fast no-op (registry check).
    """
    if os.name != "nt":
        return False
    if ca_cert is not None and is_ca_trusted_windows(ca_cert):
        return True
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            ["certutil", "-user", "-addstore", "Root", str(ca_cer)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=120,
            creationflags=flags,
        )
    except Exception:  # noqa: BLE001
        return False
    if proc.returncode != 0:
        return False
    return ca_cert is None or is_ca_trusted_windows(ca_cert)


def ca_thumbprint(ca_cert: Path) -> str:
    import hashlib

    try:
        der = ca_cert.read_bytes()
        if b"BEGIN CERTIFICATE" in der:
            from cryptography import x509
            from cryptography.hazmat.primitives import serialization

            der = x509.load_pem_x509_certificate(der).public_bytes(serialization.Encoding.DER)
        return hashlib.sha1(der).hexdigest().upper()
    except Exception:  # noqa: BLE001
        return ""


def ssl_context(certs: dict[str, Path]) -> Any:
    import ssl

    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(certfile=str(certs["server_cert"]), keyfile=str(certs["server_key"]))
    return ctx


if __name__ == "__main__":  # manual helper: python -m app.certs [--install]
    paths = ensure_certs()
    print("certs dir:", paths["dir"])
    print("CA cert:   ", paths["ca_cert"])
    print("Thumbprint:", ca_thumbprint(paths["ca_cert"]))
    if "--install" in sys.argv[1:]:
        ok = install_ca_windows(paths["ca_cer"], paths["ca_cert"])
        print("install ok:", ok)
