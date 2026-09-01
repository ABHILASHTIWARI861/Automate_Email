import os
import smtplib
import logging
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.application import MIMEApplication
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

def send_email(to_email: str, subject: str, body: str, attachment_path: str = None) -> bool:
    smtp_server = os.environ.get("SMTP_SERVER", "smtp.gmail.com")
    smtp_port = int(os.environ.get("SMTP_PORT", 587))
    from_email = os.environ.get("EMAIL_ADDRESS")
    password = os.environ.get("EMAIL_PASSWORD")

    if not from_email or not password:
        logger.error("Troubleshooting Error: EMAIL_ADDRESS or EMAIL_PASSWORD missing in environment variables (.env).")
        return False

    msg = MIMEMultipart()
    msg['From'] = from_email
    msg['To'] = to_email
    msg['Subject'] = subject

    msg.attach(MIMEText(body, 'plain'))
    
    # Handle Attachment
    if attachment_path:
        if os.path.exists(attachment_path):
            try:
                with open(attachment_path, "rb") as f:
                    part = MIMEApplication(f.read(), Name=os.path.basename(attachment_path))
                
                # After the file is closed
                part['Content-Disposition'] = f'attachment; filename="{os.path.basename(attachment_path)}"'
                msg.attach(part)
                logger.info(f"Attached file '{os.path.basename(attachment_path)}' successfully.")
            except Exception as e:
                logger.error(f"Failed to attach file {attachment_path}: {e}")
        else:
            logger.warning(f"Attachment {attachment_path} not found. Sending without it.")

    try:
        logger.info(f"Connecting to SMTP server {smtp_server}:{smtp_port}...")
        server = smtplib.SMTP(smtp_server, smtp_port, timeout=30)
        server.starttls()
        server.login(from_email, password)
        server.send_message(msg)
        server.quit()
        logger.info(f"Email sent successfully to {to_email}!")
        return True
    except smtplib.SMTPAuthenticationError as e:
        logger.error(f"SMTP Authentication Error: {e}. Please check your EMAIL_ADDRESS and Gmail App Password.")
        return False
    except smtplib.SMTPConnectError as e:
        logger.error(f"SMTP Connection Error: {e}. Failed to connect to {smtp_server}:{smtp_port}.")
        return False
    except smtplib.SMTPException as e:
        logger.error(f"SMTP Error: {e}")
        return False
    except Exception as e:
        logger.error(f"Unexpected error while sending email: {e}")
        return False

