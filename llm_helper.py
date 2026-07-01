import os
import json
import google.generativeai as genai
from dotenv import load_dotenv

load_dotenv()

# Configure Gemini API
api_key = os.environ.get("GEMINI_API_KEY")
if api_key:
    genai.configure(api_key=api_key)
else:
    print("Warning: GEMINI_API_KEY not found in .env")

model = genai.GenerativeModel('gemini-1.5-flash')

def generate_internship_email(channel_message: str, user_profile: str) -> dict:
    prompt = f"""
    You are an AI assistant helping a student write an internship application email.
    The student's profile and skills are: "{user_profile}"
    
    Here is the internship announcement from a Telegram channel:
    "{channel_message}"
    
    Your task is to analyze the announcement and:
    1. Extract the email address where the application should be sent.
    2. Write a highly relevant subject line.
    3. Write a professional and polite email body applying for this specific internship, matching the requirements with the student's profile.
    
    Respond in strict JSON format like this:
    {{
        "recipient_email": "hr@company.com",
        "subject": "Application for Software Engineering Internship",
        "body": "Dear Hiring Manager, ..."
    }}
    If you cannot find a valid email address in the message, leave recipient_email as an empty string.
    """
    
    try:
        response = model.generate_content(
            prompt,
            generation_config=genai.GenerationConfig(
                response_mime_type="application/json",
            ),
        )
        
        data = json.loads(response.text)
        return data
    except Exception as e:
        print(f"Error calling Gemini API: {e}")
        return {"error": str(e)}
