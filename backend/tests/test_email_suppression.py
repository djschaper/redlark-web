"""Amazon SES bounce and complaint reports (through SNS), and not emailing those addresses again."""

import base64
import hashlib
import json
import re

import pytest
from fastapi.testclient import TestClient

from redlark import mail, sns, suppressions
from redlark.api import ses
from redlark.app import create_app
from redlark.config import Settings

EMAIL = dict(public_url="https://redlark.example", mail_from="Redlark <no-reply@redlark.example>", smtp_host="smtp")
TOPIC = "arn:aws:sns:us-west-2:123456789012:redlark-ses"
CERT_URL = "https://sns.us-west-2.amazonaws.com/SimpleNotificationService-test.pem"

# A throwaway self-signed key made for these tests only (openssl req -x509 -newkey rsa:2048), and
# its private exponent, so the tests can sign messages the way SNS does.
TEST_CERT = """-----BEGIN CERTIFICATE-----
MIIDLTCCAhWgAwIBAgIUWDu0C32GGpiwT4orSz/R6l+hrawwDQYJKoZIhvcNAQEL
BQAwJjEkMCIGA1UEAwwbc25zLnVzLXdlc3QtMi5hbWF6b25hd3MuY29tMB4XDTI2
MTIyOTE1MTQyMFoXDTM2MTIyNjE1MTQyMFowJjEkMCIGA1UEAwwbc25zLnVzLXdl
c3QtMi5hbWF6b25hd3MuY29tMIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKC
AQEAtI7V8dRjX223KEeBhpdvTHdL4G/kqdvScIu+KU2BX7H/wDmLp7CeyX30OzLh
drT2dQeVV/gpZ9LWYYaoT2AgrdPd//OcANprzyH6BrgcQ3MsN9I3H9nlUQUj3plr
+U42aQV/UTHjQthNK4hRoIdtpgHvXkwYPwih75oFXofN0wRmjpjJSVAr4AZ+37JQ
VUrpt7GAbwcYK01+QTrT1Uqq56njqY+w/2QHYgrqkmThFFOM2/rb9I3FcIJOIBrU
VBO07r/+zVGhI1qvjSfuvATbni4aFcx96qbwWpXctwP+OeERVROpF2hrlGhOXZMV
9habODdYHvS0s73+cniKvZPeXwIDAQABo1MwUTAdBgNVHQ4EFgQUlHGB8vA00Xy7
yE0ScgTLW0tp0vwwHwYDVR0jBBgwFoAUlHGB8vA00Xy7yE0ScgTLW0tp0vwwDwYD
VR0TAQH/BAUwAwEB/zANBgkqhkiG9w0BAQsFAAOCAQEAFvTHXHPRVc+cAm86jgsp
i4uSxOsrF66gZMXLJV95qMcSEDQ84uTZcA+jGqijfTsO9sO+NJJ4uuyMhZzXeeuH
dcu0a8eaLs7nCXpU/v1w54u8/wUphQpG5JN7l59NXtbnYSeCbcVfya0qijYUeZul
GX13V1iBZlcosRE2MVFttQTSXUBQTz8hpA/mynnCr8Y2SQydUxe1RYOe56UXEsNs
McdLetjfW3k3/gUtNWW/yigO3ZNeuXkKJhCCH8ba9opElEgHuwdYKsEABUab++N1
mQwXHmiHSBVRoU5zOEmDTBDBj0y3f1zaVJqxDJY4m9wq5F/nYapSYPyIEfAeV47h
fQ==
-----END CERTIFICATE-----
"""
TEST_D = int("50750bb1f0cdfd42a328c040600cd00c3766a8d2c386cb4d2958a3fabcae4749c6a8ce1bc4b427f5aa7a2ffcfaca0e567a8cd0083cad9ab5b1511113a4173648af4dd015aa7118e38c8fdbddada1ee8e7e683b74d3ed2149eaabf2afd414ea3cc5acacf0adf5d29e17392c4c0f67f9bccd44f074a1234981fb865b192613da10ec9fd0b79eab0e92703b2ae39fcf9f054cba5bec072edc40593f98ff7d27bb2c07842b718a6ae144399ab80378cff6bc0982ebd6e55b45e78fa6db66d864aee9133c13f509c8b6473d78748a7e95b944443fa455deee83345c7444a10a6e63dd3fb5a6d97988c9cf13473d5811015b00982361c5868b50441555e8bc092df19d", 16)
SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


