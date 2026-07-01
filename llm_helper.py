import os
import json
import requests
from dotenv import load_dotenv

load_dotenv()

def generate_internship_email(channel_message: str, user_profile: str) -> dict:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("Warning: GEMINI_API_KEY not found in .env")
        return {"error": "API key not found"}

    # Using the REST API directly to avoid SDK deprecation issues
    model_name = "gemini-1.5-flash-latest"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
    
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
    
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "response_mime_type": "application/json"
        }
    }
    
    try:
        response = requests.post(url, json=payload, headers={"Content-Type": "application/json"})
        response.raise_for_status()
        
        data = response.json()
        text = data['candidates'][0]['content']['parts'][0]['text']
        
        # Clean up any potential markdown formatting the model might add (like ```json ... ```)
        text = text.strip()
        if text.startswith("```json"):
            text = text[7:]
        if text.endswith("```"):
            text = text[:-3]
            
        result = json.loads(text.strip())
        return result
        
    except Exception as e:
        print(f"Error calling Gemini API: {e}")
        try:
            print(f"Response details: {response.text}")
        except:
            pass
        return {"error": str(e)}
