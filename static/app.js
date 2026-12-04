const state = {
  recruiters: [],
  kb: null,
  googleOAuth: {
    configured: false,
    serverEmailConfigured: false,
    connected: false,
    email: null,
  },
  settings: {
    email: "",
    password: "",
    groqKey: "",
    remember: true,
  },
};

const $ = (id) => document.getElementById(id);

function showToast(msg, type = "info") {
  const toast = $("toast");
  const styles = {
    success: "bg-emerald-950/95 border-emerald-700 text-emerald-200",
    error: "bg-rose-950/95 border-rose-700 text-rose-200",
    info: "bg-slate-900/95 border-indigo-700 text-slate-100",
  };
  toast.className = `fixed bottom-5 right-5 z-50 max-w-md px-4 py-3 rounded-xl shadow-2xl border text-sm font-medium ${styles[type] || styles.info}`;
  toast.textContent = msg;
  toast.classList.remove("hidden");
  setTimeout(() => toast.classList.add("hidden"), 4500);
}

function escapeHtml(str = "") {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

// ---------- Settings (Browser-local Credentials) ----------
function loadSettings() {
  try {
    const saved = localStorage.getItem("automail_sender_cfg");
    if (saved) {
      Object.assign(state.settings, JSON.parse(saved));
    }
  } catch {}
  updateSettingsUI();
}

function updateSettingsUI() {
  $("cfg-email").value = state.settings.email || "";
  $("cfg-password").value = state.settings.password || "";
  $("cfg-groq").value = state.settings.groqKey || "";
  $("cfg-remember").checked = state.settings.remember !== false;

  const oauthConnected = Boolean(state.googleOAuth.connected && state.googleOAuth.email);
  const smtpConfigured = Boolean(state.settings.email && state.settings.password);
  const configured = oauthConnected || smtpConfigured;

  $("sender-dot").className = `w-2 h-2 rounded-full ${configured ? "bg-emerald-400" : "bg-amber-400"}`;
  if (oauthConnected) {
    $("sender-label").textContent = `Google: ${state.googleOAuth.email}`;
  } else if (smtpConfigured) {
    $("sender-label").textContent = state.settings.email;
  } else {
    $("sender-label").textContent = "Sender Email Settings";
  }

  $("google-oauth-badge").textContent = oauthConnected ? `Connected: ${state.googleOAuth.email}` : "Not connected";
  $("google-oauth-badge").className = `text-[11px] ${oauthConnected ? "text-emerald-400" : "text-slate-400"}`;
  $("google-disconnect-btn").classList.toggle("hidden", !oauthConnected);
  $("google-oauth-hint").classList.toggle("hidden", state.googleOAuth.configured);
  if (!state.googleOAuth.configured) {
    $("google-connect-btn").classList.add("opacity-50", "pointer-events-none");
  } else {
    $("google-connect-btn").classList.remove("opacity-50", "pointer-events-none");
  }
}

async function fetchGoogleAuthStatus() {
  try {
    const res = await fetch("/api/auth/google/status");
    const data = await res.json();
    state.googleOAuth = {
      configured: Boolean(data.oauth_configured),
      serverEmailConfigured: Boolean(data.server_email_configured),
      connected: Boolean(data.connected),
      email: data.email || null,
    };
    updateSettingsUI();
  } catch {}
}

$("google-disconnect-btn").addEventListener("click", async () => {
  await fetch("/api/auth/google/logout", { method: "POST" });
  await fetchGoogleAuthStatus();
  showToast("Disconnected Google account.", "info");
});

$("open-settings-btn").addEventListener("click", () => $("settings-modal").classList.remove("hidden"));
$("close-settings-btn").addEventListener("click", () => $("settings-modal").classList.add("hidden"));
$("save-settings-btn").addEventListener("click", () => {
  state.settings.email = $("cfg-email").value.trim();
  state.settings.password = $("cfg-password").value.trim();
  state.settings.groqKey = $("cfg-groq").value.trim();
  state.settings.remember = $("cfg-remember").checked;
  if (state.settings.remember) {
    localStorage.setItem("automail_sender_cfg", JSON.stringify(state.settings));
  } else {
    localStorage.removeItem("automail_sender_cfg");
  }
  updateSettingsUI();
  $("settings-modal").classList.add("hidden");
  showToast("Sender settings updated.", "success");
});
$("clear-settings-btn").addEventListener("click", () => {
  state.settings = { email: "", password: "", groqKey: "", remember: true };
  localStorage.removeItem("automail_sender_cfg");
  updateSettingsUI();
  showToast("Cleared saved credentials.", "info");
});

// ---------- Knowledge Base ----------
async function fetchKB() {
  const res = await fetch("/api/kb");
  const data = await res.json();
  state.kb = data;
  $("stat-docs").textContent = `Docs: ${data.total_documents}`;
  $("stat-chunks").textContent = `Chunks: ${data.total_chunks}`;
  $("primary-resume-badge").textContent = `Attachment: ${data.primary_resume || "None"}`;
  renderKBList(data.documents);
}

function renderKBList(docs) {
  const list = $("kb-list");
  if (!docs.length) {
    list.innerHTML = `<p class="text-xs text-slate-500">No documents indexed yet. Upload your resume above.</p>`;
    return;
  }
  list.innerHTML = docs
    .map(
      (d) => `
    <div class="p-3 rounded-xl bg-slate-950/80 border border-slate-800 flex items-start justify-between gap-2">
      <div class="min-w-0">
        <div class="flex items-center gap-2 flex-wrap">
          <span class="text-xs font-semibold text-slate-200 truncate">${escapeHtml(d.filename)}</span>
          <span class="px-1.5 py-0.5 rounded bg-slate-800 text-[10px] uppercase text-slate-400">${escapeHtml(d.doc_type)}</span>
          ${d.is_primary_resume ? `<span class="px-1.5 py-0.5 rounded bg-emerald-950 text-emerald-300 border border-emerald-800 text-[10px]">Primary Attachment</span>` : ""}
        </div>
        <p class="text-[11px] text-slate-500 mt-1">${d.chunk_count} chunks · ${d.char_count} chars</p>
      </div>
      <div class="flex items-center gap-1.5 shrink-0">
        ${!d.is_primary_resume && d.filename.toLowerCase().endsWith(".pdf") ? `<button onclick="setPrimary('${d.id}')" class="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-[10px] text-slate-300">Set Primary</button>` : ""}
        <button onclick="inspectChunks('${d.id}', '${escapeHtml(d.filename)}')" class="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-[10px] text-indigo-300">Chunks</button>
        <button onclick="deleteDoc('${d.id}')" class="px-2 py-1 rounded bg-rose-950/50 hover:bg-rose-900/60 text-[10px] text-rose-300">Delete</button>
      </div>
    </div>`
    )
    .join("");
}

window.setPrimary = async (docId) => {
  const res = await fetch(`/api/kb/${docId}/primary`, { method: "POST" });
  if (res.ok) {
    showToast("Primary resume attachment updated.", "success");
    fetchKB();
  }
};

window.deleteDoc = async (docId) => {
  const res = await fetch(`/api/kb/${docId}`, { method: "DELETE" });
  if (res.ok) {
    showToast("Document deleted and index rebuilt.", "info");
    fetchKB();
  }
};

window.inspectChunks = async (docId, title = "All Indexed Chunks") => {
  const url = docId ? `/api/kb/chunks?doc_id=${encodeURIComponent(docId)}` : "/api/kb/chunks";
  const res = await fetch(url);
  const data = await res.json();
  $("chunks-modal-title").textContent = `${title} (${data.count} chunks)`;
  $("chunks-modal-body").innerHTML = data.chunks.length
    ? data.chunks
        .map(
          (c) => `
      <div class="p-3 rounded-xl bg-slate-950 border border-slate-800">
        <div class="flex justify-between text-[11px] text-indigo-400 mb-1">
          <span>${escapeHtml(c.doc_name)} · Chunk #${c.chunk_index + 1}</span>
          <span class="text-slate-500">${c.text.length} chars</span>
        </div>
        <p class="text-xs text-slate-300 whitespace-pre-wrap">${escapeHtml(c.text)}</p>
      </div>`
        )
        .join("")
    : `<p class="text-xs text-slate-500">No chunks found.</p>`;
  $("chunks-modal").classList.remove("hidden");
};

$("view-all-chunks-btn").addEventListener("click", () => inspectChunks(null, "All Indexed Chunks"));
$("close-chunks-btn").addEventListener("click", () => $("chunks-modal").classList.add("hidden"));

// File upload & drag/drop
const fileInput = $("file-input");
fileInput.addEventListener("change", () => {
  $("file-label").textContent = fileInput.files[0] ? fileInput.files[0].name : "Click to choose or drag & drop Resume / Docs";
});

const dropzone = $("dropzone");
dropzone.addEventListener("dragover", (e) => {
  e.preventDefault();
  dropzone.classList.add("border-indigo-500");
});
dropzone.addEventListener("dragleave", () => dropzone.classList.remove("border-indigo-500"));
dropzone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropzone.classList.remove("border-indigo-500");
  if (e.dataTransfer.files.length) {
    fileInput.files = e.dataTransfer.files;
    $("file-label").textContent = e.dataTransfer.files[0].name;
  }
});