def _sign(text: bytes) -> str:
    n, _ = sns.rsa_public_key(TEST_CERT)
    k = (n.bit_length() + 7) // 8
    t = SHA256_PREFIX + hashlib.sha256(text).digest()
    em = b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t
    return base64.b64encode(pow(int.from_bytes(em, "big"), TEST_D, n).to_bytes(k, "big")).decode()


def _message(kind="Notification", **fields) -> dict:
    msg = {
        "Type": kind,
        "MessageId": "6f2c4e0d-0000-4000-8000-000000000001",
        "TopicArn": TOPIC,
        "Message": "",
        "Timestamp": "2026-12-29T16:00:00.000Z",
        "SignatureVersion": "2",
        "SigningCertURL": CERT_URL,
        **fields,
    }
    msg["Signature"] = _sign(sns.string_to_sign(msg))
    return msg


def _bounce(*emails, bounce_type="Permanent", sub="General") -> str:
    return json.dumps(
        {
            "notificationType": "Bounce",
            "bounce": {
                "bounceType": bounce_type,
                "bounceSubType": sub,
                "bouncedRecipients": [{"emailAddress": e, "diagnosticCode": "smtp; 550 5.1.1 user unknown"} for e in emails],
            },
            "mail": {"source": "no-reply@redlark.example"},
        }
    )


def _complaint(*emails, feedback="abuse") -> str:
    return json.dumps(
        {
            "notificationType": "Complaint",
            "complaint": {"complaintFeedbackType": feedback, "complainedRecipients": [{"emailAddress": e} for e in emails]},
        }
    )


@pytest.fixture
def outbox(monkeypatch):
    box: list = []
    monkeypatch.setattr(mail, "outbox", box)
    return box


@pytest.fixture
def fetched(monkeypatch):
    urls: list[str] = []

    def fetch(url):
        urls.append(url)
        return TEST_CERT.encode()

    monkeypatch.setattr(ses, "_fetch", fetch)
    ses.certs._keys.clear()
    return urls


def _app(tmp_path, **kw):
    settings = dict(mode="server", database_url=f"sqlite:///{tmp_path / 's.db'}", allow_signup=True, **EMAIL)
    settings.update(kw)
    return create_app(Settings(**settings))


def _post(c, msg) -> int:
    # SNS posts JSON as text/plain.
    r = c.post("/api/ses/notifications", content=json.dumps(msg), headers={"content-type": "text/plain"})
    return r.status_code


def _blocked(app) -> list[tuple[str, str]]:
    with app.state.ctx.sessions() as db:
        return sorted((r.email, r.reason) for r in suppressions.all_suppressed(db))


# ---------------------------------------------------------------- checking SNS messages


def test_signature_check(fetched):
    msg = _message(Message=_bounce("gone@x.org"))
    sns.verify(msg, ses.certs, {TOPIC})
    assert fetched == [CERT_URL]
    with pytest.raises(sns.InvalidMessage):
        sns.verify({**msg, "Message": _bounce("someone-else@x.org")}, ses.certs, {TOPIC})
    with pytest.raises(sns.InvalidMessage):
        sns.verify(msg, ses.certs, {"arn:aws:sns:us-west-2:123456789012:other"})
    # SignatureVersion 1 (SHA-1) doesn't match a SHA-256 signature.
    with pytest.raises(sns.InvalidMessage):
        sns.verify({**msg, "SignatureVersion": "1"}, ses.certs, {TOPIC})


