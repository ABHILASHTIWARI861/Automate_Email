import os
import asyncio
import logging
from aiohttp import web
from dotenv import load_dotenv
from telethon import TelegramClient, events
from telethon.sessions import StringSession
from llm_helper import generate_internship_email
from email_sender import send_email

# Configure structured logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("main")

load_dotenv()

API_ID = os.environ.get("TELEGRAM_API_ID")
API_HASH = os.environ.get("TELEGRAM_API_HASH")
raw_channel = os.environ.get("TARGET_CHANNEL", "")
try:
    TARGET_CHANNEL = int(raw_channel)
except ValueError:
    TARGET_CHANNEL = raw_channel
TARGET_BATCH = os.environ.get("TARGET_BATCH", "2027")
USER_PROFILE = os.environ.get("USER_PROFILE", "Student")
RESUME_FILENAME = os.environ.get("RESUME_FILENAME", "Resume_UACD.pdf")

# Initialize the client using a StringSession
SESSION_STRING = os.environ.get("TELEGRAM_SESSION_STRING", "").strip().strip("'\"")
client = TelegramClient(StringSession(SESSION_STRING), int(API_ID) if API_ID else 0, API_HASH)

@client.on(events.NewMessage(chats=TARGET_CHANNEL))
async def handle_new_message(event):
    message_text = event.message.message
    if not message_text:
        return
        
    logger.info(f"New message received from {TARGET_CHANNEL}")
    
    # Check if the message is for the target batch
    if TARGET_BATCH in message_text:
        logger.info(f"Found keyword '{TARGET_BATCH}'! Generating email draft...")
        
        # 1. Draft the email
        email_data = generate_internship_email(message_text, USER_PROFILE)
        
        if "error" in email_data:
            err_msg = email_data["error"]
            logger.error(f"Error generating email: {err_msg}")
            await client.send_message('me', f"⚠️ **Email Generation Failed**\n\nError: {err_msg}")
            return
            
        recipient = email_data.get("recipient_email")
        subject = email_data.get("subject")
        body = email_data.get("body")
        
        if not recipient:
            logger.warning(f"Could not extract a valid recipient email address from post for batch {TARGET_BATCH}.")
            await client.send_message('me', f"⚠️ **No Recipient Email Found**\n\nFound post for batch {TARGET_BATCH}, but could not extract a valid email address to apply.")
            return
            
        logger.info(f"Draft ready. Sending email to {recipient}...")
        
        # 2. Send the email
        success = send_email(recipient, subject, body, RESUME_FILENAME)
        
        if success:
            logger.info(f"Email sent successfully to {recipient}!")
            # 3. Notify the user in "Saved Messages"
            notification = (
                f"✅ **Automated Internship Application Sent!**\n\n"
                f"**To:** {recipient}\n"
                f"**Subject:** {subject}\n\n"
                f"**Original Message Preview:**\n{message_text[:100]}...\n\n"
                f"**Body Sent:**\n{body}"
            )
            await client.send_message('me', notification)
        else:
            logger.error("Failed to send email. Please check SMTP settings.")
            await client.send_message('me', "❌ Failed to send automated email. Please check your SMTP settings in .env.")
    else:
        logger.info(f"Message ignored (does not contain target batch '{TARGET_BATCH}').")

async def handle(request):
    return web.Response(text="Bot is perfectly running in the background!")

async def start_dummy_server():
    """Start a dummy web server to satisfy Render's port binding requirement for Free Web Services."""
    app = web.Application()
    app.router.add_get('/', handle)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 8080))
    site = web.TCPSite(runner, '0.0.0.0', port)
    await site.start()
    logger.info(f"🌐 Dummy web server started on port {port}")

async def main():
    if not API_ID or not API_HASH:
        logger.error("Troubleshooting Error: TELEGRAM_API_ID and TELEGRAM_API_HASH must be set in environment variables.")
        return
        
    # Start the dummy web server first
    await start_dummy_server()
        
    if not SESSION_STRING:
        logger.critical("CRITICAL ERROR: TELEGRAM_SESSION_STRING is missing in environment variables!")
        logger.critical("Troubleshooting: Set TELEGRAM_SESSION_STRING in your environment variables or Render dashboard.")
        return

    logger.info("Connecting to Telegram...")
    await client.connect()
    if not await client.is_user_authorized():
        logger.critical("CRITICAL ERROR: TELEGRAM_SESSION_STRING is not authorized or has expired!")
        logger.critical("Troubleshooting: Re-run generate_session.py to generate a fresh SESSION_STRING.")
        return
        
    logger.info(f"Bot initialized! Listening for messages from {TARGET_CHANNEL} containing '{TARGET_BATCH}'...")
    
    # Run the client until disconnected
    await client.run_until_disconnected()

if __name__ == "__main__":
    asyncio.run(main())