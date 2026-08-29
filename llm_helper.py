import os
import json
import re
import requests
from dotenv import load_dotenv

load_dotenv()

def generate_internship_email(channel_message: str, user_profile: str) -> dict:
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        print("Warning: GROQ_API_KEY not found in .env")
        return {"error": "API key not found"}

    url = "https://api.groq.com/openai/v1/chat/completions"
    
    prompt = f"""
    You are an AI assistant helping a student write an internship application email.
    The student's profile and skills are: "{user_profile}"
    
    Here is the internship announcement from a Telegram channel:
    "{channel_message}"
    
    Your task is to analyze the announcement and:
    1. Extract the email address where the application should be sent.
    2. Write a highly relevant subject line.
    3. Write a professional and polite email body applying for this specific internship, matching the requirements with the student's profile.
    
    IMPORTANT RULES FOR THE EMAIL BODY:
    - Never include bracketed placeholders like [Phone Number], [LinkedIn/GitHub Profile Link], [Your Name], or [Company Name].
    - If contact details (Phone, LinkedIn, GitHub) are provided in the student's profile, include those actual details in the sign-off.
    - If contact details are not provided in the profile, cleanly end with just the student's name (e.g. "Best regards,\nAbhilash Tiwari").
    
    Respond in strict JSON format like this:
    {{
        "recipient_email": "hr@company.com",
        "subject": "Application for Software Engineering Internship",
        "body": "Dear Hiring Manager, ..."
    }}
    If you cannot find a valid email address in the message, leave recipient_email as an empty string.
    """
    
    payload = {
        "model": "qwen/qwen3.6-27b",
        "messages": [
            {
                "role": "user",
                "content": prompt
            }
        ],
        "temperature": 0.7
    }
    
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }
    
    try:
        response = requests.post(url, json=payload, headers=headers)
        response.raise_for_status()
        
        data = response.json()
        text = data['choices'][0]['message']['content'].strip()
        
        # 1. Remove thinking blocks if present (e.g. <think>...</think>)
        text = re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL).strip()
        
        # 2. Extract JSON object using regex
        json_match = re.search(r'\{.*\}', text, flags=re.DOTALL)
        if json_match:
            text = json_match.group(0)
            
        try:
            result = json.loads(text, strict=False)
            return result
        except Exception as parse_err:
            print(f"JSON parse error ({parse_err}), attempting regex fallback extraction...")
            
            recipient_m = re.search(r'"recipient_email"\s*:\s*"([^"]*)"', text)
            subject_m = re.search(r'"subject"\s*:\s*"([^"]*)"', text)
            body_m = re.search(r'"body"\s*:\s*"([\s\S]*?)"\s*\}', text)
            
            rec_val = recipient_m.group(1) if recipient_m else ""
            subj_val = subject_m.group(1) if subject_m else "Application for Internship"
            body_val = body_m.group(1) if body_m else text
            
            # Unescape raw newlines/quotes
            body_val = body_val.replace("\\n", "\n").replace('\\"', '"')
            
            return {
                "recipient_email": rec_val,
                "subject": subj_val,
                "body": body_val
            }
        
    except Exception as e:
        print(f"Error calling Groq API: {e}")
        try:
            print(f"Response details: {response.text}")
        except:
            pass
        return {"error": str(e)}