@pytest.mark.parametrize(
    "url",
    [
        "http://sns.us-west-2.amazonaws.com/cert.pem",
        "https://sns.us-west-2.amazonaws.com.evil.example/cert.pem",
        "https://evil.example/sns.us-west-2.amazonaws.com/cert.pem",
        "https://sns.us-west-2.amazonaws.com@evil.example/cert.pem",
        "https://sns.us-west-2.amazonaws.com/cert.txt",
        "https://sns.s3.amazonaws.com/cert.pem",
        "https://sns.s3-us-west-2.amazonaws.com/cert.pem",
    ],
)
def test_certificate_must_come_from_amazon_sns(url, fetched):
    msg = _message(Message=_bounce("gone@x.org"), SigningCertURL=url)
    with pytest.raises(sns.InvalidMessage):
        sns.verify(msg, ses.certs, {TOPIC})
    assert fetched == []  # never downloaded


def test_reading_ses_reports():
    found = sns.ses_suppressions(_bounce("Gone@X.org", "Pat <pat@x.org>"))
    assert [(s.email, s.reason) for s in found] == [("gone@x.org", "bounce"), ("pat@x.org", "bounce")]
    assert "550" in found[0].detail
    assert sns.ses_suppressions(_bounce("full@x.org", bounce_type="Transient", sub="MailboxFull")) == []
    assert [s.reason for s in sns.ses_suppressions(_complaint("angry@x.org"))] == ["complaint"]
    assert sns.ses_suppressions(_complaint("fine@x.org", feedback="not-spam")) == []
    # Configuration-set events say eventType instead of notificationType.
    event = json.loads(_bounce("evt@x.org"))
    event["eventType"] = event.pop("notificationType")
    assert [s.email for s in sns.ses_suppressions(json.dumps(event))] == ["evt@x.org"]
    assert sns.ses_suppressions("not json") == [] and sns.ses_suppressions("[]") == []


# ---------------------------------------------------------------- the endpoint


def test_endpoint_is_off_without_a_topic(tmp_path, fetched):
    c = TestClient(_app(tmp_path))
    assert _post(c, _message(Message=_bounce("gone@x.org"))) == 404


def test_bounces_and_complaints_are_recorded(tmp_path, fetched):
    app = _app(tmp_path, ses_sns_topic_arn=TOPIC)
    c = TestClient(app)
    assert _post(c, _message(Message=_bounce("gone@x.org"))) == 204
    assert _post(c, _message(Message=_bounce("full@x.org", bounce_type="Transient"))) == 204
    assert _post(c, _message(Message=_complaint("angry@x.org"))) == 204
    # The same address again, now as a complaint: one row, and the complaint is what it shows.
    assert _post(c, _message(Message=_complaint("gone@x.org"))) == 204
    assert _blocked(app) == [("angry@x.org", "complaint"), ("gone@x.org", "complaint")]


def test_forged_messages_change_nothing(tmp_path, fetched):
    app = _app(tmp_path, ses_sns_topic_arn=TOPIC)
    c = TestClient(app)
    forged = {**_message(Message=_bounce("gone@x.org")), "Message": _bounce("victim@x.org")}
    assert _post(c, forged) == 403
    other_topic = _message(Message=_bounce("victim@x.org"), TopicArn="arn:aws:sns:us-west-2:999999999999:evil")
    assert _post(c, other_topic) == 403
    r = c.post("/api/ses/notifications", content="not json", headers={"content-type": "text/plain"})
    assert r.status_code == 403
    assert _blocked(app) == []


def test_subscription_is_confirmed(tmp_path, fetched, monkeypatch):
    opened: list[str] = []
    monkeypatch.setattr(ses, "_confirm", opened.append)
    c = TestClient(_app(tmp_path, ses_sns_topic_arn=TOPIC))
    url = f"https://sns.us-west-2.amazonaws.com/?Action=ConfirmSubscription&TopicArn={TOPIC}&Token=abc"
    msg = _message("SubscriptionConfirmation", Token="abc", SubscribeURL=url, Message="You have chosen to subscribe")
    assert _post(c, msg) == 204
    assert opened == [url]
    # A SubscribeURL anywhere else isn't opened, even when signed.
    evil = _message("SubscriptionConfirmation", Token="abc", SubscribeURL="https://evil.example/", Message="x")
    assert _post(c, evil) == 403
    assert opened == [url]


