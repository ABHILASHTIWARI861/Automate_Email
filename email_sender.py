import base64
import logging
import os
import smtplib
import ssl
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Optional

import requests
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)


def send_email(
    to_email: str,
    subject: str,
    body: str,
    attachment_path: Optional[str] = None,
    sender_email: Optional[str] = None,
    sender_password: Optional[str] = None,
    smtp_server: Optional[str] = None,
    smtp_port: Optional[int] = None,
) -> tuple[bool, str]:
    """Send an email via SMTP with optional PDF/file attachment.

    Returns (success, message).
    """
    server_host = smtp_server or os.environ.get("SMTP_SERVER", "smtp.gmail.com")
    server_port = int(smtp_port or os.environ.get("SMTP_PORT", 587))
    from_email = (sender_email or os.environ.get("EMAIL_ADDRESS") or "").strip()
    password = (sender_password or os.environ.get("EMAIL_PASSWORD") or "").replace(" ", "").strip()

    if not from_email or not password:
        msg = "Sender email or App Password is missing. Enter your credentials in Sender Settings."
        logger.error(msg)
        return False, msg

    msg = MIMEMultipart()
    msg["From"] = from_email
    msg["To"] = to_email.strip()
    msg["Subject"] = subject.strip()

    msg.attach(MIMEText(body, "plain", "utf-8"))

    if attachment_path and os.path.exists(attachment_path):
        try:
            with open(attachment_path, "rb") as f:
                part = MIMEApplication(f.read(), Name=os.path.basename(attachment_path))
            part["Content-Disposition"] = f'attachment; filename="{os.path.basename(attachment_path)}"'
            msg.attach(part)
            logger.info("Attached file '%s' successfully.", os.path.basename(attachment_path))
        except Exception as e:
            logger.error("Failed to attach file %s: %s", attachment_path, e)
            return False, f"Failed to attach resume: {e}"

    try:
        logger.info("Connecting to SMTP server %s:%s as %s...", server_host, server_port, from_email)
        context = ssl.create_default_context()
        if server_port == 465:
            server = smtplib.SMTP_SSL(server_host, server_port, timeout=30, context=context)
            server.ehlo()
        else:
            server = smtplib.SMTP(server_host, server_port, timeout=30)
            server.ehlo()
            server.starttls(context=context)
            server.ehlo()
        server.login(from_email, password)
        server.send_message(msg)
        server.quit()
        logger.info("Email sent successfully to %s!", to_email)
        return True, f"Email sent successfully to {to_email}!"
    except smtplib.SMTPAuthenticationError:
        err = (
            "SMTP Authentication failed (invalid email or App Password). "
            "Open 'Sender Email Settings' and enter a valid 16-character Gmail App Password."
        )
        logger.error(err)
        return False, err
    except smtplib.SMTPServerDisconnected:
        err = (
            "Gmail rejected or closed the SMTP connection (likely an expired/invalid App Password). "
            "Open 'Sender Email Settings' (top-right) and enter a fresh 16-character Gmail App Password."
        )
        logger.error(err)
        return False, err
    except smtplib.SMTPConnectError as e:
        err = f"Failed to connect to SMTP server {server_host}:{server_port} ({e})."
        logger.error(err)
        return False, err
    except smtplib.SMTPException as e:
        err = f"SMTP Error: {e}"
        logger.error(err)
        return False, err
    except OSError as e:
        err = (
            f"SMTP network error ({e}). Cloud hosts like Render Free Tier block outbound SMTP ports (587/465). "
            "Please use 'Connect with Google (OAuth 2.0)' in Sender Email Settings instead."
        )
        logger.error(err)
        return False, err
    except Exception as e:
        err = f"Unexpected error while sending email: {e}"
        logger.error(err)
        return False, err


def send_email_gmail_api(
    access_token: str,
    from_email: str,
    to_email: str,
    subject: str,
    body: str,
    attachment_path: Optional[str] = None,
) -> tuple[bool, str, int]:
    """Send an email via Gmail REST API using an OAuth2 access token.

    Returns (success, message, http_status_code).
    """
    msg = MIMEMultipart()
    msg["From"] = from_email
    msg["To"] = to_email.strip()
    msg["Subject"] = subject.strip()
    msg.attach(MIMEText(body, "plain", "utf-8"))

    if attachment_path and os.path.exists(attachment_path):
        try:
            with open(attachment_path, "rb") as f:
                part = MIMEApplication(f.read(), Name=os.path.basename(attachment_path))
            part["Content-Disposition"] = f'attachment; filename="{os.path.basename(attachment_path)}"'
            msg.attach(part)
        except Exception as e:
            return False, f"Failed to attach resume: {e}", 400

    raw_b64 = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")
    resp = requests.post(
        "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        json={"raw": raw_b64},
        timeout=30,
    )
    if resp.status_code in (200, 201, 202):
        return True, f"Email sent via Google OAuth to {to_email}!", resp.status_code
    try:
        err_detail = resp.json().get("error", {}).get("message", resp.text)
    except Exception:
        err_detail = resp.text
    return False, f"Gmail API error ({resp.status_code}): {err_detail}", resp.status_code


def send_email_brevo(
    api_key: str,
    from_email: str,
    to_email: str,
    subject: str,
    body: str,
    attachment_path: Optional[str] = None,
) -> tuple[bool, str]:
    """Send an email over HTTPS via Brevo Transactional Email API (Render-friendly)."""
    payload = {
        "sender": {"email": from_email},
        "to": [{"email": to_email.strip()}],
        "subject": subject.strip(),
        "textContent": body,
    }
    if attachment_path and os.path.exists(attachment_path):
        try:
            with open(attachment_path, "rb") as f:
                payload["attachment"] = [
                    {
                        "name": os.path.basename(attachment_path),
                        "content": base64.b64encode(f.read()).decode("utf-8"),
                    }
                ]
        except Exception as e:
            return False, f"Failed to attach resume: {e}"

    resp = requests.post(
        "https://api.brevo.com/v3/smtp/email",
        headers={"api-key": api_key, "Content-Type": "application/json"},
        json=payload,
        timeout=30,
    )
    if resp.status_code in (200, 201, 202):
        return True, f"Email sent via Brevo HTTPS API to {to_email}!"
    return False, f"Brevo API error ({resp.status_code}): {resp.text}"


def send_email_resend(
    api_key: str,
    from_email: str,
    to_email: str,
    subject: str,
    body: str,
    attachment_path: Optional[str] = None,
) -> tuple[bool, str]:
    """Send an email over HTTPS via Resend Email API (Render-friendly)."""
    payload = {
        "from": from_email,
        "to": [to_email.strip()],
        "subject": subject.strip(),
        "text": body,
    }
    if attachment_path and os.path.exists(attachment_path):
        try:
            with open(attachment_path, "rb") as f:
                payload["attachments"] = [
                    {
                        "filename": os.path.basename(attachment_path),
                        "content": base64.b64encode(f.read()).decode("utf-8"),
                    }
                ]
        except Exception as e:
            return False, f"Failed to attach resume: {e}"

    resp = requests.post(
        "https://api.resend.com/emails",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json=payload,
        timeout=30,
    )
    if resp.status_code in (200, 201, 202):
        return True, f"Email sent via Resend HTTPS API to {to_email}!"
    return False, f"Resend API error ({resp.status_code}): {resp.text}"