$("upload-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const file = fileInput.files[0];
  if (!file) return showToast("Please select a PDF, TXT, or MD file.", "error");

  const btn = $("upload-btn");
  btn.disabled = true;
  btn.textContent = "Parsing & Indexing...";

  const formData = new FormData();
  formData.append("file", file);
  formData.append("doc_type", $("doc-type").value);
  formData.append("is_primary_resume", $("is-primary-resume").checked ? "true" : "false");

  try {
    const res = await fetch("/api/kb/upload", { method: "POST", body: formData });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Upload failed");
    showToast(data.message, "success");
    fileInput.value = "";
    $("file-label").textContent = "Click to choose or drag & drop Resume / Docs";
    await fetchKB();
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    btn.disabled = false;
    btn.textContent = "Upload & Index Document";
  }
});

$("load-sample-btn").addEventListener("click", async () => {
  const btn = $("load-sample-btn");
  btn.disabled = true;
  btn.textContent = "Loading...";
  try {
    const res = await fetch("/api/kb/load-sample", { method: "POST" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Failed to load demo profile");
    showToast(data.message, "success");
    await fetchKB();
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    btn.disabled = false;
    btn.textContent = "Load Demo Profile";
  }
});

// Live Similarity Search
$("search-btn").addEventListener("click", async () => {
  const query = $("search-query").value.trim();
  if (!query) return showToast("Enter keywords to search.", "error");

  const res = await fetch("/api/kb/search", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query, top_k: 4 }),
  });
  const data = await res.json();
  const container = $("search-results");
  if (!res.ok) return showToast(data.detail || "Search failed", "error");

  container.innerHTML = data.results.length
    ? data.results
        .map(
          (r) => `
      <div class="p-2.5 rounded-xl bg-slate-950 border border-slate-800">
        <div class="flex justify-between text-[11px] mb-1">
          <span class="text-indigo-400 font-medium">${escapeHtml(r.doc_name)}</span>
          <span class="text-emerald-400 font-mono">Score: ${(r.score * 100).toFixed(1)}%</span>
        </div>
        <p class="text-xs text-slate-300 line-clamp-3">${escapeHtml(r.text)}</p>
      </div>`
        )
        .join("")
    : `<p class="text-xs text-slate-500">No matching chunks found.</p>`;
});

