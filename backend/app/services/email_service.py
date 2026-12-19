import smtplib
import secrets
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from sqlalchemy.orm import Session

from app.core import config
from app.core.passwords import hash_secret, verify_secret
from app.models.user import EmailOTPChallenge


EMAIL_OTP_TTL_MINUTES = 10
EMAIL_OTP_MAX_ATTEMPTS = 5


def otp_email(code: str) -> tuple[str, str, str]:
    """Subject, plain text and branded HTML for a sign-up verification code."""
    subject = f"{code} is your Sri Annapoorani verification code"
    text = (
        f"Your Sri Annapoorani Veg Delight verification code is {code}.\n"
        f"It expires in {EMAIL_OTP_TTL_MINUTES} minutes. If you did not ask for it, ignore this email."
    )
    html = f"""<!doctype html><html><body style="margin:0;background:#04301a;padding:32px 12px;font-family:Arial,Helvetica,sans-serif">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0"><tr><td align="center">
<table role="presentation" width="440" cellspacing="0" cellpadding="0" style="max-width:440px;background:#fbf6ea;border-radius:18px;overflow:hidden;border:2px solid #d4ae3b">
<tr><td style="background:linear-gradient(135deg,#f1d65a,#d4ae3b);padding:22px 28px;color:#04301a">
<div style="font-size:20px;font-weight:bold;letter-spacing:.5px">Sri Annapoorani Veg Delight</div>
<div style="font-size:11px;letter-spacing:3px;margin-top:4px">TASTE OF HOME IN EVERY BITE</div></td></tr>
<tr><td style="padding:28px;color:#0b4527">
<p style="margin:0 0 14px;font-size:15px">Vanakkam! Use this code to verify your email and start ordering:</p>
<div style="font-size:36px;font-weight:bold;letter-spacing:10px;color:#04301a;background:#fff;border:1px dashed #d4ae3b;border-radius:12px;text-align:center;padding:16px 0">{code}</div>
<p style="margin:16px 0 0;font-size:13px;color:#8a6a12">It expires in {EMAIL_OTP_TTL_MINUTES} minutes. If you did not ask for it, you can ignore this email.</p>
</td></tr></table></td></tr></table></body></html>"""
    return subject, text, html