# ---------------------------------------------------------------- not emailing those addresses


def _suppress(app, email, reason="bounce"):
    with app.state.ctx.sessions() as db:
        suppressions.suppress(db, email, reason)
        db.commit()


def test_blocked_address_gets_no_email_and_a_clear_message(tmp_path, outbox):
    app = _app(tmp_path)
    c = TestClient(app)
    assert c.post("/api/auth/signup", json={"email": "pat@x.org", "password": "password1"}).status_code == 202
    outbox.clear()
    _suppress(app, "pat@x.org")

    for path in ("/api/auth/forgot-password", "/api/auth/resend-verification"):
        r = c.post(path, json={"email": "Pat@X.org"})
        assert r.status_code == 400 and "can't send email to that address" in r.json()["detail"]
    r = c.post("/api/auth/signup", json={"email": "pat@x.org", "password": "password1"})
    assert r.status_code == 400 and "bounced" in r.json()["detail"]
    # The same answer for an address with no account, so it says nothing about who has one.
    _suppress(app, "nobody@x.org", "complaint")
    r = c.post("/api/auth/forgot-password", json={"email": "nobody@x.org"})
    assert r.status_code == 400 and "can't send email to that address" in r.json()["detail"]
    assert outbox == []

    # Other addresses are emailed as usual.
    assert c.post("/api/auth/forgot-password", json={"email": "someone@x.org"}).status_code == 202


def test_email_change_to_a_blocked_address(tmp_path, outbox):
    app = _app(tmp_path)
    c = TestClient(app)
    c.post("/api/auth/signup", json={"email": "pat@x.org", "password": "password1"})
    token = re.search(r"token=([\w-]+)", outbox[-1].get_content()).group(1)
    assert c.post("/api/auth/verify-email", json={"token": token}).status_code == 200
    outbox.clear()
    _suppress(app, "typo@x.orgg")
    r = c.post("/api/auth/email-change", json={"new_email": "typo@x.orgg", "current_password": "password1"})
    assert r.status_code == 400 and "bounced" in r.json()["detail"]
    assert outbox == []

    # The notice to the current address is skipped when that one is blocked; the link still goes.
    _suppress(app, "pat@x.org")
    r = c.post("/api/auth/email-change", json={"new_email": "new@x.org", "current_password": "password1"})
    assert r.status_code == 202
    assert [m["To"] for m in outbox] == ["new@x.org"]


def test_admins_see_and_allow_blocked_addresses(tmp_path, outbox):
    from redlark.auth import create_user

    app = _app(tmp_path)
    with app.state.ctx.sessions() as db:
        create_user(db, "root@x.org", "password0", "Root", is_admin=True)
        db.commit()
    _suppress(app, "gone@x.org")
    admin = TestClient(app)
    assert admin.post("/api/auth/login", json={"email": "root@x.org", "password": "password0"}).status_code == 200
    rows = admin.get("/api/admin/email-suppressions").json()
    assert [(r["email"], r["reason"]) for r in rows] == [("gone@x.org", "bounce")]
    assert admin.post("/api/admin/email-suppressions/allow", json={"email": "gone@x.org"}).status_code == 204
    assert admin.get("/api/admin/email-suppressions").json() == []
    assert admin.post("/api/admin/email-suppressions/allow", json={"email": "gone@x.org"}).status_code == 404

    someone = TestClient(app)
    someone.post("/api/auth/signup", json={"email": "s@x.org", "password": "password1"})
    assert someone.get("/api/admin/email-suppressions").status_code in (401, 403)