// ---------- Recruiters Searchable Dropdown ----------
async function fetchRecruiters() {
  const res = await fetch("/api/recruiters");
  const data = await res.json();
  state.recruiters = data.recruiters || [];
}

function renderRecruiterDropdown(filterText = "") {
  const dropdown = $("recruiter-dropdown");
  const q = filterText.trim().toLowerCase();
  const matches = state.recruiters.filter(
    (r) =>
      r.company.toLowerCase().includes(q) ||
      r.email.toLowerCase().includes(q) ||
      (r.role || "").toLowerCase().includes(q)
  );
  if (!matches.length) {
    dropdown.classList.add("hidden");
    return;
  }
  dropdown.innerHTML = matches
    .map(
      (r) => `
    <button type="button" onclick="selectRecruiter('${escapeHtml(r.email)}', '${escapeHtml(r.company)}')"
      class="w-full text-left px-3 py-2 hover:bg-slate-800 border-b border-slate-800/70 last:border-0 flex items-center justify-between gap-2">
      <div>
        <div class="text-xs font-medium text-slate-200">${escapeHtml(r.company)} <span class="text-slate-500 font-normal">· ${escapeHtml(r.role || "Hiring")}</span></div>
        <div class="text-[11px] text-indigo-400">${escapeHtml(r.email)}</div>
      </div>
    </button>`
    )
    .join("");
  dropdown.classList.remove("hidden");
}

