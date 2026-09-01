import os
from dotenv import load_dotenv
from telethon.sync import TelegramClient
from telethon.sessions import StringSession

load_dotenv()

API_ID = os.environ.get("TELEGRAM_API_ID")
API_HASH = os.environ.get("TELEGRAM_API_HASH")

if not API_ID or not API_HASH:
    print("Error: TELEGRAM_API_ID and TELEGRAM_API_HASH must be set in .env")
    exit(1)

print("\n" + "="*60)
print("🔑 TELEGRAM SESSION GENERATOR")
print("="*60 + "\n")

def get_phone():
    phone_input = input("Please enter your phone number (e.g. +918604719634): ").strip()
    if not phone_input.startswith("+"):
        if len(phone_input) == 10 and phone_input.isdigit():
            phone_input = "+91" + phone_input
        else:
            phone_input = "+" + phone_input
    return phone_input

with TelegramClient(StringSession(), int(API_ID), API_HASH) as client:
    client.start(phone=get_phone)
    new_session = client.session.save()
    print("\n" + "="*60)
    print("✅ SUCCESS! Here is your NEW TELEGRAM_SESSION_STRING:")
    print("="*60)
    print(new_session)
    print("="*60 + "\n")
    
    # Update .env file automatically
    env_path = ".env"
    if os.path.exists(env_path):
        with open(env_path, "r", encoding="utf-8") as f:
            lines = f.readlines()
        
        new_lines = []
        updated = False
        for line in lines:
            if line.startswith("TELEGRAM_SESSION_STRING="):
                new_lines.append(f"TELEGRAM_SESSION_STRING={new_session}\n")
                updated = True
            else:
                new_lines.append(line)
                
        if not updated:
            new_lines.append(f"\nTELEGRAM_SESSION_STRING={new_session}\n")
            
        with open(env_path, "w", encoding="utf-8") as f:
            f.writelines(new_lines)
            
        print("🎉 Updated TELEGRAM_SESSION_STRING automatically in your local .env file!\n")
