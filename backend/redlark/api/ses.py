"""Amazon SES bounce and complaint reports, delivered by Amazon SNS (hosted app).

Set up in AWS (deploy/lightsail/README.md, section 8): an SNS topic that SES publishes bounces and
complaints to, with an HTTPS subscription to ``<public url>/api/ses/notifications``. Redlark answers
only when ``REDLARK_SES_SNS_TOPIC_ARN`` names that topic, and only acts on messages whose signature
checks out (sns.verify). It confirms the subscription by itself, and stops emailing each address
that bounced for good or complained.
"""

from __future__ import annotations

import logging

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

from .. import sns, suppressions
from ..context import AppContext
from ..monitoring import count
from .deps import get_ctx

log = logging.getLogger("redlark.ses")
router = APIRouter(prefix="/api/ses", tags=["email"])

# SNS messages are a few KB; anything much bigger isn't one.
MAX_BODY = 256 * 1024


def _fetch(url: str) -> bytes:
    """Download a signing certificate. Only called for an https address on an SNS host (sns.verify)."""
    r = httpx.get(url, timeout=10, follow_redirects=False)
    r.raise_for_status()
    return r.content


def _confirm(url: str) -> None:
    """Open a SubscriptionConfirmation's SubscribeURL, which tells SNS to start sending."""
    r = httpx.get(url, timeout=10, follow_redirects=False)
    r.raise_for_status()


certs = sns.CertCache(lambda url: _fetch(url))


def _topics(ctx: AppContext) -> set[str]:
    return {t.strip() for t in ctx.settings.ses_sns_topic_arn.split(",") if t.strip()}


def _handle(ctx: AppContext, body: bytes) -> None:
    topics = _topics(ctx)
    try:
        msg = sns.parse(body)
        sns.verify(msg, certs, topics)
    except sns.InvalidMessage as exc:
        count("email.sns", result="rejected")
        log.warning("Ignored an SES report that isn't a genuine SNS message: %s", exc)
        raise HTTPException(403, "Not a genuine SNS message from Redlark's topic")
    except httpx.HTTPError as exc:
        # A warning, not an error report: anyone who knows the topic can name a missing certificate.
        log.warning("Couldn't fetch the SNS signing certificate: %s", exc)
        raise HTTPException(503, "Couldn't check the message's signature yet")  # SNS tries again later

    kind = msg.get("Type")
    if kind == "SubscriptionConfirmation":
        url = msg.get("SubscribeURL", "")
        if not sns.is_sns_url(url):
            raise HTTPException(403, "SubscribeURL isn't an Amazon SNS address")
        try:
            _confirm(url)
        except httpx.HTTPError:
            log.exception("Couldn't confirm the SNS subscription")
            raise HTTPException(503, "Couldn't confirm the subscription yet")
        count("email.sns", result="subscribed")
        log.warning("Confirmed the SNS subscription to %s: bounces and complaints now reach Redlark", msg["TopicArn"])
        return
    if kind != "Notification":
        log.warning("SNS sent %s for %s", kind, msg.get("TopicArn"))
        return

    found = sns.ses_suppressions(msg.get("Message", ""))
    assert ctx.sessions
    with ctx.sessions() as db:
        for s in found:
            if suppressions.suppress(db, s.email, s.reason, s.detail):
                count("email.suppressed", reason=s.reason)
                # The address is logged so the admin can find it; it's already shown on the Admin page.
                log.warning("Stopped emailing %s (%s: %s)", s.email, s.reason, s.detail)
        db.commit()
    count("email.sns", result="notification")


@router.post("/notifications", include_in_schema=False)
async def notifications(request: Request, ctx: AppContext = Depends(get_ctx)):
    """Where SNS posts SES bounce and complaint reports (as text/plain JSON)."""
    if ctx.mode != "server" or not _topics(ctx):
        raise HTTPException(404, "Not found")
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY:
            raise HTTPException(413, "Too large")
    await run_in_threadpool(_handle, ctx, body)
    return Response(status_code=204)