window.selectRecruiter = (email, company) => {
  $("recruiter-input").value = email;
  $("draft-to").value = email;
  if (!$("company-input").value.trim()) {
    $("company-input").value = company;
  }
  $("recruiter-dropdown").classList.add("hidden");
};

$("recruiter-input").addEventListener("focus", () => renderRecruiterDropdown($("recruiter-input").value));
$("recruiter-input").addEventListener("input", (e) => {
  $("draft-to").value = e.target.value;
  renderRecruiterDropdown(e.target.value);
});
document.addEventListener("click", (e) => {
  if (!e.target.closest("#recruiter-input") && !e.target.closest("#recruiter-dropdown")) {
    $("recruiter-dropdown").classList.add("hidden");
  }
});

$("toggle-add-recruiter").addEventListener("click", () => $("add-recruiter-box").classList.toggle("hidden"));
$("cancel-add-recruiter").addEventListener("click", () => $("add-recruiter-box").classList.add("hidden"));
$("save-recruiter-btn").addEventListener("click", async () => {
  const company = $("new-rec-company").value.trim();
  const email = $("new-rec-email").value.trim();
  const role = $("new-rec-role").value.trim();
  const res = await fetch("/api/recruiters", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ company, email, role }),
  });
  const data = await res.json();
  if (!res.ok) return showToast(data.detail || "Failed to save recruiter", "error");
  state.recruiters = data.recruiters;
  selectRecruiter(email, company);
  $("new-rec-company").value = "";
  $("new-rec-email").value = "";
  $("new-rec-role").value = "";
  $("add-recruiter-box").classList.add("hidden");
  showToast("Recruiter saved to dropdown.", "success");
});

