"""Amazon SNS messages: checking their signature, and reading Amazon SES bounce and complaint reports.

SES reports a bounce or a complaint by publishing it to an SNS topic, and SNS posts it to Redlark
over HTTPS (``/api/ses/notifications``). Anyone can post to that address, so a message counts only
when its signature checks out against Amazon's signing certificate, fetched from an
``sns.<region>.amazonaws.com`` address over HTTPS, and it comes from the topic Redlark was set up
with. See https://docs.aws.amazon.com/sns/latest/dg/sns-verify-signature-of-message.html

This uses only the standard library (no extra package in the image): the certificate's RSA key is
read from its DER encoding and the PKCS #1 v1.5 signature is checked by hand.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass
from email.utils import parseaddr
from urllib.parse import urlsplit

# Only Amazon's own SNS hosts, by region (like us-west-2 or us-gov-west-1; the .cn ones are AWS
# China). A looser pattern would also match S3 addresses such as sns.s3.amazonaws.com, where anyone
# can put files in a bucket named "sns".
_SNS_HOST = re.compile(r"^sns\.[a-z]{2}(-gov)?-[a-z]+-\d+\.amazonaws\.com(\.cn)?$")

# The fields signed for each message type, in this order ("Subject" only when the message has one).
_SIGNED_FIELDS = {
    "Notification": ("Message", "MessageId", "Subject", "Timestamp", "TopicArn", "Type"),
    "SubscriptionConfirmation": ("Message", "MessageId", "SubscribeURL", "Timestamp", "Token", "TopicArn", "Type"),
    "UnsubscribeConfirmation": ("Message", "MessageId", "SubscribeURL", "Timestamp", "Token", "TopicArn", "Type"),
}

# SignatureVersion 1 is SHA-1, 2 is SHA-256. Each digest's DER DigestInfo prefix (RFC 8017, 9.2).
_HASHES = {
    "1": (hashlib.sha1, bytes.fromhex("3021300906052b0e03021a05000414")),
    "2": (hashlib.sha256, bytes.fromhex("3031300d060960864801650304020105000420")),
}

_RSA_OID = bytes.fromhex("2a864886f70d010101")  # 1.2.840.113549.1.1.1 rsaEncryption


class InvalidMessage(ValueError):
    """Not a genuine SNS message (bad format, untrusted certificate address or wrong signature)."""


def is_sns_url(url: str) -> bool:
    """An https address on one of Amazon's SNS hosts (for the signing certificate and SubscribeURL)."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return (
        parts.scheme == "https"
        and parts.port in (None, 443)
        and not parts.username
        and not parts.password
        and bool(_SNS_HOST.match(parts.hostname or ""))
    )


# ---------------------------------------------------------------- reading the certificate's key


def _tlv(data: bytes, pos: int) -> tuple[int, int, int]:
    """One DER element at ``pos``: (tag, start of its contents, end of its contents)."""
    if pos + 2 > len(data):
        raise InvalidMessage("Certificate is cut short")
    tag = data[pos]
    length = data[pos + 1]
    pos += 2
    if length & 0x80:
        n = length & 0x7F
        if n == 0 or n > 4 or pos + n > len(data):
            raise InvalidMessage("Certificate has a bad length")
        length = int.from_bytes(data[pos : pos + n], "big")
        pos += n
    end = pos + length
    if end > len(data):
        raise InvalidMessage("Certificate is cut short")
    return tag, pos, end


def _children(data: bytes, start: int, end: int) -> list[tuple[int, int, int]]:
    out = []
    pos = start
    while pos < end:
        tag, s, e = _tlv(data, pos)
        out.append((tag, s, e))
        pos = e
    return out


def rsa_public_key(pem: bytes | str) -> tuple[int, int]:
    """The (modulus, exponent) of the RSA key in an X.509 certificate (PEM)."""
    text = pem.decode("ascii", "replace") if isinstance(pem, bytes) else pem
    m = re.search(r"-----BEGIN CERTIFICATE-----(.+?)-----END CERTIFICATE-----", text, re.S)
    if not m:
        raise InvalidMessage("Not a PEM certificate")
    try:
        der = base64.b64decode("".join(m.group(1).split()), validate=True)
    except ValueError:
        raise InvalidMessage("Not a PEM certificate")
    tag, s, e = _tlv(der, 0)  # Certificate
    if tag != 0x30:
        raise InvalidMessage("Not a certificate")
    tag, s, e = _children(der, s, e)[0]  # tbsCertificate
    if tag != 0x30:
        raise InvalidMessage("Not a certificate")
    fields = _children(der, s, e)
    if fields and fields[0][0] == 0xA0:  # [0] version
        fields = fields[1:]
    # serialNumber, signature, issuer, validity, subject, subjectPublicKeyInfo
    if len(fields) < 6 or fields[5][0] != 0x30:
        raise InvalidMessage("Certificate has no public key")
    _, s, e = fields[5]
    spki = _children(der, s, e)
    if len(spki) != 2 or spki[0][0] != 0x30 or spki[1][0] != 0x03:
        raise InvalidMessage("Certificate has no public key")
    algo = _children(der, spki[0][1], spki[0][2])
    if not algo or algo[0][0] != 0x06 or der[algo[0][1] : algo[0][2]] != _RSA_OID:
        raise InvalidMessage("Certificate key isn't RSA")
    _, s, e = spki[1]  # BIT STRING: a byte of unused bits (0), then RSAPublicKey
    if s >= e or der[s] != 0:
        raise InvalidMessage("Certificate has a bad key")
    tag, ks, ke = _tlv(der, s + 1)
    parts = _children(der, ks, ke) if tag == 0x30 else []
    if len(parts) != 2 or parts[0][0] != 0x02 or parts[1][0] != 0x02:
        raise InvalidMessage("Certificate has a bad key")
    n = int.from_bytes(der[parts[0][1] : parts[0][2]], "big")
    exp = int.from_bytes(der[parts[1][1] : parts[1][2]], "big")
    if n.bit_length() < 1024 or exp < 3:
        raise InvalidMessage("Certificate key is too weak")
    return n, exp


