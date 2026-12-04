import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import uuid
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlencode

import requests as http_requests
from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from email_sender import send_email, send_email_brevo, send_email_gmail_api, send_email_resend
from llm_helper import generate_rag_email
from rag_engine import DATA_DIR, KnowledgeBaseRAG

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("app")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
USERS_DIR = os.path.join(DATA_DIR, "users")
OAUTH_TOKENS_PATH = os.path.join(DATA_DIR, "oauth_tokens.json")
OAUTH_STATES: dict[str, str] = {}
_KB_CACHE: dict[str, KnowledgeBaseRAG] = {}

os.makedirs(STATIC_DIR, exist_ok=True)
os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(USERS_DIR, exist_ok=True)

app = FastAPI(title="AutoMail RAG Studio", version="2.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DEFAULT_RECRUITERS = [
    {"id": "rec_1", "company": "HCL Tech", "email": "careers@noida.hclt.com", "role": "Software Engineer"},
    {"id": "rec_2", "company": "Infosys", "email": "engserv@inf.com", "role": "Systems / Full-Stack"},
    {"id": "rec_3", "company": "Mphasis", "email": "hr@mphasis.com", "role": "Software Developer"},
    {"id": "rec_4", "company": "SAP Labs", "email": "sanjukta.sarkar@sap.com", "role": "Engineering Intern"},
    {"id": "rec_5", "company": "Honeywell", "email": "career@hiso.honeywell.com", "role": "Software / AI Engineer"},
]


@app.middleware("http")
async def user_session_middleware(request: Request, call_next):
    uid = request.cookies.get("automail_uid", "")
    is_new = not bool(re.fullmatch(r"[a-f0-9]{16}", uid))
    if is_new:
        uid = secrets.token_hex(8)
    request.state.uid = uid
    response = await call_next(request)
    if is_new:
        response.set_cookie(
            key="automail_uid",
            value=uid,
            httponly=True,
            samesite="lax",
            max_age=60 * 60 * 24 * 90,
        )
    return response


def _user_dir(request: Request) -> str:
    udir = os.path.join(USERS_DIR, request.state.uid)
    os.makedirs(udir, exist_ok=True)
    return udir


def get_user_kb(request: Request) -> KnowledgeBaseRAG:
    uid = request.state.uid
    if uid not in _KB_CACHE:
        udir = _user_dir(request)
        _KB_CACHE[uid] = KnowledgeBaseRAG(
            store_path=os.path.join(udir, "kb_store.json"),
            upload_dir=os.path.join(udir, "uploads"),
        )
    return _KB_CACHE[uid]


def _recruiters_path(request: Request) -> str:
    path = os.path.join(_user_dir(request), "recruiters.json")
    if not os.path.exists(path):
        _save_json_list(path, DEFAULT_RECRUITERS)
    return path


def _history_path(request: Request) -> str:
    return os.path.join(_user_dir(request), "sent_history.json")


def _load_json_list(path: str, default_items=None):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return list(default_items or [])


def _save_json_list(path: str, items: list) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)


class SearchRequest(BaseModel):
    query: str
    top_k: int = 5


class RecruiterCreate(BaseModel):
    company: str
    email: str
    role: str = ""


class GenerateEmailRequest(BaseModel):
    job_description: str
    recipient_email: str = ""
    company_name: str = ""
    sender_name: str = ""
    top_k: int = 5
    groq_api_key: Optional[str] = None


class SendEmailRequest(BaseModel):
    to_email: str
    subject: str
    body: str
    sender_email: Optional[str] = None
    sender_password: Optional[str] = None
    smtp_server: Optional[str] = "smtp.gmail.com"
    smtp_port: Optional[int] = 587
    attach_resume: bool = True


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
async def serve_frontend():
    index_path = os.path.join(STATIC_DIR, "index.html")
    if not os.path.exists(index_path):
        raise HTTPException(status_code=404, detail="Frontend not found")
    return FileResponse(index_path)


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "active_sessions": len(_KB_CACHE),
    }


