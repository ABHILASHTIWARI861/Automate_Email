import json
import logging
import os
import re
from typing import Dict, List, Optional

import requests
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)


def _clean_llm_json(text: str) -> Dict:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    if "<think>" in text:
        text = text.split("<think>")[0].strip()

    if "```" in text:
        parts = text.split("```")
        for part in parts:
            cleaned = part.strip()
            if cleaned.startswith("json"):
                cleaned = cleaned[4:].strip()
            if cleaned.startswith("{") and cleaned.endswith("}"):
                text = cleaned
                break

    result = json.loads(text.strip(), strict=False)
    if "body" in result and isinstance(result["body"], str):
        body_text = re.sub(r"<think>.*?(?:</think>|$)", "", result["body"], flags=re.DOTALL).strip()
        result["body"] = body_text
    return result


def generate_rag_email(
    job_description: str,
    retrieved_chunks: List[Dict],
    recipient_email: str = "",
    company_name: str = "",
    sender_name: str = "",
    api_key: Optional[str] = None,
) -> Dict:
    """Generate a personalized application email grounded in RAG-retrieved knowledge base chunks."""
    groq_key = (api_key or os.environ.get("GROQ_API_KEY") or "").strip()
    if not groq_key:
        return {"error": "GROQ_API_KEY is missing. Set it in .env or in Settings."}

    if not retrieved_chunks:
        return {"error": "Knowledge Base is empty. Upload your resume or documents first."}

    context_blocks = []
    for i, chunk in enumerate(retrieved_chunks, start=1):
        context_blocks.append(
            f"[Chunk {i} | Source: {chunk['doc_name']} ({chunk['doc_type']}) | Relevance: {chunk['score']}]\n"
            f"{chunk['text']}"
        )
    context_str = "\n\n---\n\n".join(context_blocks)

    prompt = f"""
You are an expert career assistant helping a candidate write a concise, personalized job/internship application email.

RETRIEVED KNOWLEDGE BASE CONTEXT (Resume, Certificates, Education, Projects):
\"\"\"
{context_str}
\"\"\"

TARGET JOB DESCRIPTION / ROLE DETAILS:
\"\"\"
{job_description}
\"\"\"

OPTIONAL METADATA:
- Target Company: {company_name or "Extract from Job Description if mentioned, otherwise keep generic"}
- Recipient Email: {recipient_email or "Extract from Job Description if present"}
- Candidate Name Hint: {sender_name or "Use the name from the Knowledge Base context"}

TASK:
1. Extract the recipient email if present in the Job Description and not already provided.
2. Write a sharp, professional subject line (e.g., "Application for [Role] - [Candidate Name]").
3. Write a concise, natural, human-sounding email body (110-150 words, 2-3 short paragraphs) tailored to the Job Description using ONLY facts, skills, education, certificates, and projects from the RETRIEVED KNOWLEDGE BASE CONTEXT.

STRICT RULES:
- Write 100% in clean, professional English.
- Do NOT invent or exaggerate any skill, company, GPA, or project not found in the retrieved context.
- Never leave bracketed placeholders like [Your Name], [Phone], [Company Name], [LinkedIn], [GitHub], or [Link]. If a specific link (e.g. LinkedIn or GitHub URL) is NOT present as an actual URL in the retrieved context, omit that line completely instead of writing a placeholder.
- Include only actual contact details/URLs found in the context (Phone, Email, LinkedIn URL, GitHub URL) in the sign-off.
- Output ONLY valid JSON in this exact structure:
{{
  "recipient_email": "{recipient_email}",
  "subject": "...",
  "body": "..."
}}
"""

    url = "https://api.groq.com/openai/v1/chat/completions"
    payload = {
        "model": os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b"),
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.4,
    }
    headers = {
        "Authorization": f"Bearer {groq_key}",
        "Content-Type": "application/json",
    }

    try:
        response = requests.post(url, json=payload, headers=headers, timeout=45)
        response.raise_for_status()
        data = response.json()
        raw_text = data["choices"][0]["message"]["content"].strip()
        parsed = _clean_llm_json(raw_text)
        if not parsed.get("recipient_email") and recipient_email:
            parsed["recipient_email"] = recipient_email
        return parsed
    except requests.exceptions.HTTPError as e:
        logger.error("Groq API HTTP Error: %s", e)
        return {"error": f"Groq API HTTP Error: {e}"}
    except requests.exceptions.RequestException as e:
        logger.error("Network error calling Groq API: %s", e)
        return {"error": f"Network Error: {e}"}
    except Exception as e:
        logger.error("Failed to parse LLM response: %s", e)
        return {"error": f"LLM generation error: {e}"}