def rsa_verify(key: tuple[int, int], signature: bytes, message: bytes, version: str) -> bool:
    """Whether ``signature`` is a PKCS #1 v1.5 RSA signature of ``message`` by ``key``."""
    if version not in _HASHES:
        return False
    hash_fn, prefix = _HASHES[version]
    n, exp = key
    k = (n.bit_length() + 7) // 8
    if len(signature) != k:
        return False
    s = int.from_bytes(signature, "big")
    if s >= n:
        return False
    em = pow(s, exp, n).to_bytes(k, "big")
    t = prefix + hash_fn(message).digest()
    if k < len(t) + 11:
        return False
    expected = b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t
    return hmac.compare_digest(em, expected)


# ---------------------------------------------------------------- checking a message


def string_to_sign(msg: dict) -> bytes:
    fields = _SIGNED_FIELDS.get(msg.get("Type", ""))
    if fields is None:
        raise InvalidMessage("Unknown SNS message type")
    out = []
    for f in fields:
        if msg.get(f) is None:
            if f == "Subject":
                continue
            raise InvalidMessage(f"SNS message has no {f}")
        out.append(f"{f}\n{msg[f]}\n")
    return "".join(out).encode("utf-8")


class CertCache:
    """Signing certificates by address, fetched once (SNS uses the same few for a long time)."""

    def __init__(self, fetch: Callable[[str], bytes]):
        self._fetch = fetch
        self._keys: dict[str, tuple[int, int]] = {}
        self._lock = threading.Lock()

    def key(self, url: str) -> tuple[int, int]:
        with self._lock:
            if url in self._keys:
                return self._keys[url]
        key = rsa_public_key(self._fetch(url))
        with self._lock:
            if len(self._keys) > 20:
                self._keys.clear()
            self._keys[url] = key
        return key


def parse(body: bytes | str) -> dict:
    try:
        msg = json.loads(body)
    except ValueError:
        raise InvalidMessage("Not JSON")
    if not isinstance(msg, dict) or not all(isinstance(v, str) for v in msg.values() if v is not None):
        raise InvalidMessage("Not an SNS message")
    return msg


def verify(msg: dict, certs: CertCache, topic_arns: set[str]) -> None:
    """Raise InvalidMessage unless ``msg`` is a genuinely signed SNS message from one of ``topic_arns``."""
    if msg.get("TopicArn") not in topic_arns:
        raise InvalidMessage("Message is from another topic")
    cert_url = msg.get("SigningCertURL") or msg.get("SigningCertUrl") or ""
    if not is_sns_url(cert_url) or not urlsplit(cert_url).path.endswith(".pem"):
        raise InvalidMessage("Signing certificate isn't on an Amazon SNS address")
    try:
        signature = base64.b64decode(msg.get("Signature", ""), validate=True)
    except ValueError:
        raise InvalidMessage("Signature isn't base64")
    key = certs.key(cert_url)
    if not rsa_verify(key, signature, string_to_sign(msg), msg.get("SignatureVersion", "")):
        raise InvalidMessage("Signature doesn't match")


# ---------------------------------------------------------------- SES bounce and complaint reports


@dataclass
class Suppress:
    email: str
    reason: str  # "bounce" or "complaint"
    detail: str


def ses_suppressions(message: str) -> list[Suppress]:
    """The addresses to stop emailing, from the SES report in a Notification's Message.

    Permanent bounces (the address doesn't exist, or SES already suppresses it) and complaints
    (someone marked a Redlark email as spam) count. Temporary bounces, like a full mailbox, don't.
    Works with both SES "notifications" (notificationType) and configuration-set events (eventType).
    """
    try:
        report = json.loads(message)
    except ValueError:
        return []
    if not isinstance(report, dict):
        return []
    kind = report.get("notificationType") or report.get("eventType") or ""
    out: list[Suppress] = []
    if kind == "Bounce":
        bounce = report.get("bounce") or {}
        if bounce.get("bounceType") != "Permanent":
            return []
        detail = f"{bounce.get('bounceType')}/{bounce.get('bounceSubType', '')}".rstrip("/")
        for r in bounce.get("bouncedRecipients") or []:
            out.append(Suppress(_address(r), "bounce", _detail(detail, r.get("diagnosticCode"))))
    elif kind == "Complaint":
        complaint = report.get("complaint") or {}
        feedback = complaint.get("complaintFeedbackType") or ""
        if feedback == "not-spam":
            return []
        for r in complaint.get("complainedRecipients") or []:
            out.append(Suppress(_address(r), "complaint", feedback or "complaint"))
    return [s for s in out if s.email]


def _address(recipient) -> str:
    if not isinstance(recipient, dict):
        return ""
    addr = parseaddr(str(recipient.get("emailAddress") or ""))[1].strip().lower()
    return addr if "@" in addr and len(addr) <= 255 else ""


def _detail(kind: str, diagnostic) -> str:
    text = f"{kind}: {diagnostic}" if diagnostic else kind
    return text[:500]