@app.get("/api/kb")
async def get_kb(request: Request):
    kb = get_user_kb(request)
    return {
        "documents": kb.documents,
        "total_documents": len(kb.documents),
        "total_chunks": len(kb.chunks),
        "primary_resume": kb.get_primary_resume_name(),
    }


@app.get("/api/kb/chunks")
async def get_kb_chunks(request: Request, doc_id: Optional[str] = None):
    kb = get_user_kb(request)
    chunks = kb.chunks
    if doc_id:
        chunks = [c for c in chunks if c["doc_id"] == doc_id]
    return {"chunks": chunks, "count": len(chunks)}


@app.post("/api/kb/upload")
async def upload_kb_document(
    request: Request,
    file: UploadFile = File(...),
    doc_type: str = Form("resume"),
    is_primary_resume: bool = Form(False),
):
    kb = get_user_kb(request)
    allowed_exts = {".pdf", ".txt", ".md"}
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in allowed_exts:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Please upload PDF, TXT, or MD.",
        )

    file_bytes = await file.read()
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    try:
        doc = kb.add_document(
            file_bytes=file_bytes,
            filename=file.filename,
            doc_type=doc_type,
            is_primary_resume=is_primary_resume,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return {
        "message": f"Uploaded and indexed '{file.filename}' into {doc['chunk_count']} chunks.",
        "document": doc,
        "total_chunks": len(kb.chunks),
    }


@app.post("/api/kb/load-sample")
async def load_sample_kb(request: Request):
    kb = get_user_kb(request)
    sample_text = (
        "Candidate: Alex Verma\n"
        "Email: alex.verma@example.com | Phone: +91 9876543210\n"
        "GitHub: https://github.com/alexverma-dev | LinkedIn: https://linkedin.com/in/alexverma-dev\n\n"
        "Education:\n"
        "- B.E. in Computer Science & AI (2023 - 2027), CGPA: 8.5/10\n\n"
        "Experience:\n"
        "- Software Engineering Intern at CloudScale AI (6 months): Built production FastAPI and React web apps, "
        "implemented RAG-based document search chatbots, and automated CI/CD deployments with Docker.\n\n"
        "Projects:\n"
        "1. Real-Time Collaborative Code Runner: React, Node.js, Express, MongoDB, Docker, AWS Lambda, WebSockets.\n"
        "2. RAG Career Assistant: Python, FastAPI, Scikit-learn TF-IDF cosine similarity, Groq LLM, Gmail API.\n"
        "3. Vision Safety Monitor: YOLOv8 real-time object detection and FastAPI inference service.\n\n"
        "Skills: Python, JavaScript, TypeScript, React, Node.js, FastAPI, MongoDB, PostgreSQL, Docker, AWS, RAG, LLMs."
    )
    doc = kb.add_document(
        file_bytes=sample_text.encode("utf-8"),
        filename="sample_candidate_profile.txt",
        doc_type="resume",
        is_primary_resume=False,
    )
    return {
        "message": f"Loaded sample profile into {doc['chunk_count']} chunks for quick demo!",
        "document": doc,
        "total_chunks": len(kb.chunks),
    }


@app.post("/api/kb/{doc_id}/primary")
async def mark_primary_resume(doc_id: str, request: Request):
    kb = get_user_kb(request)
    if not kb.set_primary_resume(doc_id):
        raise HTTPException(status_code=404, detail="Document not found.")
    return {"message": "Primary resume updated.", "primary_resume": kb.get_primary_resume_name()}


@app.delete("/api/kb/{doc_id}")
async def delete_kb_document(doc_id: str, request: Request):
    kb = get_user_kb(request)
    if not kb.delete_document(doc_id):
        raise HTTPException(status_code=404, detail="Document not found.")
    return {"message": "Document removed and index rebuilt.", "total_chunks": len(kb.chunks)}


@app.post("/api/kb/search")
async def search_kb(req: SearchRequest, request: Request):
    kb = get_user_kb(request)
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty.")
    results = kb.search(req.query, top_k=max(1, min(req.top_k, 15)))
    return {"results": results, "count": len(results)}


@app.get("/api/recruiters")
async def list_recruiters(request: Request):
    return {"recruiters": _load_json_list(_recruiters_path(request))}


@app.post("/api/recruiters")
async def add_recruiter(req: RecruiterCreate, request: Request):
    if not req.email.strip() or "@" not in req.email:
        raise HTTPException(status_code=400, detail="Valid email address is required.")
    rpath = _recruiters_path(request)
    recruiters = _load_json_list(rpath)
    entry = {
        "id": f"rec_{str(uuid.uuid4())[:6]}",
        "company": req.company.strip() or "Company",
        "email": req.email.strip(),
        "role": req.role.strip(),
    }
    recruiters.insert(0, entry)
    _save_json_list(rpath, recruiters)
    return {"recruiter": entry, "recruiters": recruiters}


@app.delete("/api/recruiters/{recruiter_id}")
async def delete_recruiter(recruiter_id: str, request: Request):
    rpath = _recruiters_path(request)
    recruiters = _load_json_list(rpath)
    updated = [r for r in recruiters if r["id"] != recruiter_id]
    _save_json_list(rpath, updated)
    return {"recruiters": updated}


@app.post("/api/email/generate")
async def generate_email_endpoint(req: GenerateEmailRequest, request: Request):
    kb = get_user_kb(request)
    if not req.job_description.strip():
        raise HTTPException(status_code=400, detail="Job Description or Role details cannot be empty.")
    if not kb.chunks:
        raise HTTPException(
            status_code=400,
            detail="Knowledge Base is empty. Upload your resume or documents first.",
        )

    search_query = f"{req.company_name} {req.job_description}".strip()
    retrieved = kb.search(search_query, top_k=max(1, min(req.top_k, 10)))

    result = generate_rag_email(
        job_description=req.job_description,
        retrieved_chunks=retrieved,
        recipient_email=req.recipient_email,
        company_name=req.company_name,
        sender_name=req.sender_name,
        api_key=req.groq_api_key,
    )

    if "error" in result:
        raise HTTPException(status_code=500, detail=result["error"])

    return {
        "recipient_email": result.get("recipient_email", req.recipient_email),
        "subject": result.get("subject", ""),
        "body": result.get("body", ""),
        "retrieved_chunks": retrieved,
        "primary_resume": kb.get_primary_resume_name(),
    }


def _load_oauth_tokens() -> dict:
    if os.path.exists(OAUTH_TOKENS_PATH):
        try:
            with open(OAUTH_TOKENS_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def _save_oauth_tokens(tokens: dict) -> None:
    with open(OAUTH_TOKENS_PATH, "w", encoding="utf-8") as f:
        json.dump(tokens, f, ensure_ascii=False, indent=2)


def _oauth_signing_secret() -> bytes:
    raw = (
        os.environ.get("SESSION_SECRET")
        or os.environ.get("GOOGLE_CLIENT_SECRET")
        or os.environ.get("GROQ_API_KEY")
        or "automail-dev-secret"
    )
    return hashlib.sha256(raw.encode("utf-8")).digest()


def _sign_oauth_cookie(payload: dict) -> str:
    raw = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8")).decode("ascii")
    sig = hmac.new(_oauth_signing_secret(), raw.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{raw}.{sig}"


def _verify_oauth_cookie(token_str: Optional[str]) -> Optional[dict]:
    if not token_str or "." not in token_str:
        return None
    try:
        raw, sig = token_str.rsplit(".", 1)
        expected = hmac.new(_oauth_signing_secret(), raw.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        return json.loads(base64.urlsafe_b64decode(raw.encode("ascii")).decode("utf-8"))
    except Exception:
        return None


def _get_oauth_user(request: Request) -> Optional[dict]:
    # Prefer signed cookie (survives Render restarts/redeploys), fallback to local file
    cookie_user = _verify_oauth_cookie(request.cookies.get("automail_oauth_token"))
    if cookie_user and cookie_user.get("access_token"):
        return cookie_user
    session_id = request.cookies.get("automail_oauth_id")
    tokens = _load_oauth_tokens()
    return tokens.get(session_id) if session_id else None


def _get_google_redirect_uri(request: Request) -> str:
    env_uri = os.environ.get("GOOGLE_REDIRECT_URI", "").strip()
    if env_uri:
        return env_uri
    uri = str(request.url_for("google_callback"))
    forwarded_proto = request.headers.get("x-forwarded-proto", "")
    if uri.startswith("http://") and (forwarded_proto == "https" or ".onrender.com" in uri):
        uri = "https://" + uri[len("http://"):]
    return uri


@app.get("/api/auth/google/status")
async def google_auth_status(request: Request):
    client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
    configured = bool(client_id and client_secret)
    server_email_configured = bool(
        (os.environ.get("BREVO_API_KEY") and (os.environ.get("BREVO_SENDER_EMAIL") or os.environ.get("EMAIL_ADDRESS")))
        or os.environ.get("RESEND_API_KEY")
    )

    user_info = _get_oauth_user(request)
    return {
        "oauth_configured": configured,
        "server_email_configured": server_email_configured,
        "connected": bool(user_info and user_info.get("access_token")),
        "email": user_info.get("email") if user_info else None,
    }


@app.get("/auth/google/login")
async def google_login(request: Request):
    client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        raise HTTPException(
            status_code=400,
            detail="GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET are not set in .env / Render environment.",
        )

    state = secrets.token_urlsafe(24)
    redirect_uri = _get_google_redirect_uri(request)
    OAUTH_STATES[state] = redirect_uri

    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "https://www.googleapis.com/auth/gmail.send https://www.googleapis.com/auth/userinfo.email",
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    }
    return RedirectResponse(f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}")


@app.get("/auth/google/callback", name="google_callback")
async def google_callback(request: Request, code: Optional[str] = None, state: Optional[str] = None, error: Optional[str] = None):
    if error:
        return RedirectResponse(f"/?google_error={error}")
    if not code or not state or state not in OAUTH_STATES:
        return RedirectResponse("/?google_error=invalid_oauth_state")

    redirect_uri = OAUTH_STATES.pop(state)
    client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()

    token_resp = http_requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        },
        timeout=20,
    )
    if token_resp.status_code != 200:
        logger.error("Google token exchange failed: %s", token_resp.text)
        return RedirectResponse("/?google_error=token_exchange_failed")

    token_data = token_resp.json()
    granted_scope = token_data.get("scope", "")
    if "https://www.googleapis.com/auth/gmail.send" not in granted_scope:
        logger.warning("User did not grant gmail.send scope. Granted: %s", granted_scope)
        return RedirectResponse("/?google_error=Please+tick+Send+email+on+your+behalf+on+Google+consent+screen")

    access_token = token_data.get("access_token")
    refresh_token = token_data.get("refresh_token")

    user_resp = http_requests.get(
        "https://www.googleapis.com/oauth2/v2/userinfo",
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=15,
    )
    user_email = user_resp.json().get("email", "") if user_resp.status_code == 200 else ""

    oauth_payload = {
        "email": user_email,
        "access_token": access_token,
        "refresh_token": refresh_token,
    }
    session_id = secrets.token_urlsafe(24)
    tokens = _load_oauth_tokens()
    tokens[session_id] = oauth_payload
    _save_oauth_tokens(tokens)

    resp = RedirectResponse("/?google_connected=1")
    resp.set_cookie(
        key="automail_oauth_id",
        value=session_id,
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 30,
    )
    resp.set_cookie(
        key="automail_oauth_token",
        value=_sign_oauth_cookie(oauth_payload),
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 30,
    )
    return resp


@app.post("/api/auth/google/logout")
async def google_logout(request: Request):
    session_id = request.cookies.get("automail_oauth_id")
    if session_id:
        tokens = _load_oauth_tokens()
        if session_id in tokens:
            tokens.pop(session_id)
            _save_oauth_tokens(tokens)
    resp = JSONResponse({"message": "Disconnected Google account."})
    resp.delete_cookie("automail_oauth_id")
    resp.delete_cookie("automail_oauth_token")
    return resp


@app.post("/api/email/send")
async def send_email_endpoint(req: SendEmailRequest, request: Request):
    if not req.to_email.strip() or "@" not in req.to_email:
        raise HTTPException(status_code=400, detail="Valid recipient email address is required.")
    if not req.subject.strip() or not req.body.strip():
        raise HTTPException(status_code=400, detail="Subject and body cannot be empty.")

    kb = get_user_kb(request)
    attachment_path = kb.get_primary_resume_path() if req.attach_resume else None

    # Prefer Google OAuth2 (Gmail API) if user is connected
    session_id = request.cookies.get("automail_oauth_id")
    oauth_user = _get_oauth_user(request)
    refreshed_cookie_val = None

    if oauth_user and oauth_user.get("access_token"):
        success, message, status_code = send_email_gmail_api(
            access_token=oauth_user["access_token"],
            from_email=oauth_user.get("email", "me"),
            to_email=req.to_email,
            subject=req.subject,
            body=req.body,
            attachment_path=attachment_path,
        )
        # Refresh expired access token once if refresh_token is available
        if not success and status_code == 401 and oauth_user.get("refresh_token"):
            refresh_resp = http_requests.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": os.environ.get("GOOGLE_CLIENT_ID", "").strip(),
                    "client_secret": os.environ.get("GOOGLE_CLIENT_SECRET", "").strip(),
                    "refresh_token": oauth_user["refresh_token"],
                    "grant_type": "refresh_token",
                },
                timeout=20,
            )
            if refresh_resp.status_code == 200:
                new_access = refresh_resp.json().get("access_token")
                oauth_user["access_token"] = new_access
                if session_id:
                    tokens = _load_oauth_tokens()
                    tokens[session_id] = oauth_user
                    _save_oauth_tokens(tokens)
                refreshed_cookie_val = _sign_oauth_cookie(oauth_user)
                success, message, _ = send_email_gmail_api(
                    access_token=new_access,
                    from_email=oauth_user.get("email", "me"),
                    to_email=req.to_email,
                    subject=req.subject,
                    body=req.body,
                    attachment_path=attachment_path,
                )
    else:
        brevo_key = os.environ.get("BREVO_API_KEY", "").strip()
        brevo_sender = (os.environ.get("BREVO_SENDER_EMAIL") or os.environ.get("EMAIL_ADDRESS") or "").strip()
        resend_key = os.environ.get("RESEND_API_KEY", "").strip()
        resend_sender = os.environ.get("RESEND_SENDER_EMAIL", "onboarding@resend.dev").strip()

        if brevo_key and brevo_sender:
            success, message = send_email_brevo(
                api_key=brevo_key,
                from_email=brevo_sender,
                to_email=req.to_email,
                subject=req.subject,
                body=req.body,
                attachment_path=attachment_path,
            )
        elif resend_key:
            success, message = send_email_resend(
                api_key=resend_key,
                from_email=resend_sender,
                to_email=req.to_email,
                subject=req.subject,
                body=req.body,
                attachment_path=attachment_path,
            )
        else:
            success, message = send_email(
                to_email=req.to_email,
                subject=req.subject,
                body=req.body,
                attachment_path=attachment_path,
                sender_email=req.sender_email,
                sender_password=req.sender_password,
                smtp_server=req.smtp_server,
                smtp_port=req.smtp_port,
            )

    if not success:
        raise HTTPException(status_code=400, detail=message)

    hpath = _history_path(request)
    history = _load_json_list(hpath)
    history.insert(
        0,
        {
            "id": str(uuid.uuid4())[:8],
            "to_email": req.to_email.strip(),
            "subject": req.subject.strip(),
            "attachment": os.path.basename(attachment_path) if attachment_path else None,
            "sent_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    _save_json_list(hpath, history[:50])

    resp = JSONResponse({"message": message, "history": history[:20]})
    if refreshed_cookie_val:
        resp.set_cookie(
            key="automail_oauth_token",
            value=refreshed_cookie_val,
            httponly=True,
            samesite="lax",
            max_age=60 * 60 * 24 * 30,
        )
    return resp


@app.get("/api/email/history")
async def get_email_history(request: Request):
    return {"history": _load_json_list(_history_path(request))[:20]}
