"""TLS identity and pairing.

Each computer has its own self-signed certificate. Pairing runs SPAKE2 over the
short code, so somebody on the network can neither read the code nor guess it
offline: every guess costs one visible attempt. The result is bound to the TLS
certificate, which defeats a relay in the middle. Afterwards the guest pins the
host's certificate and both sides hold a random 256-bit token.
"""

import datetime
import hashlib
import hmac
import os
import secrets
import ssl

# cryptography and spake2 are only needed the first time and for pairing, and take 12 MB. So they wait until then.

_ID_A, _ID_B = b"sidestep-guest", b"sidestep-host"


def ensure_certificate(directory):
    path = directory / "identity.pem"
    if not path.exists():
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import NameOID

        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "sidestep")])
        now = datetime.datetime.now(datetime.timezone.utc)
        cert = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=365 * 30))
            .sign(key, hashes.SHA256())
        )
        pem = key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ) + cert.public_bytes(serialization.Encoding.PEM)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(pem)
    return path


def own_fingerprint(path):
    begin = "-----BEGIN CERTIFICATE-----"  # after the key, which is in there too
    pem = begin + path.read_text("ascii").partition(begin)[2]
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem.strip())).hexdigest()


def server_context(path):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.load_cert_chain(path)
    return ctx


def client_context():
    # There is no certificate authority on a home network. The host is verified
    # by its pinned fingerprint, or by the pairing exchange the first time.
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def peer_fingerprint(writer):
    der = writer.get_extra_info("ssl_object").getpeercert(binary_form=True)
    return hashlib.sha256(der).hexdigest()


def new_code():
    return f"{secrets.randbelow(10**6):06d}"


def new_nonce():
    return secrets.token_hex(32)


class Pairing:
    """One side of a pairing exchange."""

    def __init__(self, is_guest, code):
        from spake2 import SPAKE2_A, SPAKE2_B
        side = SPAKE2_A if is_guest else SPAKE2_B
        self._spake = side(code.encode(), idA=_ID_A, idB=_ID_B)
        self.message = self._spake.start().hex()

    def finish(self, peer_message, fingerprint):
        self._key = self._spake.finish(bytes.fromhex(peer_message))
        self._fingerprint = fingerprint

    def proof(self, side):
        return prove(self._key, "confirm-" + side, self._fingerprint)

    @property
    def token(self):
        return prove(self._key, "token", self._fingerprint)


def prove(key, *parts):
    if isinstance(key, str):
        key = bytes.fromhex(key)
    return hmac.new(key, "|".join(parts).encode(), hashlib.sha256).hexdigest()


def same(a, b):
    return isinstance(a, str) and hmac.compare_digest(a.encode(), b.encode())