// ---------- Generate RAG Email ----------
$("generate-btn").addEventListener("click", async () => {
  const jd = $("jd-input").value.trim();
  if (!jd) return showToast("Please paste a Job Description or Role.", "error");

  const btn = $("generate-btn");
  btn.disabled = true;
  btn.textContent = "Searching Chunks & Calling LLM...";

  try {
    const res = await fetch("/api/email/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        job_description: jd,
        recipient_email: $("recruiter-input").value.trim(),
        company_name: $("company-input").value.trim(),
        top_k: parseInt($("top-k-select").value, 10),
        groq_api_key: state.settings.groqKey || null,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Generation failed");

    $("draft-to").value = data.recipient_email || $("recruiter-input").value.trim();
    $("draft-subject").value = data.subject || "";
    $("draft-body").value = data.body || "";

    const chunks = data.retrieved_chunks || [];
    $("rag-context-card").classList.remove("hidden");
    $("rag-chunks-badge").textContent = `${chunks.length} chunks matched`;
    $("rag-chunks-list").innerHTML = chunks
      .map(
        (c) => `
      <div class="p-2.5 rounded-xl bg-slate-950 border border-slate-800">
        <div class="flex justify-between text-[11px] mb-1">
          <span class="text-indigo-400 truncate">${escapeHtml(c.doc_name)}</span>
          <span class="text-emerald-400 font-mono">${(c.score * 100).toFixed(1)}%</span>
        </div>
        <p class="text-[11px] text-slate-300 line-clamp-3">${escapeHtml(c.text)}</p>
      </div>`
      )
      .join("");

    showToast("Personalized email drafted from your Knowledge Base!", "success");
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    btn.disabled = false;
    btn.textContent = "Run RAG & Generate Personalized Mail";
  }
});

// ---------- Copy & Open in Gmail (Zero OAuth friction for Recruiters) ----------
$("copy-draft-btn").addEventListener("click", async () => {
  const subject = $("draft-subject").value.trim();
  const body = $("draft-body").value.trim();
  if (!subject && !body) return showToast("Generate or write a draft first.", "error");
  await navigator.clipboard.writeText(`Subject: ${subject}\n\n${body}`);
  showToast("Subject & email body copied to clipboard!", "success");
});

$("open-gmail-btn").addEventListener("click", () => {
  const to = $("draft-to").value.trim();
  const subject = $("draft-subject").value.trim();
  const body = $("draft-body").value.trim();
  if (!subject && !body) return showToast("Generate or write a draft first.", "error");
  const gmailUrl =
    `https://mail.google.com/mail/?view=cm&fs=1` +
    `&to=${encodeURIComponent(to)}` +
    `&su=${encodeURIComponent(subject)}` +
    `&body=${encodeURIComponent(body)}`;
  window.open(gmailUrl, "_blank", "noopener,noreferrer");
});

// ---------- Send Email ----------
$("send-btn").addEventListener("click", async () => {
  const to_email = $("draft-to").value.trim();
  const subject = $("draft-subject").value.trim();
  const body = $("draft-body").value.trim();

  if (!to_email || !subject || !body) {
    return showToast("Recipient email, subject, and body are required.", "error");
  }

  const hasSender =
    state.googleOAuth.connected ||
    state.googleOAuth.serverEmailConfigured ||
    Boolean(state.settings.email && state.settings.password);

  if (!hasSender) {
    $("settings-modal").classList.remove("hidden");
    return showToast("Connect Google in Settings to send directly, or click 'Open in Gmail'.", "info");
  }

  const btn = $("send-btn");
  btn.disabled = true;
  btn.textContent = "Sending...";

  try {
    const res = await fetch("/api/email/send", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        to_email,
        subject,
        body,
        sender_email: state.settings.email || null,
        sender_password: state.settings.password || null,
        attach_resume: $("attach-resume-chk").checked,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Failed to send email");
    showToast(data.message, "success");
    renderHistory(data.history || []);
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    btn.disabled = false;
    btn.textContent = "Send Personalized Mail";
  }
});

async function fetchHistory() {
  const res = await fetch("/api/email/history");
  const data = await res.json();
  renderHistory(data.history || []);
}

function renderHistory(items) {
  const el = $("history-list");
  if (!items.length) {
    el.innerHTML = `<p class="text-xs text-slate-500">No emails sent yet.</p>`;
    return;
  }
  el.innerHTML = items
    .map(
      (h) => `
    <div class="p-2.5 rounded-xl bg-slate-950 border border-slate-800 flex items-center justify-between gap-2">
      <div class="min-w-0">
        <div class="text-xs font-medium text-slate-200 truncate">${escapeHtml(h.subject)}</div>
        <div class="text-[11px] text-slate-400">To: ${escapeHtml(h.to_email)} ${h.attachment ? `· 📎 ${escapeHtml(h.attachment)}` : ""}</div>
      </div>
      <span class="text-[10px] text-slate-500 shrink-0">${new Date(h.sent_at).toLocaleString()}</span>
    </div>`
    )
    .join("");
}

// Init
loadSettings();
fetchGoogleAuthStatus();
fetchKB();
fetchRecruiters();
fetchHistory();

const urlParams = new URLSearchParams(window.location.search);
if (urlParams.get("google_connected")) {
  showToast("Google account connected via OAuth 2.0!", "success");
  window.history.replaceState({}, document.title, "/");
} else if (urlParams.get("google_error")) {
  showToast(`Google OAuth error: ${urlParams.get("google_error")}`, "error");
  window.history.replaceState({}, document.title, "/");
}
