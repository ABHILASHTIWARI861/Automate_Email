import os
import json
import re
import logging
import requests
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

def generate_internship_email(channel_message: str, user_profile: str) -> dict:
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        logger.error("Troubleshooting Warning: GROQ_API_KEY missing in environment variables (.env).")
        return {"error": "GROQ_API_KEY not found in environment variables"}


    url = "https://api.groq.com/openai/v1/chat/completions"
    
    prompt = f"""
    You are an AI assistant helping a student write an internship application email.
    The student's profile and skills are: "{user_profile}"
    
    Here is the internship announcement from a Telegram channel:
    "{channel_message}"
    
    Your task is to analyze the announcement and:
    1. Extract the email address where the application should be sent.
    2. Write a highly relevant subject line with an emoji (e.g., 🎯 or 🚀).
    3. Write a concise, engaging email body applying for this specific internship.
    
    IMPORTANT RULES FOR THE EMAIL BODY:
    - Include 2-3 suitable emojis in the body (e.g. 🚀, 💻, 📊, 🙏).
    - Include EXACTLY ONE short, witty/funny line in Hinglish in the middle of the email.
    - Write ALL the remaining content of the email in clear, professional English.
    - Keep the email concise and easy to read.
    - Do NOT output any reasoning, thinking process, or <think> tags.
    - Never include bracketed placeholders like [Phone Number], [LinkedIn/GitHub Profile Link], [Your Name], or [Company Name].
    - If contact details (Phone, LinkedIn, GitHub) are provided in the student's profile, include those actual details in the sign-off.
    - If contact details are not provided in the profile, cleanly end with just the student's name (e.g. "Best regards,\nAbhilash Tiwari").
    
    Respond in strict JSON format like this:
    {{
        "recipient_email": "hr@company.com",
        "subject": "Application for Internship Role 🚀",
        "body": "Dear Hiring Manager, ..."
    }}
    If you cannot find a valid email address in the message, leave recipient_email as an empty string.
    """
    
    payload = {
        "model": "groq/compound-mini",
        "messages": [
            {
                "role": "user",
                "content": prompt
            }
        ],
        "temperature": 0.5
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
        
        # 1. Clean thinking blocks if present
        text = re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL).strip()
        if "<think>" in text:
            text = text.split("<think>")[0].strip()
            
        # 2. Clean markdown code block formatting
        if "```" in text:
            parts = text.split("```")
            for part in parts:
                cleaned = part.strip()
                if cleaned.startswith("json"):
                    cleaned = cleaned[4:].strip()
                if cleaned.startswith("{") and cleaned.endswith("}"):
                    text = cleaned
                    break
        
        # 3. Parse JSON
        result = json.loads(text.strip(), strict=False)
        
        # 4. Extra Guardrail: Strip any residual reasoning/thinking from body text
        if "body" in result and isinstance(result["body"], str):
            body_text = result["body"]
            if "<think>" in body_text:
                body_text = re.sub(r'<think>.*?(?:</think>|$)', '', body_text, flags=re.DOTALL).strip()
            if "Thinking Process:" in body_text or "Deconstruct the Request:" in body_text:
                lines = body_text.splitlines()
                dear_idx = -1
                for idx, line in enumerate(lines):
                    if line.strip().startswith("Dear") or line.strip().startswith("Respected") or line.strip().startswith("Hi "):
                        dear_idx = idx
                        break
                if dear_idx != -1:
                    body_text = "\n".join(lines[dear_idx:])
            result["body"] = body_text.strip()
            
        return result
        
    except requests.exceptions.HTTPError as e:
        logger.error(f"Groq API HTTP Error: {e}. Check if your GROQ_API_KEY is valid.")
        return {"error": f"Groq API HTTP Error: {e}"}
    except requests.exceptions.RequestException as e:
        logger.error(f"Network error while connecting to Groq API: {e}")
        return {"error": f"Network Error: {e}"}
    except Exception as e:
        logger.error(f"Unexpected Error calling Groq API: {e}")
        return {"error": str(e)}

