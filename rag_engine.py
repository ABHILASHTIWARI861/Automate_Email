import json
import os
import re
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional

import numpy as np
from pypdf import PdfReader
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
UPLOAD_DIR = os.path.join(DATA_DIR, "uploads")
KB_STORE_PATH = os.path.join(DATA_DIR, "kb_store.json")


class KnowledgeBaseRAG:
    """Lightweight, Render-friendly RAG engine using overlapping chunking and TF-IDF cosine similarity."""

    def __init__(self, store_path: str = KB_STORE_PATH, upload_dir: str = UPLOAD_DIR):
        self.store_path = store_path
        self.upload_dir = upload_dir
        os.makedirs(os.path.dirname(self.store_path), exist_ok=True)
        os.makedirs(self.upload_dir, exist_ok=True)

        self.documents: List[Dict] = []
        self.chunks: List[Dict] = []
        self._vectorizer: Optional[TfidfVectorizer] = None
        self._chunk_matrix = None

        self._load()
        self._rebuild_index()

    def _load(self) -> None:
        if os.path.exists(self.store_path):
            try:
                with open(self.store_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self.documents = data.get("documents", [])
                self.chunks = data.get("chunks", [])
            except Exception:
                self.documents = []
                self.chunks = []

    def _save(self) -> None:
        with open(self.store_path, "w", encoding="utf-8") as f:
            json.dump(
                {"documents": self.documents, "chunks": self.chunks},
                f,
                ensure_ascii=False,
                indent=2,
            )

    def _rebuild_index(self) -> None:
        if not self.chunks:
            self._vectorizer = None
            self._chunk_matrix = None
            return

        texts = [c["text"] for c in self.chunks]
        self._vectorizer = TfidfVectorizer(
            stop_words="english",
            ngram_range=(1, 2),
            sublinear_tf=True,
        )
        try:
            self._chunk_matrix = self._vectorizer.fit_transform(texts)
        except ValueError:
            # Fallback if all tokens are stop words
            self._vectorizer = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)
            self._chunk_matrix = self._vectorizer.fit_transform(texts)

    @staticmethod
    def extract_text(file_path: str, filename: str) -> str:
        ext = os.path.splitext(filename)[1].lower()
        if ext == ".pdf":
            reader = PdfReader(file_path)
            pages = []
            links = []
            for page in reader.pages:
                txt = page.extract_text() or ""
                if txt.strip():
                    pages.append(txt)
                # Extract clickable hyperlink URIs (e.g. LinkedIn, GitHub, Portfolio)
                annots = page.get("/Annots") or []
                for annot in annots:
                    try:
                        obj = annot.get_object()
                        action = obj.get("/A")
                        if action and "/URI" in action:
                            uri = str(action["/URI"]).strip()
                            if uri.startswith(("http://", "https://")) and uri not in links:
                                links.append(uri)
                    except Exception:
                        pass
            if links:
                pages.append("Embedded Profile Links:\n" + "\n".join(links))
            raw_text = "\n".join(pages)
        else:
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                raw_text = f.read()

        # Normalize excessive whitespace while preserving paragraph breaks
        raw_text = re.sub(r"[ \t]+", " ", raw_text)
        raw_text = re.sub(r"\n{3,}", "\n\n", raw_text)
        return raw_text.strip()

    @staticmethod
    def chunk_text(text: str, chunk_size: int = 500, overlap: int = 100) -> List[str]:
        if not text:
            return []

        paragraphs = [p.strip() for p in re.split(r"\n+", text) if p.strip()]
        chunks: List[str] = []
        current = ""

        for para in paragraphs:
            if len(current) + len(para) + 1 <= chunk_size:
                current = f"{current}\n{para}".strip() if current else para
            else:
                if current:
                    chunks.append(current)
                if len(para) <= chunk_size:
                    # Add overlap tail from previous chunk if helpful
                    tail = current[-overlap:].strip() if current and overlap > 0 else ""
                    current = f"{tail}\n{para}".strip() if tail and len(tail) + len(para) + 1 <= chunk_size else para
                else:
                    # Hard-split very long paragraph with overlap
                    start = 0
                    step = max(chunk_size - overlap, 100)
                    while start < len(para):
                        part = para[start : start + chunk_size].strip()
                        if part:
                            chunks.append(part)
                        start += step
                    current = ""

        if current:
            chunks.append(current)

        return chunks

    def add_document(
        self,
        file_bytes: bytes,
        filename: str,
        doc_type: str = "resume",
        is_primary_resume: bool = False,
        chunk_size: int = 500,
        overlap: int = 100,
    ) -> Dict:
        doc_id = str(uuid.uuid4())[:8]
        safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", filename)
        stored_path = os.path.join(self.upload_dir, f"{doc_id}_{safe_name}")

        with open(stored_path, "wb") as f:
            f.write(file_bytes)

        text = self.extract_text(stored_path, filename)
        if not text:
            if os.path.exists(stored_path):
                os.remove(stored_path)
            raise ValueError(f"Could not extract any readable text from '{filename}'.")

        chunk_texts = self.chunk_text(text, chunk_size=chunk_size, overlap=overlap)

        if is_primary_resume:
            for d in self.documents:
                d["is_primary_resume"] = False
        elif not any(d.get("is_primary_resume") for d in self.documents) and filename.lower().endswith(".pdf"):
            is_primary_resume = True

        doc_record = {
            "id": doc_id,
            "filename": filename,
            "doc_type": doc_type,
            "is_primary_resume": is_primary_resume,
            "file_path": stored_path,
            "char_count": len(text),
            "chunk_count": len(chunk_texts),
            "uploaded_at": datetime.now(timezone.utc).isoformat(),
        }
        self.documents.append(doc_record)

        for idx, c_text in enumerate(chunk_texts):
            self.chunks.append(
                {
                    "id": f"{doc_id}_c{idx}",
                    "doc_id": doc_id,
                    "doc_name": filename,
                    "doc_type": doc_type,
                    "chunk_index": idx,
                    "text": c_text,
                }
            )

        self._save()
        self._rebuild_index()
        return doc_record

    def delete_document(self, doc_id: str) -> bool:
        target = next((d for d in self.documents if d["id"] == doc_id), None)
        if not target:
            return False

        file_path = target.get("file_path")
        if file_path and os.path.exists(file_path):
            try:
                os.remove(file_path)
            except OSError:
                pass

        self.documents = [d for d in self.documents if d["id"] != doc_id]
        self.chunks = [c for c in self.chunks if c["doc_id"] != doc_id]

        if target.get("is_primary_resume") and self.documents:
            pdf_doc = next((d for d in self.documents if d["filename"].lower().endswith(".pdf")), None)
            if pdf_doc:
                pdf_doc["is_primary_resume"] = True

        self._save()
        self._rebuild_index()
        return True

    def set_primary_resume(self, doc_id: str) -> bool:
        found = False
        for d in self.documents:
            if d["id"] == doc_id:
                d["is_primary_resume"] = True
                found = True
            else:
                d["is_primary_resume"] = False
        if found:
            self._save()
        return found

    def get_primary_resume_path(self) -> Optional[str]:
        primary = next((d for d in self.documents if d.get("is_primary_resume")), None)
        if primary and os.path.exists(primary.get("file_path", "")):
            return primary["file_path"]
        return None

    def get_primary_resume_name(self) -> Optional[str]:
        primary = next((d for d in self.documents if d.get("is_primary_resume")), None)
        return primary["filename"] if primary else None

    def search(self, query: str, top_k: int = 5) -> List[Dict]:
        if not self.chunks or self._vectorizer is None or self._chunk_matrix is None:
            return []

        query_vec = self._vectorizer.transform([query])
        scores = cosine_similarity(query_vec, self._chunk_matrix).flatten()

        # Sort descending by similarity score
        ranked_indices = np.argsort(scores)[::-1][:top_k]
        results = []
        for idx in ranked_indices:
            chunk = self.chunks[int(idx)]
            results.append(
                {
                    "id": chunk["id"],
                    "doc_id": chunk["doc_id"],
                    "doc_name": chunk["doc_name"],
                    "doc_type": chunk["doc_type"],
                    "chunk_index": chunk["chunk_index"],
                    "text": chunk["text"],
                    "score": round(float(scores[int(idx)]), 4),
                }
            )
        return results

    def seed_default_resume(self, resume_path: str) -> None:
        if self.documents or not os.path.exists(resume_path):
            return
        with open(resume_path, "rb") as f:
            self.add_document(
                file_bytes=f.read(),
                filename=os.path.basename(resume_path),
                doc_type="resume",
                is_primary_resume=True,
            )