class EmailService:
    @staticmethod
    def is_configured(worker_env=None) -> bool:
        if config.CLOUDFLARE_WORKERS:
            return EmailService._mailer(worker_env) is not None
        return bool(
            config.SMTP_HOST
            and config.SMTP_USERNAME
            and config.SMTP_PASSWORD
            and config.SMTP_FROM
        )

    @staticmethod
    def _mailer(worker_env):
        """The service binding to the Gmail SMTP mailer Worker, if this deploy has one."""
        mailer = getattr(worker_env, "MAILER", None) if worker_env is not None else None
        if mailer is None or str(mailer) in {"undefined", "null"}:
            return None
        return mailer

    @staticmethod
    def is_configured_for_request(worker_env=None) -> bool:
        return (
            EmailService.is_configured(worker_env)
            if config.CLOUDFLARE_WORKERS
            else EmailService.is_configured()
        )

    @staticmethod
    async def send_email_async(
        *,
        recipient: str,
        subject: str,
        body: str,
        html_body: str | None = None,
        worker_env=None,
    ) -> None:
        if config.CLOUDFLARE_WORKERS:
            mailer = EmailService._mailer(worker_env)
            if mailer is None:
                raise RuntimeError("The mailer Worker binding (MAILER) is not configured.")
            import json

            from js import Object
            from pyodide.ffi import to_js

            payload = {"to": recipient, "subject": subject, "text": body}
            if html_body:
                payload["html"] = html_body
            response = await mailer.fetch(
                "https://mailer.internal/send",
                to_js(
                    {
                        "method": "POST",
                        "headers": {"Content-Type": "application/json"},
                        "body": json.dumps(payload),
                    },
                    dict_converter=Object.fromEntries,
                ),
            )
            if int(response.status) != 200:
                detail = await response.text()
                raise RuntimeError(f"Mailer refused the message ({response.status}): {str(detail)[:200]}")
            return
        EmailService.send_email(
            recipient=recipient,
            subject=subject,
            body=body,
            html_body=html_body,
        )

    @staticmethod
    def send_email(*, recipient: str, subject: str, body: str, html_body: str | None = None) -> None:
        if not EmailService.is_configured():
            raise RuntimeError("SMTP email delivery is not configured.")
        message = EmailMessage()
        from email.utils import formataddr

        message["From"] = formataddr((config.EMAIL_FROM_NAME, config.SMTP_FROM))
        message["To"] = recipient
        message["Subject"] = subject
        message.set_content(body)
        if html_body:
            message.add_alternative(html_body, subtype="html")
        if config.SMTP_USE_SSL:
            server = smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, timeout=15)
        else:
            server = smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=15)
        with server:
            if not config.SMTP_USE_SSL:
                server.ehlo()
                server.starttls()
                server.ehlo()
            server.login(config.SMTP_USERNAME, config.SMTP_PASSWORD)
            server.send_message(message)

    @staticmethod
    async def send_otp_async(db: Session, email: str, worker_env=None) -> dict:
        normalized = email.strip().lower()
        now = datetime.now(timezone.utc)
        challenge = db.query(EmailOTPChallenge).filter(EmailOTPChallenge.email == normalized).first()
        if challenge and challenge.sent_at:
            sent_at = challenge.sent_at
            if sent_at.tzinfo is None:
                sent_at = sent_at.replace(tzinfo=timezone.utc)
            if (now - sent_at).total_seconds() < 60:
                return {"status": "cooldown", "message": "Please wait before requesting another OTP."}
        code = f"{secrets.randbelow(1_000_000):06d}"
        if challenge is None:
            challenge = EmailOTPChallenge(email=normalized, otp_hash="", expires_at=now)
            db.add(challenge)
        challenge.otp_hash = hash_secret(code, db)
        challenge.expires_at = now + timedelta(minutes=EMAIL_OTP_TTL_MINUTES)
        challenge.sent_at = now
        challenge.attempts = 0
        challenge.consumed_at = None
        db.flush()
        if not EmailService.is_configured(worker_env):
            db.rollback()
            return {"status": "config_required", "message": "SMTP email delivery is not configured."}
        try:
            subject, text, html = otp_email(code)
            await EmailService.send_email_async(
                recipient=normalized,
                subject=subject,
                body=text,
                html_body=html,
                worker_env=worker_env,
            )
        except Exception:
            db.rollback()
            return {"status": "delivery_failed", "message": "Unable to deliver email OTP."}
        db.commit()
        return {
            "status": "sent",
            "provider": "cloudflare" if config.CLOUDFLARE_WORKERS else "smtp",
            "message": "OTP sent.",
        }

    @staticmethod
    def send_otp(db: Session, email: str) -> dict:
        if config.CLOUDFLARE_WORKERS:
            raise RuntimeError("Cloudflare OTP delivery must use send_otp_async.")
        normalized = email.strip().lower()
        now = datetime.now(timezone.utc)
        challenge = db.query(EmailOTPChallenge).filter(EmailOTPChallenge.email == normalized).first()
        if challenge and challenge.sent_at:
            sent_at = challenge.sent_at
            if sent_at.tzinfo is None:
                sent_at = sent_at.replace(tzinfo=timezone.utc)
            if (now - sent_at).total_seconds() < 60:
                return {"status": "cooldown", "message": "Please wait before requesting another OTP."}
        code = f"{secrets.randbelow(1_000_000):06d}"
        if challenge is None:
            challenge = EmailOTPChallenge(email=normalized, otp_hash="", expires_at=now)
            db.add(challenge)
        challenge.otp_hash = hash_secret(code, db)
        challenge.expires_at = now + timedelta(minutes=EMAIL_OTP_TTL_MINUTES)
        challenge.sent_at = now
        challenge.attempts = 0
        challenge.consumed_at = None
        db.flush()
        if not EmailService.is_configured():
            db.rollback()
            return {"status": "config_required", "message": "SMTP email delivery is not configured."}
        try:
            subject, text, html = otp_email(code)
            EmailService.send_email(recipient=normalized, subject=subject, body=text, html_body=html)
        except Exception:
            db.rollback()
            return {"status": "delivery_failed", "message": "Unable to deliver email OTP."}
        db.commit()
        return {"status": "sent", "provider": "smtp", "message": "OTP sent."}

    @staticmethod
    async def send_otp_for_request(db: Session, email: str, worker_env=None) -> dict:
        if config.CLOUDFLARE_WORKERS:
            return await EmailService.send_otp_async(db, email, worker_env)
        return EmailService.send_otp(db, email)

    @staticmethod
    def verify_otp(db: Session, email: str, otp: str) -> bool:
        normalized = email.strip().lower()
        challenge = db.query(EmailOTPChallenge).filter(EmailOTPChallenge.email == normalized).first()
        if not challenge:
            return False
        now = datetime.now(timezone.utc)
        consumed_at = challenge.consumed_at
        expires_at = challenge.expires_at
        if consumed_at is not None and consumed_at.tzinfo is None:
            consumed_at = consumed_at.replace(tzinfo=timezone.utc)
        if expires_at is not None and expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if consumed_at or expires_at < now or challenge.attempts >= EMAIL_OTP_MAX_ATTEMPTS:
            return False
        challenge.attempts += 1
        if not verify_secret(otp.strip(), challenge.otp_hash, db):
            db.commit()
            return False
        challenge.consumed_at = now
        db.commit()
        return True

    @staticmethod
    def has_recent_verified_challenge(db: Session, email: str) -> bool:
        challenge = db.query(EmailOTPChallenge).filter(
            EmailOTPChallenge.email == email.strip().lower()
        ).first()
        if not challenge or not challenge.consumed_at:
            return False
        consumed_at = challenge.consumed_at
        if consumed_at.tzinfo is None:
            consumed_at = consumed_at.replace(tzinfo=timezone.utc)
        return consumed_at >= datetime.now(timezone.utc) - timedelta(minutes=EMAIL_OTP_TTL_MINUTES)
