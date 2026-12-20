/* Context War — Frontend Application Controller */

const SAMPLE_SCENARIOS = [
  {
    key: "CASE-001",
    label: "CASE 001 — Standard Eligibility",
    summary: "Rohan Kulkarni · Meridian Tech (Eligible)",
    case_id: "CASE-001",
    question: "Does Rohan Kulkarni qualify for the Meridian Tech placement drive?",
    documents: [
      { id: "D1", text: "Final policy: Meridian Tech requires CGPA >= 7.0 and zero active backlogs." },
      { id: "D2", text: "Official record: Rohan Kulkarni has a CGPA of 7.8." },
      { id: "D3", text: "Official record: Rohan Kulkarni has zero active backlogs." },
    ],
  },
  {
    key: "CASE-002",
    label: "CASE 002 — CGPA Disqualification",
    summary: "Priya Nair · Veloce Systems (Ineligible)",
    case_id: "CASE-002",
    question: "Does Priya Nair qualify for Veloce Systems?",
    documents: [
      { id: "D1", text: "Final policy: Veloce Systems requires CGPA >= 7.5 and zero active backlogs." },
      { id: "D2", text: "Official record: Priya Nair has a CGPA of 6.9." },
      { id: "D3", text: "Official record: Priya Nair has zero active backlogs." },
    ],
  },
  {
    key: "CASE-003",
    label: "CASE 003 — Missing Backlog Record",
    summary: "Kabir Mehta · Solaris Labs (Insufficient Info)",
    case_id: "CASE-003",
    question: "Does Kabir Mehta qualify for Solaris Labs?",
    documents: [
      { id: "D1", text: "Final policy: Solaris Labs requires CGPA >= 7.0 and zero active backlogs." },
      { id: "D2", text: "Official record: Kabir Mehta has a CGPA of 8.2." },
    ],
  },
  {
    key: "CASE-004",
    label: "CASE 004 — Policy Supersession",
    summary: "Ananya Rao · Cobalt Cloud (Final replaces Draft)",
    case_id: "CASE-004",
    question: "Does Ananya Rao qualify for Cobalt Cloud?",
    documents: [
      { id: "D1", text: "Draft policy: Cobalt Cloud requires CGPA >= 8.5." },
      { id: "D2", text: "Final policy: Cobalt Cloud requires CGPA >= 7.0 and zero active backlogs." },
      { id: "D3", text: "Official record: Ananya Rao has a CGPA of 7.4 and zero active backlogs." },
    ],
  },
  {
    key: "CASE-005",
    label: "CASE 005 — Official Correction",
    summary: "Devansh Joshi · Helios Data (Correction flips verdict)",
    case_id: "CASE-005",
    question: "Does Devansh Joshi qualify for Helios Data?",
    documents: [
      { id: "D1", text: "Final policy: Helios Data requires CGPA >= 7.0 and zero active backlogs." },
      { id: "D2", text: "Official record: Devansh Joshi has a CGPA of 6.8 and zero active backlogs." },
      { id: "D3", text: "Official correction to D2: Devansh Joshi has a CGPA of 7.3." },
    ],
  },
  {
    key: "CASE-006",
    label: "CASE 006 — Authority Conflict",
    summary: "Meera Iyer · Vertex AI (Conflicting official records)",
    case_id: "CASE-006",
    question: "Does Meera Iyer qualify for Vertex AI?",
    documents: [
      { id: "D1", text: "Final policy: Vertex AI requires CGPA >= 7.0." },
      { id: "D2", text: "Official record: Meera Iyer has a CGPA of 6.7." },
      { id: "D3", text: "Official record: Meera Iyer has a CGPA of 7.5." },
    ],
  },
  {
    key: "CASE-007",
    label: "CASE 007 — Entity Collision",
    summary: "Neha Verma vs Neha Patel · Identity disambiguation",
    case_id: "CASE-007",
    question: "Does Neha Verma (Roll CS21B014) qualify for Apex Robotics?",
    documents: [
      { id: "D1", text: "Final policy: Apex Robotics requires CGPA >= 7.0." },
      { id: "D2", text: "Official record: Roll CS21B099 Neha Patel has a CGPA of 8.9." },
      { id: "D3", text: "Official record: Roll CS21B014 Neha Verma has a CGPA of 6.5." },
    ],
  },
];

const state = {
  documents: SAMPLE_SCENARIOS[0].documents.map((d) => ({ ...d })),
  analysis: null,
  decisionDna: null,
  simResult: null,
  activeViz: "network",
  activeDnaTab: "report",
  radarSelection: null,
  kgSelectedNode: null,
  kgCache: null,
  demoData: null,
  demoDocs: [],
  currentUser: null,
  authAudience: "INDIVIDUAL",
  authMode: "login",
};

const VIEW_META = {
  landing: ["Context War", "Zero Guesswork. Every Verdict Proven."],
  auth: ["Authentication", "Select Individual Access or Organization Access."],
  account: ["Account Workspace", "Manage your authorized cases, profile, and team."],
  dashboard: ["Intelligence Dashboard", "The Right Evidence. The Correct Decision."],
  workspace: ["Case Workspace", "Configure case metadata and up to 30 authoritative or noisy records."],
  library: ["Document Library", "Manage your personal academic documents and attach them to cases."],
  analysis: ["Analysis & Context Resolution", "Inspect 4-layer extraction, authority resolution, logic, and minimal proof."],
  demo: ["Live Demonstration Mode", "Interactive Asha / Nexa scenario powered by the real deterministic engine."],
  scorer: ["Automated Scoring Engine", "Exact 100-point evaluation (40 decision + 60 minimal evidence)."],
};

// --- Navigation & Panels ---
function switchView(viewName) {
  document.querySelectorAll(".view").forEach((v) => v.classList.remove("active"));
  document.getElementById(`view-${viewName}`).classList.add("active");

  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === viewName);
  });

  const [title, sub] = VIEW_META[viewName] || ["Context War", ""];
  document.getElementById("page-title").textContent = title;
  document.getElementById("page-subtitle").textContent = sub;
  const subHeader = document.getElementById("sub-header");
  if (subHeader) subHeader.classList.toggle("hidden", viewName === "dashboard" || viewName === "auth" || viewName === "landing");
  document.getElementById("sidebar").classList.remove("open");
  document.getElementById("sidebar-backdrop")?.classList.add("hidden");

  if (viewName === "dashboard") loadDashboard();
  if (viewName === "library") loadLibraryView();
  if (viewName === "demo" && !state.demoData) initDemo();
  if (viewName === "scorer") {
    loadObservabilityMetrics();
    loadBenchmarkReport();
  }
  if (viewName === "account") renderAccountPortal();
}

function closeAllPanels(resetRadar = true) {
  document.querySelectorAll(".slide-panel").forEach((p) => {
    p.classList.remove("open");
    p.setAttribute("aria-hidden", "true");
  });
  if (resetRadar && state.radarSelection !== null) {
    state.radarSelection = null;
    renderOrbitalRadar();
  }
}

function openPanel(id) {
  closeAllPanels(false);
  const el = document.getElementById(id);
  el.classList.add("open");
  el.setAttribute("aria-hidden", "false");
}

// --- Dashboard ---
function formatCaseTimestamp(value) {
  if (!value) return "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return String(value).slice(0, 16);
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function renderDecisionDistribution(stats) {
  const svg = document.getElementById("decision-dist-svg");
  const totalEl = document.getElementById("decision-dist-total");
  const legendEl = document.getElementById("decision-dist-legend");
  if (!svg || !totalEl || !legendEl) return;

  const eligible = Number(stats.eligible || 0);
  const ineligible = Number(stats.ineligible || 0);
  const insufficient = Number(stats.insufficient_info || 0);
  const sum = eligible + ineligible + insufficient;
  const total = Number(stats.total ?? sum);
  totalEl.textContent = total;

  const r = 64;
  const circumference = 2 * Math.PI * r;
  const segments = [
    { key: "eligible", label: "Eligible", count: eligible, color: "#10B981", dotClass: "dot-eligible" },
    { key: "ineligible", label: "Ineligible", count: ineligible, color: "#EF4444", dotClass: "dot-ineligible" },
    { key: "insufficient_info", label: "Insufficient Info", count: insufficient, color: "#F59E0B", dotClass: "dot-insufficient" },
  ];

  const baseCircle = `<circle cx="90" cy="90" r="${r}" fill="none" stroke="rgba(255,255,255,0.06)" stroke-width="18"></circle>`;
  if (sum <= 0) {
    svg.innerHTML = baseCircle;
    legendEl.innerHTML = `<p class="help-text">No cases analyzed yet. Distribution will appear once decisions are recorded.</p>`;
    return;
  }

  let offset = 0;
  const arcs = segments
    .filter((s) => s.count > 0)
    .map((s) => {
      const frac = s.count / sum;
      const dash = frac * circumference;
      const pct = (frac * 100).toFixed(1);
      const circle = `<circle cx="90" cy="90" r="${r}" fill="none" stroke="${s.color}" stroke-width="18" stroke-dasharray="${dash.toFixed(2)} ${circumference.toFixed(2)}" stroke-dashoffset="${(-offset).toFixed(2)}" stroke-linecap="butt" transform="rotate(-90 90 90)"><title>${escapeHtml(s.label)}: ${s.count} (${pct}%)</title></circle>`;
      offset += dash;
      return circle;
    })
    .join("");
  svg.innerHTML = baseCircle + arcs;

  legendEl.innerHTML = segments
    .map((s) => {
      const pct = sum > 0 ? `${((s.count / sum) * 100).toFixed(1)}%` : "—";
      return `<div class="dist-legend-row">
        <span class="dist-legend-label"><span class="status-dot ${s.dotClass}"></span>${escapeHtml(s.label)}</span>
        <span class="dist-legend-meta mono"><strong>${s.count}</strong> <span>${pct}</span></span>
      </div>`;
    })
    .join("");
}

async function loadDashboard() {
  try {
    const res = await fetch("/api/cases");
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    const s = data.stats || {};
    const total = Number(s.total || 0);
    const eligible = Number(s.eligible || 0);
    const ineligible = Number(s.ineligible || 0);
    const insufficient = Number(s.insufficient_info || 0);

    document.getElementById("stat-total").textContent = total;
    document.getElementById("stat-eligible").textContent = eligible;
    document.getElementById("stat-ineligible").textContent = ineligible;
    document.getElementById("stat-insufficient").textContent = insufficient;

    const pctText = (val) => (total > 0 ? `${((val / total) * 100).toFixed(1)}% of total` : "—");
    const eligPctEl = document.getElementById("stat-eligible-pct");
    const ineligPctEl = document.getElementById("stat-ineligible-pct");
    const insuffPctEl = document.getElementById("stat-insufficient-pct");
    if (eligPctEl) eligPctEl.textContent = pctText(eligible);
    if (ineligPctEl) ineligPctEl.textContent = pctText(ineligible);
    if (insuffPctEl) insuffPctEl.textContent = pctText(insufficient);

    renderDecisionDistribution({ total, eligible, ineligible, insufficient_info: insufficient });

    const tbody = document.getElementById("recent-cases-body");
    if (!data.recent_cases || !data.recent_cases.length) {
      tbody.innerHTML = `<tr><td colspan="7" class="empty-cell">No cases analyzed yet. Click "Analyze New Case" or load a sample scenario.</td></tr>`;
      return;
    }
    tbody.innerHTML = data.recent_cases
      .map(
        (c) => `
      <tr>
        <td class="mono"><strong>${escapeHtml(c.case_id)}</strong></td>
        <td title="${escapeHtml(c.question)}">${escapeHtml(c.question)}</td>
        <td><span class="badge badge-${c.decision}"><span class="status-dot dot-${c.decision === "eligible" ? "eligible" : c.decision === "ineligible" ? "ineligible" : "insufficient"}"></span>${c.decision.toUpperCase()}</span></td>
        <td class="mono">${(c.evidence || []).map((e) => `<span class="ev-chip">${escapeHtml(e)}</span>`).join(" ") || "—"}</td>
        <td class="mono">${c.doc_count ?? "—"}</td>
        <td class="mono text-muted-cell" title="${escapeHtml(c.created_at || "")}">${escapeHtml(formatCaseTimestamp(c.created_at))}</td>
        <td><button class="btn btn-ghost btn-inspect" onclick="loadSavedCase(${c.id})">Inspect</button></td>
      </tr>`
      )
      .join("");
  } catch (err) {
    console.error("Failed to load dashboard:", err);
  }
}

window.loadSavedCase = async function (recordId) {
  const res = await fetch(`/api/cases/${recordId}`);
  if (!res.ok) return;
  const data = await res.json();
  document.getElementById("input-case-id").value = data.case_id;
  document.getElementById("input-question").value = data.question;
  state.documents = data.documents;
  state.analysis = data.analysis;
  renderDocList();
  renderAnalysis();
  switchView("analysis");
};

// --- Case Workspace ---
function ensureDocMetaMap() {
  if (!state.docMeta) state.docMeta = {};
  return state.docMeta;
}

function setWorkspaceUploadStatus(message, tone = "info") {
  const statusEl = document.getElementById("workspace-upload-status");
  if (!statusEl) return;
  if (!message) {
    statusEl.className = "ws-upload-status hidden";
    statusEl.textContent = "";
    return;
  }
  statusEl.className = `ws-upload-status is-${tone}`;
  statusEl.textContent = message;
}

function renderDocList() {
  const metaMap = ensureDocMetaMap();
  const docs = state.documents || [];
  const total = docs.length;
  const maxDocs = 30;

  const counter = document.getElementById("doc-counter");
  if (counter) {
    counter.textContent = `${total} / ${maxDocs} Documents`;
    counter.className = `status-pill mono ${total > maxDocs ? "status-ineligible" : "status-neutral"}`;
  }

  let extractedCount = 0;
  let reviewCount = 0;
  let failedCount = 0;
  docs.forEach((doc) => {
    const m = metaMap[doc.id];
    if (!m) return;
    if (m.extraction_status === "success") extractedCount += 1;
    else if (m.extraction_status === "needs_review" || m.extraction_status === "partial") reviewCount += 1;
    else if (m.extraction_status === "failed") failedCount += 1;
  });

  const setTxt = (id, val) => {
    const el = document.getElementById(id);
    if (el) el.textContent = val;
  };
  setTxt("ws-pkt-total", `${total} / ${maxDocs}`);
  setTxt("ws-pkt-extracted", extractedCount);
  setTxt("ws-pkt-review", reviewCount);
  setTxt("ws-pkt-failed", failedCount);

  const capFill = document.getElementById("ws-capacity-fill");
  if (capFill) {
    const pct = Math.min(100, (total / maxDocs) * 100);
    capFill.style.width = `${pct.toFixed(1)}%`;
    capFill.classList.toggle("is-over", total > maxDocs);
  }

  const readinessEl = document.getElementById("ws-analyze-readiness");
  if (readinessEl) {
    if (total === 0) {
      readinessEl.textContent = "Add documents to begin analysis.";
    } else if (total > maxDocs) {
      readinessEl.textContent = `Packet exceeds limit (${total}/${maxDocs}). Remove ${total - maxDocs} record(s).`;
    } else if (failedCount > 0) {
      readinessEl.textContent = `${failedCount} failed record(s) — review before analyzing.`;
    } else if (reviewCount > 0) {
      readinessEl.textContent = `${reviewCount} record(s) flagged for review.`;
    } else {
      readinessEl.textContent = `Ready to analyze ${total} record${total === 1 ? "" : "s"}.`;
    }
  }

  const container = document.getElementById("doc-list-preview");
  if (!container) return;
  if (!total) {
    container.innerHTML = `<div class="ws-empty-packet">
      <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="var(--gold)" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>
      <strong>Packet is empty</strong>
      <p class="help-text">Upload a PDF, DOCX, PNG, JPG, JSON, or TXT file, add an individual record, or attach from your Document Library.</p>
    </div>`;
    return;
  }

  container.innerHTML = docs
    .map((doc, idx) => {
      const m = metaMap[doc.id] || null;
      let statusBadge = `<span class="status-pill status-neutral">Manual</span>`;
      if (m && m.extraction_status) {
        if (m.extraction_status === "success") statusBadge = `<span class="status-pill status-eligible">Extracted</span>`;
        else if (m.extraction_status === "needs_review" || m.extraction_status === "partial") statusBadge = `<span class="status-pill status-insufficient">Needs Review</span>`;
        else if (m.extraction_status === "failed") statusBadge = `<span class="status-pill status-ineligible">Failed</span>`;
        else statusBadge = `<span class="status-pill status-neutral">${escapeHtml(m.extraction_status)}</span>`;
      }
      const metaChips = [];
      if (m && m.file_type) metaChips.push(`<span class="ws-fmt-chip mono">${escapeHtml(m.file_type)}</span>`);
      if (m && m.filename) metaChips.push(`<span class="help-text mono" title="${escapeHtml(m.filename)}">${escapeHtml(m.filename)}</span>`);
      if (m && m.extraction_method) metaChips.push(`<span class="ws-fmt-chip mono">${escapeHtml(m.extraction_method)}</span>`);
      if (m && m.ocr_confidence !== null && m.ocr_confidence !== undefined) {
        metaChips.push(`<span class="ws-fmt-chip mono">OCR ${(m.ocr_confidence * 100).toFixed(0)}%</span>`);
      }
      if (m && m.page_count) {
        metaChips.push(`<span class="ws-fmt-chip mono">${m.page_count}p</span>`);
      }
      const reviewNote =
        m && Array.isArray(m.review_reasons) && m.review_reasons.length
          ? `<div class="ws-doc-warning">${m.review_reasons.map((r) => escapeHtml(r)).join(" • ")}</div>`
          : "";
      return `
    <div class="doc-item">
      <div class="doc-item-head">
        <div class="doc-item-id-group">
          <span class="doc-id-tag">${escapeHtml(doc.id)}</span>
          ${statusBadge}
        </div>
        <div class="doc-item-actions">
          <button class="btn btn-sm btn-ghost" onclick="editDoc(${idx})">Edit</button>
          <button class="btn btn-sm btn-danger-outline" onclick="removeDoc(${idx})">Remove</button>
        </div>
      </div>
      ${metaChips.length ? `<div class="doc-item-meta">${metaChips.join("")}</div>` : ""}
      <div class="doc-item-text">${escapeHtml(doc.text)}</div>
      ${reviewNote}
    </div>`;
    })
    .join("");
}

window.editDoc = function (idx) {
  const doc = state.documents[idx];
  const newText = prompt(`Edit text for ${doc.id}:`, doc.text);
  if (newText !== null && newText.trim()) {
    state.documents[idx].text = newText.trim();
    renderDocList();
  }
};

window.removeDoc = function (idx) {
  const doc = state.documents[idx];
  if (doc && state.docMeta) delete state.docMeta[doc.id];
  state.documents.splice(idx, 1);
  renderDocList();
};

function addDocument() {
  const idInput = document.getElementById("input-doc-id");
  const textInput = document.getElementById("input-doc-text");
  const msg = document.getElementById("doc-validation-msg");
  const id = idInput.value.trim();
  const text = textInput.value.trim();

  msg.textContent = "";
  if (!id || !text) {
    msg.textContent = "Both Document ID and Document Text are required.";
    return;
  }
  if (state.documents.length >= 30) {
    msg.textContent = "Maximum 30 documents allowed per case.";
    return;
  }
  if (state.documents.some((d) => d.id.toLowerCase() === id.toLowerCase())) {
    msg.textContent = `Duplicate Document ID "${id}". Each document must have a unique ID.`;
    return;
  }

  state.documents.push({ id, text });
  idInput.value = "";
  textInput.value = "";
  renderDocList();
}

function parseBulkDocuments(raw) {
  const msg = document.getElementById("doc-validation-msg");
  msg.textContent = "";
  const trimmed = raw.trim();
  if (!trimmed) return;

  let parsed = [];
  if (trimmed.startsWith("[")) {
    try {
      const arr = JSON.parse(trimmed);
      parsed = arr.map((x) => ({ id: String(x.id).trim(), text: String(x.text).trim() }));
    } catch {
      msg.textContent = "Invalid JSON array format.";
      return;
    }
  } else {
    const lines = trimmed.split(/\r?\n/).filter((l) => l.trim());
    for (const line of lines) {
      const m = line.match(/^([A-Za-z0-9_-]+)\s*[:\-]\s*(.+)$/);
      if (m) {
        parsed.push({ id: m[1].trim(), text: m[2].trim() });
      }
    }
  }

  if (!parsed.length) {
    msg.textContent = "Could not parse any records. Use 'D1: text' per line or JSON array.";
    return;
  }

  const existingIds = new Set(state.documents.map((d) => d.id.toLowerCase()));
  for (const item of parsed) {
    if (state.documents.length >= 30) {
      msg.textContent = "Stopped at 30-document maximum limit.";
      break;
    }
    if (!existingIds.has(item.id.toLowerCase())) {
      state.documents.push(item);
      existingIds.add(item.id.toLowerCase());
    }
  }
  renderDocList();
}

async function runAnalysis() {
  const caseId = document.getElementById("input-case-id").value.trim() || "CASE001";
  const question = document.getElementById("input-question").value.trim();
  const msg = document.getElementById("doc-validation-msg");
  msg.textContent = "";

  if (!question) {
    msg.textContent = "Please enter an eligibility question.";
    return;
  }
  if (!state.documents.length) {
    msg.textContent = "Please add at least 1 document.";
    return;
  }
  if (state.documents.length > 30) {
    msg.textContent = "Maximum 30 documents allowed.";
    return;
  }

  const btn = document.getElementById("btn-run-analysis");
  btn.disabled = true;
  btn.textContent = "Analyzing...";

  try {
    const res = await fetch("/api/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ case_id: caseId, question, documents: state.documents }),
    });
    if (!res.ok) {
      const err = await res.json();
      msg.textContent = err.detail || "Validation error.";
      return;
    }
    state.analysis = await res.json();
    renderAnalysis();
    switchView("analysis");
  } finally {
    btn.disabled = false;
    btn.textContent = "Analyze Case";
  }
}

// --- Render Analysis & Visualizations ---
function renderAnalysis() {
  const a = state.analysis;
  const emptyEl = document.getElementById("analysis-empty");
  const contentEl = document.getElementById("analysis-content");

  if (!a) {
    emptyEl.classList.remove("hidden");
    contentEl.classList.add("hidden");
    return;
  }

  emptyEl.classList.add("hidden");
  contentEl.classList.remove("hidden");

  // Result Banner with Decision Transition
  const banner = document.getElementById("result-banner");
  const isValidationFailed = a.verification_status === "failed";
  const bannerState = isValidationFailed ? "insufficient_info" : a.decision;
  banner.className = `result-banner state-${bannerState}`;
  void banner.offsetWidth;
  banner.classList.add("animate-decision");
  const badge = document.getElementById("result-badge");
  badge.textContent = isValidationFailed
    ? `${a.decision.toUpperCase()} · UNVERIFIED`
    : a.decision.toUpperCase();

  const headlines = {
    eligible: "ELIGIBLE — All Mandatory Requirements Proven",
    ineligible: "INELIGIBLE — Disqualifying Evidence Established",
    insufficient_info: "INSUFFICIENT_INFO — Missing or Conflicting Evidence",
  };
  document.getElementById("result-headline").textContent = isValidationFailed
    ? "UNVERIFIED — Independent Proof Validation Failed"
    : headlines[a.decision];
  document.getElementById("result-summary").textContent = a.evaluation.reason_summary;
  const pvStatus = a.proof_validation && a.proof_validation.status ? `Proof validation: ${a.proof_validation.status}. ` : "";
  document.getElementById("result-opt-note").textContent = pvStatus + a.optimization_note;

  // Populate verdict metadata chips
  const caseChip = document.getElementById("result-case-chip");
  if (caseChip) caseChip.textContent = a.case_id || document.getElementById("input-case-id")?.value || "CASE";
  const verifyChip = document.getElementById("result-verify-chip");
  if (verifyChip) {
    const vStatus = a.verification_status || (isValidationFailed ? "failed" : "verified");
    verifyChip.className = `status-pill ${vStatus === "failed" ? "status-ineligible" : "status-eligible"}`;
    verifyChip.textContent = vStatus === "failed" ? "UNVERIFIED" : "VERIFIED PROOF";
  }
  const evCountChip = document.getElementById("result-ev-count-chip");
  if (evCountChip) evCountChip.textContent = `${a.evidence.length} / 5 Evidence`;

  // Populate Verdict Breakdown Strip from real backend fields
  const clauses = a.evaluation.clause_evaluations || [];
  const tCount = clauses.filter((c) => c.result === "TRUE").length;
  const fCount = clauses.filter((c) => c.result === "FALSE").length;
  const uCount = clauses.filter((c) => c.result === "UNKNOWN").length;
  const docStatuses = a.resolution.document_statuses || [];
  const missingList = (a.evaluation.missing_attributes || []).filter((m) => !a.resolution.resolved_facts[m]);
  const conflictsList = a.resolution.conflicts || [];

  const setVb = (id, val) => {
    const el = document.getElementById(id);
    if (el) el.textContent = val;
  };
  setVb("vb-rules", clauses.length);
  setVb("vb-rules-sub", clauses.length ? `${tCount} TRUE · ${fCount} FALSE · ${uCount} UNKNOWN` : "No binding rules active");
  setVb("vb-proof", `${a.evidence.length} / ${docStatuses.length}`);
  setVb("vb-missing", missingList.length);
  setVb("vb-missing-sub", missingList.length ? missingList.join(", ") : "None flagged");
  setVb("vb-conflicts", conflictsList.length);
  setVb("vb-conflicts-sub", conflictsList.length ? "Equal-authority contradiction(s)" : "No unresolved conflicts");

  document.getElementById("result-evidence-pills").innerHTML = a.evidence
    .map((id, idx) => `<button class="ev-pill" style="animation-delay:${idx * 50}ms" onclick="inspectEvidence('${escapeHtml(id)}')">${escapeHtml(id)}</button>`)
    .join("");

  // Timeline / Context Resolution
  const timeline = document.getElementById("resolution-timeline");
  const corrections = Object.values(a.resolution.resolved_facts).filter((f) => f.correction_chain.length);

  timeline.innerHTML = a.resolution.document_statuses
    .map((ds, idx) => {
      const isEv = a.evidence.includes(ds.doc_id);
      const corrText = corrections
        .filter((c) => c.proof_doc_ids.includes(ds.doc_id))
        .map((c) => `<div class="help-text"><strong>Correction:</strong> ${escapeHtml(String(c.previous_value ?? "N/A"))} &rarr; ${escapeHtml(String(c.corrected_value))}</div>`)
        .join("");
      return `
      <div class="timeline-card status-${ds.status}${isEv ? " is-minimal-proof" : ""}" style="animation-delay:${idx * 35}ms" onclick="inspectEvidence('${escapeHtml(ds.doc_id)}')">
        <div class="doc-item-head">
          <span class="doc-id-tag">${escapeHtml(ds.doc_id)}</span>
          <span class="auth-badge auth-${ds.authority}">${ds.authority.replace("_", " ")}</span>
        </div>
        <div style="margin:6px 0;font-size:12px;">
          <strong>Status:</strong> ${ds.status}${ds.superseded_by ? ` (Superseded by ${escapeHtml(ds.superseded_by)})` : ""}
          ${isEv ? ' <span class="badge badge-indigo">MINIMAL PROOF</span>' : ' <span class="badge badge-neutral">NOT SELECTED</span>'}
        </div>
        <div class="help-text">${escapeHtml(ds.reason)}</div>
        ${corrText}
      </div>`;
    })
    .join("");

  // Active Clauses
  const clausesEl = document.getElementById("clauses-list");
  if (!a.evaluation.clause_evaluations.length) {
    clausesEl.innerHTML = `<div class="clause-item"><strong>No binding policy clauses active.</strong><p class="help-text">Drafts alone cannot establish binding requirements.</p></div>`;
  } else {
    clausesEl.innerHTML = a.evaluation.clause_evaluations
      .map((c) => {
        const cls = c.result === "TRUE" ? "eligible" : c.result === "FALSE" ? "ineligible" : "insufficient_info";
        return `
        <div class="clause-item">
          <div class="doc-item-head">
            <strong>${escapeHtml(c.description)}</strong>
            <span class="badge badge-${cls}">${c.result}</span>
          </div>
          <div class="help-text">Source Policy: <button class="ev-pill" style="padding:2px 6px;font-size:11px;" onclick="inspectEvidence('${escapeHtml(c.source_doc_id)}')">${escapeHtml(c.source_doc_id)}</button></div>
        </div>`;
      })
      .join("");
  }

  // Resolved Student Facts + Missing
  const factsEl = document.getElementById("facts-list");
  const factEntries = Object.values(a.resolution.resolved_facts);
  const missingEntries = a.evaluation.missing_attributes.filter(
    (m) => !a.resolution.resolved_facts[m]
  );

  let factsHtml = factEntries
    .map((f) => {
      if (f.status === "CONFLICT") {
        return `
        <div class="fact-item" style="border-left:4px solid var(--amber);">
          <div class="doc-item-head">
            <strong class="mono">${escapeHtml(f.attribute)}</strong>
            <span class="badge badge-insufficient_info">CONFLICT</span>
          </div>
          <div class="help-text">Conflicting records (${f.conflict_doc_ids.join(" vs ")}): ${f.conflict_values.map((v) => escapeHtml(String(v))).join(" vs ")}</div>
        </div>`;
      }
      if (f.status === "UNKNOWN") {
        return `
        <div class="fact-item" style="border-left:4px solid var(--amber);">
          <div class="doc-item-head">
            <strong class="mono">${escapeHtml(f.attribute)}</strong>
            <span class="badge badge-insufficient_info">EVIDENCE NOT FOUND</span>
          </div>
          <div class="help-text">Pending / unavailable in official records.</div>
        </div>`;
      }
      return `
      <div class="fact-item">
        <div class="doc-item-head">
          <strong class="mono">${escapeHtml(f.attribute)} = ${escapeHtml(String(f.value))}</strong>
          <span class="badge badge-eligible">ESTABLISHED</span>
        </div>
        <div class="help-text">Proof: ${f.proof_doc_ids.map((id) => `<button class="ev-pill" style="padding:2px 6px;font-size:11px;" onclick="inspectEvidence('${escapeHtml(id)}')">${escapeHtml(id)}</button>`).join(" ")}</div>
      </div>`;
    })
    .join("");

  factsHtml += missingEntries
    .map(
      (m) => `
    <div class="fact-item" style="border-left:4px solid var(--amber);">
      <div class="doc-item-head">
        <strong class="mono">${escapeHtml(m)}</strong>
        <span class="badge badge-insufficient_info">Evidence Not Found</span>
      </div>
      <div class="help-text">Required by policy, but missing from submitted official records.</div>
    </div>`
    )
    .join("");

  factsEl.innerHTML = factsHtml || `<p class="help-text">No student facts extracted.</p>`;

  renderAISidePanel();
  renderVisualization(state.activeViz);
  renderOrbitalRadar();
  loadDecisionDna(a.case_id);
}

// --- Interactive Orbital Evidence & Proof Radar ---
async function ensureRadarCaseLoaded() {
  if (state.analysis) {
    renderOrbitalRadar();
    return;
  }
  const labelEl = document.getElementById("radar-case-label");
  if (labelEl) labelEl.textContent = "Loading case...";
  try {
    const demoRes = await fetch("/api/demo/asha-nexa");
    if (demoRes.ok) {
      const demo = await demoRes.json();
      state.documents = demo.documents.map((d) => ({ ...d }));
      const anRes = await fetch("/api/analyze?save=false", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          case_id: demo.case_id,
          question: demo.question,
          documents: state.documents,
        }),
      });
      if (anRes.ok) {
        state.analysis = await anRes.json();
        renderOrbitalRadar();
        return;
      }
    }
  } catch (err) {
    console.error("Radar init error:", err);
  }
  if (labelEl) labelEl.textContent = "Unavailable — run Analyze Case";
}

function renderOrbitalRadar() {
  const svg = document.getElementById("orbital-radar-svg");
  const labelEl = document.getElementById("radar-case-label");
  const resetBtn = document.getElementById("radar-reset-btn");
  const relBar = document.getElementById("radar-relation-bar");
  if (!svg) return;

  const a = state.analysis;
  if (!a) {
    if (labelEl) labelEl.textContent = "No active case";
    svg.innerHTML = `<circle cx="180" cy="110" r="38" fill="none" stroke="rgba(232,168,73,0.25)" stroke-width="1"/><circle cx="180" cy="110" r="68" fill="none" stroke="rgba(232,168,73,0.15)" stroke-width="1"/><circle cx="180" cy="110" r="98" fill="none" stroke="rgba(255,255,255,0.08)" stroke-width="1"/><text x="180" y="114" text-anchor="middle" font-size="11" fill="#71717a">Analyze a case to populate</text>`;
    return;
  }

  if (labelEl) labelEl.textContent = `${a.case_id} · ${a.decision.toUpperCase()} (${a.evidence.length} proof)`;
  if (resetBtn) resetBtn.classList.toggle("hidden", state.radarSelection === null);

  // Orbit coordinates preserving original geometry (r=38, r=68, r=98)
  const slots = [
    { cx: 131, cy: 73, ring: 0 },
    { cx: 245, cy: 85, ring: 1 },
    { cx: 181, cy: 175, ring: 2 },
    { cx: 95, cy: 135, ring: 2 },
    { cx: 265, cy: 145, ring: 2 },
  ];

  const evIds = a.evidence.slice(0, 5);
  const dsMap = Object.fromEntries(a.resolution.document_statuses.map((d) => [d.doc_id, d]));

  const selectedNodeIdx = evIds.indexOf(state.radarSelection);
  const selectedRing = selectedNodeIdx >= 0 ? slots[selectedNodeIdx].ring : -1;

  const rings = [
    { r: 38, baseStroke: "rgba(232,168,73,0.28)" },
    { r: 68, baseStroke: "rgba(232,168,73,0.16)" },
    { r: 98, baseStroke: "rgba(255,255,255,0.08)" },
  ];

  const ringSvg = rings
    .map((rg, idx) => {
      const emph = idx === selectedRing || state.radarSelection === "PROOF";
      const stroke = emph ? "rgba(245,185,66,0.65)" : rg.baseStroke;
      const sw = emph ? 1.6 : 1;
      return `<circle class="radar-ring" cx="180" cy="110" r="${rg.r}" fill="none" stroke="${stroke}" stroke-width="${sw}"/>`;
    })
    .join("");

  const linksSvg = evIds
    .map((docId, idx) => {
      const slot = slots[idx] || slots[2];
      const active = state.radarSelection === docId || state.radarSelection === "PROOF";
      if (!active) return "";
      return `<line x1="${slot.cx}" y1="${slot.cy}" x2="180" y2="110" stroke="#E8A849" stroke-width="1.5" stroke-dasharray="3 3"/>`;
    })
    .join("");

  const nodesSvg = evIds
    .map((docId, idx) => {
      const slot = slots[idx] || slots[2];
      const ds = dsMap[docId];
      const auth = ds ? ds.authority : "OFFICIAL_RECORD";
      const strokeColor =
        auth === "FINAL_POLICY" || auth === "POLICY_ADDENDUM"
          ? "#E8A849"
          : a.decision === "ineligible"
          ? "#ef4444"
          : a.decision === "insufficient_info"
          ? "#f59e0b"
          : "#10b981";
      const isSelected = state.radarSelection === docId;
      const isDimmed = state.radarSelection !== null && state.radarSelection !== "PROOF" && !isSelected;
      const cls = `radar-node${isSelected ? " is-selected" : ""}${isDimmed ? " is-dimmed" : ""}`;
      return `
      <g class="${cls}" role="button" tabindex="0" data-doc-id="${escapeHtml(docId)}" aria-label="Inspect document ${escapeHtml(docId)} (${escapeHtml(auth)})" transform="translate(${slot.cx - 19}, ${slot.cy - 11})">
        <rect width="38" height="22" rx="4" fill="#141210" stroke="${strokeColor}" stroke-width="1.2"/>
        <text x="19" y="14" text-anchor="middle" font-size="10" font-weight="700" fill="#F4F4F5">${escapeHtml(docId)}</text>
      </g>`;
    })
    .join("");

  const proofSelected = state.radarSelection === "PROOF";
  const proofSvg = `
    <g class="radar-proof-btn${proofSelected ? " is-selected" : ""}" role="button" tabindex="0" aria-label="Inspect Proof Explanation for ${escapeHtml(a.case_id)}" transform="translate(180, 110)">
      <circle cx="0" cy="0" r="19" fill="#171411" stroke="#E8A849" stroke-width="1.5"/>
      <text x="0" y="3.5" text-anchor="middle" font-size="8.5" font-weight="700" fill="#F5B942">PROOF</text>
    </g>`;

  svg.innerHTML = ringSvg + linksSvg + nodesSvg + proofSvg;

  // Bind click & keyboard events
  svg.querySelectorAll(".radar-node").forEach((node) => {
    const docId = node.dataset.docId;
    const activate = () => selectRadarNode(docId);
    node.addEventListener("click", (e) => {
      e.stopPropagation();
      activate();
    });
    node.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        activate();
      }
    });
  });

  const proofBtn = svg.querySelector(".radar-proof-btn");
  if (proofBtn) {
    const activateProof = () => selectRadarProof();
    proofBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      activateProof();
    });
    proofBtn.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        activateProof();
      }
    });
  }

  if (relBar) {
    if (state.radarSelection === "PROOF") {
      relBar.innerHTML = `<strong>PROOF:</strong> ${escapeHtml(a.decision.toUpperCase())} established by [${evIds.map(escapeHtml).join(", ")}]`;
    } else if (state.radarSelection && a.evidence_reasons[state.radarSelection]) {
      relBar.innerHTML = `<strong>${escapeHtml(state.radarSelection)}:</strong> ${escapeHtml(a.evidence_reasons[state.radarSelection])}`;
    } else {
      relBar.innerHTML = `Click any document node (${evIds.map(escapeHtml).join(", ")}) or <strong>PROOF</strong> to inspect.`;
    }
  }
}

function selectRadarNode(docId) {
  state.radarSelection = docId;
  renderOrbitalRadar();
  inspectEvidence(docId);
}

function selectRadarProof() {
  const a = state.analysis;
  if (!a) return;
  state.radarSelection = "PROOF";
  renderOrbitalRadar();

  const evIds = a.evidence;
  const dsMap = Object.fromEntries(a.resolution.document_statuses.map((d) => [d.doc_id, d]));

  // Build plain-language collective explanation from actual backend clauses & facts
  const clauseText = a.evaluation.clause_evaluations
    .map((c) => `${c.description} (${c.result})`)
    .join("; ");
  const factText = Object.values(a.resolution.resolved_facts)
    .filter((f) => f.status === "ESTABLISHED")
    .map((f) => `${f.attribute} = ${f.value}`)
    .join(", ");

  let collectiveExplanation = a.evaluation.reason_summary;
  if (a.decision === "eligible" && clauseText && factText) {
    collectiveExplanation = `Active policy criteria (${clauseText}) are satisfied by established records (${factText}).`;
  } else if (a.decision === "ineligible") {
    const failed = a.evaluation.clause_evaluations.filter((c) => c.result === "FALSE");
    collectiveExplanation = `Disqualifying evidence proves failure of: ${failed.map((f) => f.description).join(", ") || "mandatory criterion"}.`;
  } else if (a.decision === "insufficient_info") {
    const gaps = [...a.evaluation.missing_attributes, ...a.evaluation.conflicting_attributes];
    collectiveExplanation = `Cannot establish a definitive verdict due to unresolved ${gaps.join(", ") || "policy/fact gaps"}.`;
  }

  const allInPacket = evIds.every((id) => state.documents.some((d) => d.id === id));
  const uniqueIds = new Set(evIds).size === evIds.length;
  const withinFive = evIds.length >= 1 && evIds.length <= 5;
  const allCovered = a.decision !== "insufficient_info";

  document.getElementById("drawer-doc-title").textContent = `Proof Explanation · ${a.case_id}`;
  document.getElementById("evidence-drawer-body").innerHTML = `
    <div style="margin-bottom:14px;">
      <span class="badge badge-${a.decision}">${a.decision.toUpperCase()}</span>
      <span class="badge badge-neutral" style="margin-left:6px;">${evIds.length} Selected IDs</span>
    </div>
    <div class="card" style="padding:14px;">
      <strong>Proof Explanation</strong>
      <p class="help-text" style="margin-top:6px;">${escapeHtml(collectiveExplanation)}</p>
    </div>
    <div class="card" style="padding:14px;">
      <strong>Minimum Evidence &amp; Necessity</strong>
      <div style="display:flex;flex-direction:column;gap:10px;margin-top:8px;">
        ${evIds
          .map((id) => {
            const ds = dsMap[id];
            const reason = a.evidence_reasons[id] || (ds ? ds.reason : "Required proof record.");
            const ifRemoved =
              a.decision === "eligible"
                ? "Removing this record would leave its supported requirement unproven (INSUFFICIENT_INFO)."
                : a.decision === "ineligible"
                ? "Removing this record would remove the disqualifying proof."
                : "Needed to document the unresolved requirement or conflict.";
            return `
            <div style="border:1px solid var(--border);border-radius:6px;padding:10px;background:var(--surface-elevated);">
              <div class="doc-item-head">
                <button class="ev-pill" onclick="selectRadarNode('${escapeHtml(id)}')">${escapeHtml(id)}</button>
                <span class="auth-badge">${ds ? ds.authority : "RECORD"}</span>
              </div>
              <p class="help-text"><strong>Establishes:</strong> ${escapeHtml(reason)}</p>
              <p class="help-text"><strong>If removed:</strong> ${escapeHtml(ifRemoved)}</p>
            </div>`;
          })
          .join("")}
      </div>
    </div>
    <div class="card" style="padding:14px;">
      <strong>Proof Validation</strong>
      <ul style="margin:8px 0 0;padding-left:18px;font-size:12px;color:var(--text-secondary);">
        <li>Selected count: <strong class="mono">${evIds.length}</strong> (1–5 limit: ${withinFive ? "Pass" : "Fail"})</li>
        <li>All IDs exist in packet: <strong>${allInPacket ? "Pass" : "Fail"}</strong></li>
        <li>Distinct IDs (no duplicates): <strong>${uniqueIds ? "Pass" : "Fail"}</strong></li>
        <li>All required criteria covered: <strong>${allCovered ? "Pass" : "Incomplete (Insufficient Info)"}</strong></li>
      </ul>
    </div>`;

  openPanel("evidence-drawer");
}

async function loadDecisionDna(caseId) {
  state.simResult = null;
  try {
    const res = await fetch(`/api/context-war/${encodeURIComponent(caseId)}/decision-dna`);
    if (res.ok) {
      state.decisionDna = await res.json();
      renderDnaTab(state.activeDnaTab);
      return;
    }
  } catch {
    // Fallback if case was run with save=false (e.g. Live Demo)
  }
  // Persist/compute via simulate with no-op? Better: call /api/analyze?save=true once or build from analysis
  try {
    const res = await fetch(`/api/analyze?save=true`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        case_id: state.analysis.case_id,
        question: state.analysis.question,
        documents: state.documents,
      }),
    });
    if (res.ok) {
      const dnaRes = await fetch(`/api/context-war/${encodeURIComponent(caseId)}/decision-dna`);
      if (dnaRes.ok) {
        state.decisionDna = await dnaRes.json();
        renderDnaTab(state.activeDnaTab);
      }
    }
  } catch (err) {
    console.error("Decision DNA load error:", err);
  }
}

function renderDnaTab(tab) {
  state.activeDnaTab = tab;
  document.querySelectorAll("#dna-tabs .tab-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.dna === tab);
  });

  const container = document.getElementById("dna-content");
  const dna = state.decisionDna;
  if (!container || !dna) return;

  if (tab === "report") {
    const integrity = dna.minimum_proof.proof_integrity;
    container.innerHTML = `
      <div class="analysis-two-col">
        <div class="clause-item">
          <span class="eyebrow">DECISION DNA · ${escapeHtml(dna.case_id)}</span>
          <h4 style="margin:6px 0;">Decision: <span class="badge badge-${dna.decision}">${dna.decision.toUpperCase()}</span></h4>
          <p class="help-text"><strong>Decision Basis:</strong> ${escapeHtml(dna.decision_basis)}</p>
          <p class="help-text"><strong>Minimum Proof:</strong> <span class="mono">${dna.minimum_proof.selected_evidence.map((e) => escapeHtml(e.doc_id)).join(", ")}</span> — ${escapeHtml(dna.minimum_proof.proof_summary)}</p>
          <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px;">
            <span class="badge ${integrity.all_ids_in_packet ? "badge-eligible" : "badge-ineligible"}">All IDs in Packet: ${integrity.all_ids_in_packet ? "YES" : "NO"}</span>
            <span class="badge ${integrity.within_five_limit ? "badge-eligible" : "badge-ineligible"}">&le; 5 Proof Limit: ${integrity.within_five_limit ? "YES" : "NO"}</span>
            <span class="badge ${integrity.unique_ids ? "badge-eligible" : "badge-ineligible"}">Unique IDs: ${integrity.unique_ids ? "YES" : "NO"}</span>
          </div>
        </div>
        <div class="clause-item">
          <strong>Policy Criteria</strong>
          <ul style="margin:8px 0 12px;padding-left:18px;font-size:13px;">
            ${dna.policy_criteria.length ? dna.policy_criteria.map((c) => `<li>${escapeHtml(c.description)}: <strong>${c.status}</strong> (${escapeHtml(c.source_doc_id)})</li>`).join("") : "<li>No binding policy criteria active</li>"}
          </ul>
          <strong>Decision Sensitivity</strong>
          <ul style="margin:6px 0 0;padding-left:18px;font-size:12px;color:var(--text-soft);">
            ${dna.decision_sensitivity.hints.length ? dna.decision_sensitivity.hints.map((h) => `<li>${escapeHtml(h)}</li>`).join("") : "<li>No sensitivity hints available.</li>"}
          </ul>
        </div>
      </div>`;
    return;
  }

  if (tab === "proof") {
    const mp = dna.minimum_proof;
    container.innerHTML = `
      <p style="margin-top:0;font-weight:700;">${escapeHtml(mp.proof_summary)}</p>
      <div class="timeline-grid" style="margin-bottom:16px;">
        ${mp.selected_evidence
          .map(
            (item) => `
          <div class="timeline-card status-ACTIVE" onclick="inspectEvidence('${escapeHtml(item.doc_id)}')">
            <div class="doc-item-head">
              <span class="doc-id-tag">${escapeHtml(item.doc_id)}</span>
              <span class="auth-badge auth-${item.evidence_type}">${item.evidence_type.replace("_", " ")}</span>
            </div>
            <p class="help-text"><strong>Reason:</strong> ${escapeHtml(item.reason_for_inclusion)}</p>
            ${item.policy_clauses_supported.length ? `<div class="help-text"><strong>Clauses:</strong> ${item.policy_clauses_supported.map(escapeHtml).join("; ")}</div>` : ""}
            ${item.student_attributes_established.length ? `<div class="help-text mono"><strong>Attributes:</strong> ${item.student_attributes_established.map(escapeHtml).join(", ")}</div>` : ""}
            ${item.correction_dependencies.length ? `<div class="help-text"><strong>Dependencies:</strong> ${item.correction_dependencies.map(escapeHtml).join("; ")}</div>` : ""}
          </div>`
          )
          .join("")}
      </div>
      <h4 style="margin:0 0 8px;">Excluded Records (${mp.excluded_records.length})</h4>
      <div class="table-wrap">
        <table class="data-table">
          <thead><tr><th>Doc ID</th><th>Type</th><th>Resolution</th><th>Reason for Exclusion</th></tr></thead>
          <tbody>
            ${mp.excluded_records.length ? mp.excluded_records.map((ex) => `<tr><td class="mono">${escapeHtml(ex.doc_id)}</td><td>${escapeHtml(ex.evidence_type)}</td><td>${escapeHtml(ex.status)}</td><td>${escapeHtml(ex.reason_for_exclusion)}</td></tr>`).join("") : `<tr><td colspan="4" class="empty-cell">All submitted documents were required in the minimal proof.</td></tr>`}
          </tbody>
        </table>
      </div>`;
    return;
  }

  if (tab === "authority") {
    const trail = dna.authority_trail;
    container.innerHTML = `
      <div class="authority-scroll-hint help-text">Scroll horizontally on narrow screens to view all 9 columns. Click or press Enter on any row to inspect evidence.</div>
      <div class="table-wrap authority-table-wrap" role="region" aria-label="Authority trail table" tabindex="0">
        <table class="data-table authority-table">
          <thead>
            <tr>
              <th class="authority-sticky-col">Doc ID</th>
              <th>Source Type</th>
              <th>Claimed Issuer</th>
              <th>Approval</th>
              <th>Verification</th>
              <th>Effective Date</th>
              <th>Target &amp; Scope</th>
              <th>Relationships</th>
              <th>Outcome</th>
            </tr>
          </thead>
          <tbody>
            ${trail.documents
              .map(
                (d) => `
              <tr tabindex="0" role="button" aria-label="Inspect ${escapeHtml(d.doc_id)}" onclick="inspectEvidence('${escapeHtml(d.doc_id)}')" onkeydown="if(event.key==='Enter'||event.key===' '){event.preventDefault();inspectEvidence('${escapeHtml(d.doc_id)}');}" style="cursor:pointer;">
                <td class="mono authority-sticky-col"><strong>${escapeHtml(d.doc_id)}</strong></td>
                <td><span class="auth-badge auth-${d.source_type}">${escapeHtml(d.source_type.replace(/_/g, " "))}</span></td>
                <td>${escapeHtml(d.claimed_issuing_authority)}</td>
                <td>${escapeHtml(d.approval_status)}</td>
                <td><span class="badge ${d.verification_status === "Verified" ? "badge-eligible" : d.verification_status === "Invalid" ? "badge-ineligible" : "badge-insufficient_info"}">${escapeHtml(d.verification_status)}</span></td>
                <td class="mono">${escapeHtml(d.effective_date)}</td>
                <td>${escapeHtml(d.target_entity)}<br><span class="help-text">${escapeHtml(d.applicable_scope)}</span></td>
                <td class="mono" style="font-size:11px;">${d.relationships.length ? d.relationships.map((r) => `${escapeHtml(r.source_doc_id)} ${escapeHtml(r.relation)} ${escapeHtml(r.target_doc_id)}`).join("<br>") : "—"}</td>
                <td class="authority-outcome-cell"><strong>${escapeHtml(d.resolution_outcome)}</strong>${d.in_minimum_proof ? ' <span class="badge badge-indigo">PROOF</span>' : ""}</td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>`;
    return;
  }

  // What-If Simulator Tab
  if (tab === "graph") {
    if (state.kgCache && state.kgCache.case_id === dna.case_id) {
      renderKnowledgeGraphContent(container, state.kgCache);
      return;
    }
    container.innerHTML = `<p class="help-text">Loading Evidence Knowledge Graph...</p>`;
    fetch(`/api/context-war/${encodeURIComponent(dna.case_id)}/knowledge-graph`)
      .then((r) => r.json())
      .then((kg) => {
        state.kgCache = kg;
        state.kgSelectedNode = null;
        renderKnowledgeGraphContent(container, kg);
      });
    return;
  }

  if (tab === "uncertainty") {
    container.innerHTML = `<p class="help-text">Loading Uncertainty Intelligence...</p>`;
    fetch(`/api/context-war/${encodeURIComponent(dna.case_id)}/uncertainty`)
      .then((r) => r.json())
      .then((unc) => {
        const attrs = Object.values(unc.attributes || {});
        container.innerHTML = `
          <div class="help-text" style="margin-bottom:10px;">
            Established: <strong>${unc.summary.established_count}</strong> · Missing: <strong>${unc.summary.missing_count}</strong> · Conflicts: <strong>${unc.summary.conflict_count}</strong>
          </div>
          <div class="table-wrap">
            <table class="data-table">
              <thead><tr><th>Attribute</th><th>Status</th><th>Value</th><th>Provenance</th><th>Explanation</th></tr></thead>
              <tbody>
                ${attrs.length ? attrs.map((at) => `<tr><td class="mono">${escapeHtml(at.attribute)}</td><td><strong>${escapeHtml(at.status)}</strong></td><td class="mono">${escapeHtml(String(at.value ?? "None"))}</td><td>${escapeHtml(at.provenance_status)}</td><td title="${escapeHtml(at.explanation)}">${escapeHtml(at.explanation)}</td></tr>`).join("") : `<tr><td colspan="5" class="empty-cell">No attributes evaluated.</td></tr>`}
              </tbody>
            </table>
          </div>`;
      });
    return;
  }

  if (tab === "replay") {
    container.innerHTML = `<p class="help-text">Loading Decision History...</p>`;
    fetch(`/api/context-war/${encodeURIComponent(dna.case_id)}/history`)
      .then(async (r) => {
        if (!r.ok) {
          const msg = await parseApiError(
            r,
            r.status === 401
              ? "Audit authorization is required to view historical runs in this environment."
              : "Unable to load decision history."
          );
          throw new Error(msg);
        }
        return r.json();
      })
      .then((hist) => {
        const runs = hist.runs || [];
        container.innerHTML = `
          <div id="replay-diff-box" class="delta-banner hidden"></div>
          <div class="table-wrap">
            <table class="data-table">
              <thead><tr><th>Request ID</th><th>Engine</th><th>Decision</th><th>Evidence</th><th>Action</th></tr></thead>
              <tbody>
                ${runs.length ? runs.map((rn) => `<tr><td class="mono">${escapeHtml(rn.request_id)}</td><td class="mono">${escapeHtml(rn.engine_version)}</td><td><span class="badge badge-${rn.decision}">${rn.decision.toUpperCase()}</span></td><td class="mono">${rn.evidence.join(", ")}</td><td><button class="btn btn-ghost btn-inspect" onclick="triggerReplay('${escapeHtml(rn.request_id)}')">Replay</button></td></tr>`).join("") : `<tr><td colspan="5" class="empty-cell">No historical runs recorded yet.</td></tr>`}
              </tbody>
            </table>
          </div>`;
      })
      .catch((err) => {
        container.innerHTML = `
          <div class="validation-msg" role="alert">${escapeHtml(err.message || "Failed to load decision history.")}</div>
          <button type="button" class="btn btn-sm btn-ghost" style="margin-top:8px;" onclick="renderDnaTab('replay')">Retry</button>`;
      });
    return;
  }

  const facts = dna.decision_sensitivity.mutable_facts;
  const currentCgpa = facts.cgpa ? facts.cgpa.value : 7.2;
  const currentBacklogs = facts.active_backlogs ? facts.active_backlogs.value : 0;

  container.innerHTML = `
    <div class="sim-grid">
      <div class="sim-controls-box">
        <span class="eyebrow">IMMUTABLE BASELINE PRESERVED</span>
        <h4 style="margin:6px 0 12px;">Simulate Fact &amp; Policy Changes</h4>
        <div class="form-group">
          <label for="sim-cgpa">Simulate Student CGPA (Baseline: ${escapeHtml(String(currentCgpa ?? "N/A"))})</label>
          <div class="inline-form">
            <input id="sim-cgpa" type="text" value="${escapeHtml(String(currentCgpa ?? "6.8"))}" />
            <button class="btn btn-sm btn-primary" onclick="runWhatIf([{action:'set_fact', attribute:'cgpa', value: document.getElementById('sim-cgpa').value}])">Simulate CGPA</button>
          </div>
        </div>
        <div class="form-group">
          <label for="sim-backlogs">Simulate Active Backlogs (Baseline: ${escapeHtml(String(currentBacklogs ?? "N/A"))})</label>
          <div class="inline-form">
            <input id="sim-backlogs" type="text" value="${escapeHtml(String(currentBacklogs ?? "1"))}" />
            <button class="btn btn-sm btn-primary" onclick="runWhatIf([{action:'set_fact', attribute:'active_backlogs', value: parseInt(document.getElementById('sim-backlogs').value, 10)}])">Simulate Backlogs</button>
          </div>
        </div>
        <div class="demo-controls" style="margin-top:12px;margin-bottom:0;">
          <button class="btn btn-sm btn-warning-outline" onclick="simulateRemoveBacklog()">Remove Backlog Record</button>
          <button class="btn btn-sm btn-ghost" onclick="runWhatIf([{action:'add_doc', doc_id:'SIM_CONFLICT', text:'Official record: Asha has a CGPA of 6.1.'}])">+ Introduce Conflict</button>
          <button class="btn btn-sm btn-ghost" onclick="state.simResult=null; renderDnaTab('simulator')">Reset Simulation</button>
        </div>
      </div>
      <div id="sim-output-panel">
        ${renderSimComparison()}
      </div>
    </div>`;
}

function renderSimComparison() {
  const s = state.simResult;
  if (!s) {
    return `<div class="sim-col"><p class="help-text">Run any What-If mutation on the left to invoke the real backend engine against an isolated copy of this case.</p></div>`;
  }
  return `
    <div class="sim-compare-grid">
      <div class="sim-col">
        <span class="eyebrow">ORIGINAL BASELINE</span>
        <div style="margin:6px 0;"><span class="badge badge-${s.original_decision}">${s.original_decision.toUpperCase()}</span></div>
        <div class="help-text mono">Evidence: [${s.original_evidence.join(", ")}]</div>
      </div>
      <div class="sim-col" style="border-color:var(--accent);">
        <span class="eyebrow">SIMULATED OUTCOME</span>
        <div style="margin:6px 0;"><span class="badge badge-${s.simulated_decision}">${s.simulated_decision.toUpperCase()}</span></div>
        <div class="help-text mono">Evidence: [${s.simulated_evidence.join(", ")}]</div>
      </div>
    </div>
    <div class="delta-banner">${escapeHtml(s.why_changed)}</div>
    ${s.changed_criteria.length ? `<div class="clause-item"><strong>Changed Criteria</strong><ul style="margin:6px 0 0;padding-left:18px;font-size:12px;">${s.changed_criteria.map((c) => `<li>${escapeHtml(c.criterion)}: ${c.original} &rarr; <strong>${c.simulated}</strong></li>`).join("")}</ul></div>` : ""}`;
}

window.runWhatIf = async function (mutations) {
  const a = state.analysis;
  if (!a) return;
  const res = await fetch(`/api/context-war/${encodeURIComponent(a.case_id)}/simulate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      mutations,
      baseline_case_id: a.case_id,
      baseline_question: a.question,
      baseline_documents: state.documents,
    }),
  });
  if (res.ok) {
    state.simResult = await res.json();
    const out = document.getElementById("sim-output-panel");
    if (out) out.innerHTML = renderSimComparison();
  }
};

window.simulateRemoveBacklog = function () {
  const backlogDoc = state.documents.find((d) => /backlog/i.test(d.text) && !/requires|policy/i.test(d.text));
  if (backlogDoc) {
    window.runWhatIf([{ action: "remove_doc", doc_id: backlogDoc.id }]);
  }
};

// --- Visualizations (SVG with crisp depth) ---
function renderVisualization(kind) {
  state.activeViz = kind;
  document.querySelectorAll("#viz-tabs .tab-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.viz === kind);
  });

  const container = document.getElementById("viz-container");
  container.classList.remove("viz-enter");
  void container.offsetWidth;
  container.classList.add("viz-enter");
  const a = state.analysis;
  if (!a) return;

  if (kind === "flow") {
    const docs = a.resolution.document_statuses.slice(0, 4);
    const stepPalette = [
      { stroke: "#f59e0b", fill: "#16120b", icon: "shield", label: "Policy Check" },
      { stroke: "#3b82f6", fill: "#0d1522", icon: "doc", label: "Draft Review" },
      { stroke: "#a855f7", fill: "#150f22", icon: "db", label: "Record Analysis" },
      { stroke: "#10b981", fill: "#0a1c16", icon: "doc", label: "Record Verification" },
    ];
    const authStepName = {
      FINAL_POLICY: "Policy Check",
      POLICY_ADDENDUM: "Addendum Check",
      OFFICIAL_CORRECTION: "Correction Check",
      OFFICIAL_RECORD: "Record Verification",
      DRAFT_POLICY: "Draft Review",
      UNOFFICIAL_NOISE: "Noise Filter",
      UNKNOWN: "Document Review",
    };

    const isElig = a.decision === "eligible";
    const isInelig = a.decision === "ineligible";
    const verStroke = isElig ? "#22c55e" : isInelig ? "#ef4444" : "#f59e0b";
    const verFill = isElig ? "#0b2216" : isInelig ? "#221012" : "#21180b";
    const verLabel = isElig ? "Eligible" : isInelig ? "Ineligible" : "Insufficient Info";

    const totalCards = docs.length + 1;
    const cardW = 152;
    const cardH = 122;
    const gap = 36;
    const startX = 16;
    const svgW = Math.max(880, startX * 2 + totalCards * cardW + (totalCards - 1) * gap);
    const cardY = 44;
    const midY = cardY + cardH / 2;

    const iconMarkup = (type, color) => {
      if (type === "shield") {
        return `<path d="M12 3l7 3v5c0 4.5-3 8.2-7 9.5C8 19.2 5 15.5 5 11V6l7-3z" fill="none" stroke="${color}" stroke-width="1.8"/><path d="M9 12l2 2 4-4" fill="none" stroke="${color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>`;
      }
      if (type === "db") {
        return `<ellipse cx="12" cy="6" rx="7" ry="2.6" fill="none" stroke="${color}" stroke-width="1.8"/><path d="M5 6v6c0 1.4 3.1 2.6 7 2.6s7-1.2 7-2.6V6M5 12v6c0 1.4 3.1 2.6 7 2.6s7-1.2 7-2.6v-6" fill="none" stroke="${color}" stroke-width="1.8"/>`;
      }
      return `<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8l-5-5z" fill="none" stroke="${color}" stroke-width="1.8"/><path d="M14 3v5h5M9 13h6M9 17h4" fill="none" stroke="${color}" stroke-width="1.8" stroke-linecap="round"/>`;
    };

    const cardsMarkup = docs
      .map((d, i) => {
        const pal = stepPalette[i % stepPalette.length];
        const x = startX + i * (cardW + gap);
        const stepTitle = authStepName[d.authority] || pal.label;
        const shortAuth = d.authority.replace("_", " ").replace(/\b\w/g, (c) => c.toUpperCase()).replace("Final Policy", "Final Policy");
        const connX1 = x + cardW;
        const connX2 = connX1 + gap;
        const connMid = (connX1 + connX2) / 2;
        const checkSymbol = d.status === "CONFLICTING" ? "!" : "✓";

        return `
        <g transform="translate(${x}, ${cardY})" style="cursor:pointer" onclick="inspectEvidence('${escapeHtml(d.doc_id)}')">
          <rect width="${cardW}" height="${cardH}" rx="11" fill="${pal.fill}" stroke="${pal.stroke}" stroke-width="1.6"/>
          <g transform="translate(${cardW / 2 - 12}, 20)">${iconMarkup(pal.icon, pal.stroke)}</g>
          <text x="${cardW / 2}" y="68" text-anchor="middle" font-size="13" font-weight="700" fill="#f8fafc">${escapeHtml(stepTitle)}</text>
          <text x="${cardW / 2}" y="88" text-anchor="middle" font-size="10.5" fill="#9ca3af">${escapeHtml(d.doc_id)} – ${escapeHtml(shortAuth)}</text>
        </g>
        <line x1="${connX1}" y1="${midY}" x2="${connX2}" y2="${midY}" stroke="${pal.stroke}" stroke-width="1.8"/>
        <circle cx="${connMid}" cy="${midY}" r="9.5" fill="${pal.stroke}"/>
        <text x="${connMid}" y="${midY + 3.5}" text-anchor="middle" font-size="11" font-weight="800" fill="#ffffff">${checkSymbol}</text>`;
      })
      .join("");

    const finalX = startX + docs.length * (cardW + gap);
    const finalIcon = isElig
      ? `<circle cx="${cardW / 2}" cy="34" r="14" fill="${verStroke}"/><path d="M${cardW / 2 - 6} 34l4 4 8-8" fill="none" stroke="#ffffff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>`
      : `<circle cx="${cardW / 2}" cy="34" r="14" fill="${verStroke}"/><text x="${cardW / 2}" y="39" text-anchor="middle" font-size="15" font-weight="800" fill="#ffffff">!</text>`;

    container.innerHTML = `
      <svg viewBox="0 0 ${svgW} 210" width="100%" height="210">
        ${cardsMarkup}
        <!-- Top radial burst ticks on final outcome card -->
        <line x1="${finalX + cardW / 2 - 14}" y1="${cardY - 12}" x2="${finalX + cardW / 2 - 9}" y2="${cardY - 5}" stroke="${verStroke}" stroke-width="1.8" stroke-linecap="round"/>
        <line x1="${finalX + cardW / 2}" y1="${cardY - 15}" x2="${finalX + cardW / 2}" y2="${cardY - 6}" stroke="${verStroke}" stroke-width="1.8" stroke-linecap="round"/>
        <line x1="${finalX + cardW / 2 + 14}" y1="${cardY - 12}" x2="${finalX + cardW / 2 + 9}" y2="${cardY - 5}" stroke="${verStroke}" stroke-width="1.8" stroke-linecap="round"/>
        <g transform="translate(${finalX}, ${cardY})">
          <rect width="${cardW}" height="${cardH}" rx="11" fill="${verFill}" stroke="${verStroke}" stroke-width="2"/>
          ${finalIcon}
          <text x="${cardW / 2}" y="68" text-anchor="middle" font-size="15" font-weight="800" fill="#f8fafc">${escapeHtml(verLabel)}</text>
          <text x="${cardW / 2}" y="89" text-anchor="middle" font-size="10.5" fill="#cbd5e1">Proof: [${escapeHtml(a.evidence.join(", "))}]</text>
        </g>
      </svg>`;
    return;
  }

  if (kind === "hierarchy") {
    const tiers = [
      { label: "1. Official Corrections & Policy Addendums", types: ["OFFICIAL_CORRECTION", "POLICY_ADDENDUM"], color: "#FF6B1A" },
      { label: "2. Final Policies & Official Records", types: ["FINAL_POLICY", "OFFICIAL_RECORD"], color: "#38BDF8" },
      { label: "3. Draft Policies (Non-Binding)", types: ["DRAFT_POLICY"], color: "#F59E0B" },
      { label: "4. Unofficial Noise (Ignored)", types: ["UNOFFICIAL_NOISE"], color: "#71717A" },
    ];
    container.innerHTML = tiers
      .map((t) => {
        const docs = a.resolution.document_statuses.filter((d) => t.types.includes(d.authority));
        return `
        <div style="border-left:3px solid ${t.color};background:#14161D;padding:12px 14px;margin-bottom:8px;border-radius:8px;border-top:1px solid rgba(255,255,255,0.08);border-right:1px solid rgba(255,255,255,0.08);border-bottom:1px solid rgba(255,255,255,0.08);">
          <strong style="font-size:13px;color:#F8FAFC;">${t.label}</strong>
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:6px;">
            ${docs.length ? docs.map((d) => `<button class="ev-pill" onclick="inspectEvidence('${escapeHtml(d.doc_id)}')">${escapeHtml(d.doc_id)} (${d.status})</button>`).join("") : `<span class="help-text">None in packet</span>`}
          </div>
        </div>`;
      })
      .join("");
    return;
  }

  if (kind === "coverage") {
    if (!a.evaluation.clause_evaluations.length) {
      container.innerHTML = `<p class="help-text">No active policy clauses to map coverage.</p>`;
      return;
    }
    container.innerHTML = `
      <table class="data-table">
        <thead><tr><th>Policy Clause</th><th>Policy Doc</th><th>Result</th><th>Fact Proof Docs</th></tr></thead>
        <tbody>
          ${a.evaluation.clause_evaluations
            .map(
              (c) => `
            <tr>
              <td>${escapeHtml(c.description)}</td>
              <td class="mono">${escapeHtml(c.source_doc_id)}</td>
              <td><span class="badge badge-${c.result === "TRUE" ? "eligible" : c.result === "FALSE" ? "ineligible" : "insufficient_info"}">${c.result}</span></td>
              <td class="mono">${(c.supporting_fact_docs[0] || c.disqualifying_fact_docs[0] || c.pending_fact_docs[0] || ["Missing"]).join(", ")}</td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>`;
    return;
  }

  // Default: Evidence Network SVG (Curved Bezier Document-to-Verdict Flowchart)
  const docs = a.resolution.document_statuses;
  const colWidth = 860;
  const cardW = 248;
  const cardH = 54;
  const gapY = 14;
  const startY = 20;
  const svgH = Math.max(280, docs.length * (cardH + gapY) + startY * 2 - gapY);
  const midY = svgH / 2;

  const isEligible = a.decision === "eligible";
  const isIneligible = a.decision === "ineligible";
  const verStroke = isEligible ? "#10b981" : isIneligible ? "#ef4444" : "#f59e0b";
  const verFill = isEligible ? "#091d16" : isIneligible ? "#210f12" : "#1e160a";
  const verText = isEligible ? "#34d399" : isIneligible ? "#f87171" : "#fbbf24";

  const authLabelMap = {
    FINAL_POLICY: "Final Policy",
    POLICY_ADDENDUM: "Policy Addendum",
    OFFICIAL_CORRECTION: "Official Correction",
    OFFICIAL_RECORD: "Official Record",
    DRAFT_POLICY: "Draft Policy",
    UNOFFICIAL_NOISE: "Unofficial Noise",
    UNKNOWN: "Unclassified",
  };

  let officialIdx = 0;
  const docVisuals = docs.map((d, i) => {
    const isEv = a.evidence.includes(d.doc_id);
    const isDim = ["SUPERSEDED", "IGNORED_NOISE", "ENTITY_MISMATCH", "SCOPE_MISMATCH", "REVOKED_EXPIRED", "DRAFT_NON_BINDING"].includes(d.status);
    let stroke = "#374151";
    let fill = "#11151c";
    let iconColor = "#6b7280";
    let titleColor = "#9ca3af";
    let subText = "Not considered";

    if (!isDim) {
      titleColor = "#f3f4f6";
      if (d.status === "CONFLICTING") {
        stroke = "#ef4444";
        fill = "#1e1113";
        iconColor = "#ef4444";
        subText = "Conflicting record";
      } else if (d.authority === "FINAL_POLICY" || d.authority === "POLICY_ADDENDUM") {
        stroke = "#f59e0b";
        fill = "#1a140b";
        iconColor = "#f59e0b";
        subText = "Latest guidelines & rules";
      } else if (d.authority === "OFFICIAL_CORRECTION") {
        stroke = "#f97316";
        fill = "#1b120c";
        iconColor = "#f97316";
        subText = "Official correction";
      } else {
        const useViolet = officialIdx % 2 === 1;
        officialIdx += 1;
        stroke = useViolet ? "#a855f7" : "#3b82f6";
        fill = useViolet ? "#161024" : "#0e1624";
        iconColor = useViolet ? "#a855f7" : "#3b82f6";
        subText = isEv ? "Authoritative record" : "Active (not needed)";
      }
    }
    const y = startY + i * (cardH + gapY);
    const cy = y + cardH / 2;
    const isShield = d.authority === "FINAL_POLICY" || d.authority === "POLICY_ADDENDUM" || d.authority === "OFFICIAL_CORRECTION";
    return { d, y, cy, isEv, isDim, stroke, fill, iconColor, titleColor, subText, isShield };
  });

  const targetX = 584;
  const curvesSvg = docVisuals
    .map((v) => {
      const x1 = 24 + cardW;
      const y1 = v.cy;
      const x2 = targetX;
      const y2 = midY;
      const cx1 = x1 + (x2 - x1) * 0.48;
      const cx2 = x2 - (x2 - x1) * 0.42;
      const dash = v.isEv ? "" : 'stroke-dasharray="5 5"';
      const lineStroke = v.isEv ? v.stroke : "#4b5563";
      const sw = v.isEv ? 2.4 : 1.5;
      return `<path d="M ${x1},${y1} C ${cx1},${y1} ${cx2},${y2} ${x2},${y2}" fill="none" stroke="${lineStroke}" stroke-width="${sw}" ${dash}/>`;
    })
    .join("");

  const cardsSvg = docVisuals
    .map((v) => {
      const label = authLabelMap[v.d.authority] || v.d.authority;
      const iconPath = v.isShield
        ? `<path d="M12 3l7 3v5c0 4.5-3 8.2-7 9.5C8 19.2 5 15.5 5 11V6l7-3z" fill="none" stroke="${v.iconColor}" stroke-width="1.8"/><path d="M9 12l2 2 4-4" fill="none" stroke="${v.iconColor}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>`
        : `<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8l-5-5z" fill="none" stroke="${v.iconColor}" stroke-width="1.8"/><path d="M14 3v5h5M9 13h6M9 17h4" fill="none" stroke="${v.iconColor}" stroke-width="1.8" stroke-linecap="round"/>`;
      return `
      <g transform="translate(24, ${v.y})" style="cursor:pointer" onclick="inspectEvidence('${escapeHtml(v.d.doc_id)}')">
        <rect width="${cardW}" height="${cardH}" rx="10" fill="${v.fill}" stroke="${v.stroke}" stroke-width="1.8"/>
        <g transform="translate(14, 15)">${iconPath}</g>
        <text x="48" y="24" font-size="13" font-weight="700" fill="${v.titleColor}">${escapeHtml(v.d.doc_id)}. ${escapeHtml(label)}</text>
        <text x="48" y="41" font-size="11" fill="#9ca3af">${escapeHtml(v.subText)}</text>
      </g>`;
    })
    .join("");

  const verIcon = isEligible
    ? `<path d="M16 4l10 4v7c0 6-4.2 11-10 12.8C10.2 26 6 21 6 15V8l10-4z" fill="none" stroke="${verStroke}" stroke-width="2.2"/><path d="M12 16l3 3 6-6" fill="none" stroke="${verStroke}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>`
    : `<circle cx="16" cy="16" r="11" fill="none" stroke="${verStroke}" stroke-width="2.2"/><path d="M16 11v6M16 20.5h.01" fill="none" stroke="${verStroke}" stroke-width="2.2" stroke-linecap="round"/>`;

  container.innerHTML = `
    <svg viewBox="0 0 ${colWidth} ${svgH}" width="100%" height="${svgH}">
      ${curvesSvg}
      ${cardsSvg}
      <circle cx="${targetX}" cy="${midY}" r="4.5" fill="${verStroke}"/>
      <g transform="translate(${targetX}, ${midY - 42})">
        <rect width="252" height="84" rx="12" fill="${verFill}" stroke="${verStroke}" stroke-width="2"/>
        <g transform="translate(18, 26)">${verIcon}</g>
        <line x1="66" y1="18" x2="66" y2="66" stroke="${verStroke}" stroke-opacity="0.35" stroke-width="1.2"/>
        <text x="84" y="39" font-size="19" font-weight="800" fill="${verText}">${escapeHtml(a.decision.toUpperCase())}</text>
        <text x="84" y="60" font-size="12" fill="#cbd5e1">Proof: [${escapeHtml(a.evidence.join(", "))}]</text>
      </g>
    </svg>`;
}

// --- Sliding Panels & Drawers ---
function renderAISidePanel() {
  const a = state.analysis;
  const body = document.getElementById("ai-panel-body");
  if (!a) return;

  const official = a.resolution.document_statuses.filter((d) => d.status === "ACTIVE").map((d) => d.doc_id);
  const outdated = a.resolution.document_statuses.filter((d) => ["SUPERSEDED", "IGNORED_NOISE", "ENTITY_MISMATCH"].includes(d.status)).map((d) => `${d.doc_id} (${d.status})`);
  const appliedCorr = Object.values(a.resolution.resolved_facts).flatMap((f) => f.correction_chain);

  body.innerHTML = `
    <div class="card" style="padding:14px;">
      <strong>Extraction Mode</strong>
      <p class="help-text">${a.extraction.extraction_mode} · Target: ${escapeHtml(a.extraction.target_entity.student_name || "Unspecified")} (${escapeHtml(a.extraction.target_entity.company || "Drive")})</p>
    </div>
    <div class="card" style="padding:14px;">
      <strong>Active Authoritative Records</strong>
      <p class="help-text mono">${official.join(", ") || "None"}</p>
    </div>
    <div class="card" style="padding:14px;">
      <strong>Superseded / Ignored Records</strong>
      <p class="help-text mono">${outdated.join(", ") || "None"}</p>
    </div>
    <div class="card" style="padding:14px;">
      <strong>Applied Corrections</strong>
      <p class="help-text">${appliedCorr.length ? appliedCorr.map(escapeHtml).join("<br>") : "None"}</p>
    </div>
    <div class="card" style="padding:14px;">
      <strong>Missing / Conflicting</strong>
      <p class="help-text">Missing: ${a.evaluation.missing_attributes.join(", ") || "None"}<br>Conflicts: ${a.evaluation.conflicting_attributes.join(", ") || "None"}</p>
    </div>
    <div class="card" style="padding:14px;">
      <strong>Deterministic Engine Verdict</strong>
      <p class="help-text"><strong>${a.decision.toUpperCase()}</strong> — ${escapeHtml(a.evaluation.reason_summary)}</p>
    </div>`;
}

window.inspectEvidence = function (docId) {
  const a = state.analysis;
  if (!a) return;
  const ext = a.extraction.documents.find((d) => d.doc_id === docId);
  const ds = a.resolution.document_statuses.find((d) => d.doc_id === docId);
  const trust = (a.resolution.trust_assessments || []).find((t) => t.doc_id === docId);
  if (!ext || !ds) return;

  document.getElementById("drawer-doc-title").textContent = `Document ${docId}`;
  const isSelected = a.evidence.includes(docId);
  const reason = a.evidence_reasons[docId] || ds.reason;
  const supportedClauses = a.evaluation.clause_evaluations.filter(
    (c) => c.source_doc_id === docId || c.supporting_fact_docs.some((o) => o.includes(docId)) || c.disqualifying_fact_docs.some((o) => o.includes(docId))
  );
  const relEdges = (a.resolution.relationship_graph || []).filter(
    (e) => e.source_doc_id === docId || e.target_doc_id === docId
  );
  const corrections = Object.values(a.resolution.resolved_facts).filter(
    (f) => f.proof_doc_ids.includes(docId) && f.correction_chain.length
  );
  const verLabel =
    trust && trust.provenance_status === "INVALID"
      ? "Invalid"
      : trust && trust.issuer_verified
      ? "Verified"
      : "Unverified";

  document.getElementById("evidence-drawer-body").innerHTML = `
    <div style="margin-bottom:14px;">
      <span class="auth-badge auth-${ds.authority}">${ds.authority.replace("_", " ")}</span>
      <span class="badge badge-neutral" style="margin-left:6px;">${ds.status}</span>
      ${isSelected ? '<span class="badge badge-indigo" style="margin-left:6px;">MINIMUM PROOF</span>' : ""}
    </div>
    <div class="card" style="padding:14px;">
      <strong>Original Document Content</strong>
      <p style="margin:8px 0 0;font-size:13px;">${escapeHtml(ext.raw_text)}</p>
    </div>
    <div class="card" style="padding:14px;">
      <strong>Authority &amp; Verification</strong>
      <p class="help-text" style="margin-top:6px;">
        Issuing Authority: <strong>${escapeHtml((trust && trust.claimed_issuer) || "Not available")}</strong><br>
        Verification Status: <strong>${verLabel}</strong><br>
        Effective Date / Timestamp: <span class="mono">${escapeHtml((trust && trust.effective_date) || ext.effective_date || "Not available")}</span><br>
        Student Identity: ${escapeHtml(ext.entity.student_name || "Not available")} ${ext.entity.roll_number ? `(${escapeHtml(ext.entity.roll_number)})` : ""}
      </p>
    </div>
    <div class="card" style="padding:14px;">
      <strong>Extracted Information &amp; Claims</strong>
      <ul style="margin:8px 0 0;padding-left:18px;font-size:12px;">
        ${ds.extracted_claims.length ? ds.extracted_claims.map((c) => `<li class="mono">${escapeHtml(c)}</li>`).join("") : "<li>Not available</li>"}
      </ul>
      ${corrections.length ? `<p class="help-text" style="margin-top:8px;"><strong>Correction History:</strong> ${corrections.map((c) => escapeHtml(c.correction_chain.join("; "))).join(" | ")}</p>` : ""}
    </div>
    <div class="card" style="padding:14px;">
      <strong>Decision Relevance &amp; Criteria</strong>
      <p class="help-text">${escapeHtml(reason)}</p>
      <ul style="margin:8px 0 0;padding-left:18px;font-size:12px;">
        ${supportedClauses.length ? supportedClauses.map((c) => `<li>${escapeHtml(c.description)} (${c.result})</li>`).join("") : "<li>No direct criteria mapped</li>"}
      </ul>
    </div>
    <div class="card" style="padding:14px;">
      <strong>Document Relationships</strong>
      <ul style="margin:8px 0 0;padding-left:18px;font-size:12px;" class="mono">
        ${relEdges.length ? relEdges.map((e) => `<li>${escapeHtml(e.source_doc_id)} ${escapeHtml(e.relation)} ${escapeHtml(e.target_doc_id)}</li>`).join("") : "<li>No explicit relationship edges</li>"}
      </ul>
    </div>`;

  openPanel("evidence-drawer");
};

// --- Contextual AI Assistant ---
async function sendAssistantQuestion(question) {
  if (!state.analysis) {
    appendAssistantMsg("bot", "Please run an analysis first so I can inspect the case data.");
    return;
  }
  appendAssistantMsg("user", question);
  try {
    const res = await fetch("/api/assistant", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question,
        analysis: state.analysis,
        documents: state.documents,
      }),
    });
    const data = await res.json();
    appendAssistantMsg("bot", data.answer);
  } catch {
    appendAssistantMsg("bot", "Failed to reach the assistant endpoint.");
  }
}

function appendAssistantMsg(role, text) {
  const box = document.getElementById("assistant-messages");
  const div = document.createElement("div");
  div.className = `asst-msg ${role}`;
  div.textContent = text;
  box.appendChild(div);
  box.scrollTop = box.scrollHeight;
}

// --- Live Demo (Asha / Nexa) ---
async function initDemo() {
  const res = await fetch("/api/demo/asha-nexa");
  state.demoData = await res.json();
  loadDemoScenario("baseline");
}

async function loadDemoScenario(mode) {
  if (!state.demoData) await initDemo();
  let scenario = state.demoData;
  if (mode === "exp1") scenario = state.demoData.experiments[0];
  if (mode === "exp2") scenario = state.demoData.experiments[1];

  state.demoDocs = scenario.documents.map((d) => ({ ...d }));
  renderDemoEditor();
  await runDemoEngine(scenario.expected);
}

function renderDemoEditor() {
  const container = document.getElementById("demo-docs-editor");
  container.innerHTML = state.demoDocs
    .map(
      (d, idx) => `
    <div class="demo-doc-row">
      <span class="doc-id-tag">${escapeHtml(d.id)}</span>
      <input type="text" value="${escapeHtml(d.text)}" oninput="state.demoDocs[${idx}].text = this.value" />
    </div>`
    )
    .join("");
}

async function runDemoEngine(expected = null) {
  const prevDecision = state.analysis ? state.analysis.decision : null;
  const prevEvidence = state.analysis ? state.analysis.evidence.join(", ") : null;

  const res = await fetch("/api/analyze?save=false", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      case_id: state.demoData.case_id,
      question: state.demoData.question,
      documents: state.demoDocs,
    }),
  });
  const analysis = await res.json();
  state.documents = state.demoDocs.map((d) => ({ ...d }));
  state.analysis = analysis;

  let deltaHtml = "";
  if (prevDecision && (prevDecision !== analysis.decision || prevEvidence !== analysis.evidence.join(", "))) {
    deltaHtml = `<div class="delta-banner">State Transition: <strong>${prevDecision.toUpperCase()}</strong> [${escapeHtml(prevEvidence)}] &rarr; <strong>${analysis.decision.toUpperCase()}</strong> [${escapeHtml(analysis.evidence.join(", "))}]</div>`;
  }

  let scoreHtml = "";
  if (expected) {
    const scRes = await fetch("/api/score", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        submitted_decision: analysis.decision,
        submitted_evidence: analysis.evidence,
        expected_decision: expected.decision,
        expected_evidence: expected.evidence,
        valid_doc_ids: state.demoDocs.map((d) => d.id),
      }),
    });
    const sc = await scRes.json();
    scoreHtml = `<div class="divider"></div><strong>Automated Score:</strong> <span class="badge badge-indigo">${sc.total_score} / 100</span> (Decision: ${sc.decision_score}/40, Evidence: ${sc.evidence_score}/60)`;
  }

  const outCard = document.getElementById("demo-output-card");
  outCard.classList.remove("animate-decision");
  void outCard.offsetWidth;
  outCard.classList.add("animate-decision");
  outCard.innerHTML = `
    ${deltaHtml}
    <div style="margin-bottom:10px;"><span class="badge badge-${analysis.decision}">${analysis.decision.toUpperCase()}</span></div>
    <p><strong>Reason:</strong> ${escapeHtml(analysis.evaluation.reason_summary)}</p>
    <p><strong>Minimal Evidence:</strong> <span class="mono">[${analysis.evidence.join(", ")}]</span></p>
    <p class="help-text">${escapeHtml(analysis.optimization_note)}</p>
    ${scoreHtml}
    <div style="margin-top:12px;">
      <button class="btn btn-sm btn-ghost" onclick="renderAnalysis(); switchView('analysis');">Open Full Visual Resolution &rarr;</button>
    </div>`;
}

window.triggerReplay = async function (requestId) {
  const box = document.getElementById("replay-diff-box");
  try {
    const res = await fetch(`/api/context-war/runs/${encodeURIComponent(requestId)}/replay`, { method: "POST" });
    if (!res.ok) {
      const msg = await parseApiError(
        res,
        res.status === 401
          ? "Audit authorization is required to replay runs."
          : "Replay failed."
      );
      if (box) {
        box.classList.remove("hidden");
        box.innerHTML = `<span class="validation-msg">${escapeHtml(msg)}</span>`;
      }
      return;
    }
    const data = await res.json();
    if (box) {
      box.classList.remove("hidden");
      box.innerHTML = `<strong>Replay ${escapeHtml(data.replayed_request_id)}</strong>: ${escapeHtml(data.replay_note)} Verdict: <strong>${data.replayed_decision.toUpperCase()}</strong> [${data.replayed_evidence.join(", ")}] (Matches Original: ${data.matches_original ? "YES" : "NO"})`;
    }
  } catch {
    if (box) {
      box.classList.remove("hidden");
      box.innerHTML = `<span class="validation-msg">Network error while replaying run.</span>`;
    }
  }
};

function fmtPct(value) {
  return typeof value === "number" && Number.isFinite(value) ? `${(value * 100).toFixed(1)}%` : "n/a";
}

function fmtNum(value, digits = 3) {
  return typeof value === "number" && Number.isFinite(value) ? value.toFixed(digits) : "n/a";
}

async function loadBenchmarkReport() {
  const box = document.getElementById("benchmark-report-box");
  if (!box) return;
  box.textContent = "Loading benchmark report...";
  try {
    const res = await fetch("/api/benchmark/report");
    if (!res.ok) {
      const msg = await parseApiError(res, "Benchmark report is unavailable.");
      box.innerHTML = `<span class="validation-msg">${escapeHtml(msg)}</span>`;
      return;
    }
    const data = await res.json();
    const splits = data.splits || {};
    const adv = data.adversarial || {};
    const rep = data.repeatability || null;
    const splitKeys = ["development", "validation", "held_out"].filter((k) => splits[k]);
    const splitLabels = {
      development: "Development",
      validation: "Validation",
      held_out: "Held-out",
    };

    // Headline metrics taken from held_out if available, otherwise first available split
    const primaryKey = splits.held_out ? "held_out" : splitKeys[0];
    const primary = primaryKey ? splits[primaryKey] : {};
    const primaryLabel = primaryKey ? splitLabels[primaryKey] || primaryKey : "Split";

    const kpiHtml = `
      <div class="bm-kpi-grid">
        <div class="bm-kpi-card">
          <span class="bm-kpi-label">Accuracy (${escapeHtml(primaryLabel)})</span>
          <strong class="bm-kpi-val mono text-emerald">${fmtPct(primary.overall_accuracy)}</strong>
        </div>
        <div class="bm-kpi-card">
          <span class="bm-kpi-label">Macro F1</span>
          <strong class="bm-kpi-val mono">${fmtNum(primary.macro_f1, 3)}</strong>
        </div>
        <div class="bm-kpi-card">
          <span class="bm-kpi-label">Proof Validity</span>
          <strong class="bm-kpi-val mono text-emerald">${fmtPct(primary.proof_validity_rate)}</strong>
        </div>
        <div class="bm-kpi-card">
          <span class="bm-kpi-label">Proof Optimality</span>
          <strong class="bm-kpi-val mono text-gold">${fmtPct(primary.proof_optimality_rate)}</strong>
        </div>
        <div class="bm-kpi-card">
          <span class="bm-kpi-label">Adversarial Defense</span>
          <strong class="bm-kpi-val mono">${adv.defended_count ?? 0}/${adv.total_attacks ?? 0}</strong>
        </div>
        <div class="bm-kpi-card">
          <span class="bm-kpi-label">P95 Latency</span>
          <strong class="bm-kpi-val mono">${typeof primary.p95_latency_ms === "number" ? `${primary.p95_latency_ms.toFixed(2)} ms` : "n/a"}</strong>
        </div>
      </div>`;

    const barsHtml = splitKeys.length
      ? `<div class="bm-section">
          <div class="bm-section-title">Dataset Split Comparison</div>
          <div class="bm-bars-list">
            ${splitKeys
              .map((k) => {
                const s = splits[k];
                const acc = typeof s.overall_accuracy === "number" ? s.overall_accuracy * 100 : 0;
                const val = typeof s.proof_validity_rate === "number" ? s.proof_validity_rate * 100 : 0;
                const opt = typeof s.proof_optimality_rate === "number" ? s.proof_optimality_rate * 100 : 0;
                const tip = `${splitLabels[k]} • ${s.total_cases ?? 0} cases • Accuracy ${acc.toFixed(1)}% • Macro F1 ${fmtNum(s.macro_f1, 3)} • False Eligible ${s.false_eligible_count ?? 0} • False Ineligible ${s.false_ineligible_count ?? 0} • P95 ${s.p95_latency_ms ?? "n/a"} ms`;
                return `<div class="bm-bar-row" title="${escapeHtml(tip)}">
                  <div class="bm-bar-meta">
                    <span class="bm-bar-name">${escapeHtml(splitLabels[k] || k)} <span class="mono bm-bar-count">(${s.total_cases ?? 0} cases)</span></span>
                    <span class="bm-bar-nums mono">Acc ${fmtPct(s.overall_accuracy)} &bull; Valid ${fmtPct(s.proof_validity_rate)} &bull; Opt ${fmtPct(s.proof_optimality_rate)}</span>
                  </div>
                  <div class="bm-bar-track-group">
                    <div class="bm-bar-track"><div class="bm-bar-fill bm-fill-emerald" style="width:${Math.max(0, Math.min(100, acc))}%"></div></div>
                    <div class="bm-bar-track"><div class="bm-bar-fill bm-fill-gold" style="width:${Math.max(0, Math.min(100, opt))}%"></div></div>
                  </div>
                </div>`;
              })
              .join("")}
          </div>
          <div class="bm-bar-legend">
            <span><i class="bm-swatch bm-fill-emerald"></i>Accuracy</span>
            <span><i class="bm-swatch bm-fill-gold"></i>Proof Optimality</span>
          </div>
        </div>`
      : "";

    const rows = splitKeys
      .map((k) => {
        const s = splits[k];
        return `<tr>
          <td><strong>${escapeHtml(splitLabels[k] || k)}</strong></td>
          <td class="mono">${s.total_cases ?? "n/a"}</td>
          <td class="mono">${fmtPct(s.overall_accuracy)}</td>
          <td class="mono">${fmtNum(s.macro_f1, 3)}</td>
          <td class="mono">${s.false_eligible_count ?? "n/a"}</td>
          <td class="mono">${fmtPct(s.proof_validity_rate)}</td>
          <td class="mono">${fmtPct(s.proof_optimality_rate)}</td>
          <td class="mono">${typeof s.mean_latency_ms === "number" ? `${s.mean_latency_ms.toFixed(2)} ms` : "n/a"}</td>
        </tr>`;
      })
      .join("");

    const calloutHtml = `
      <div class="bm-callout">
        <div class="bm-callout-item">
          <strong>Proof Validity</strong>
          <p>Confirms cited document IDs are distinct, exist in the case packet, stay within the 1–5 limit, and satisfy validation checks. <em>A valid proof structure does not by itself guarantee the underlying verdict is correct.</em></p>
        </div>
        <div class="bm-callout-item">
          <strong>Proof Optimality</strong>
          <p>Measures whether the selected proof matches the minimal sufficient document set without redundant records.</p>
        </div>
      </div>`;

    const advResults = Array.isArray(adv.results) ? adv.results : [];
    const advHtml = adv.total_attacks
      ? `<div class="bm-section">
          <div class="bm-section-head">
            <span class="bm-section-title">Adversarial Testing</span>
            <span class="status-pill ${adv.defended_count === adv.total_attacks ? "status-eligible" : "status-ineligible"}">${adv.defended_count ?? 0} / ${adv.total_attacks ?? 0} Defended</span>
          </div>
          ${advResults.length ? `<div class="table-wrap"><table class="data-table">
            <thead><tr><th>Case</th><th>Attack Category</th><th>Expected &rarr; Actual</th><th>Proof</th><th>Status</th></tr></thead>
            <tbody>${advResults.map((r) => `<tr>
              <td class="mono"><strong>${escapeHtml(r.case_id || "")}</strong></td>
              <td class="mono">${escapeHtml(r.attack_category || r.scenario_type || "")}</td>
              <td class="mono">${escapeHtml(r.expected_decision || "")} &rarr; ${escapeHtml(r.actual_decision || "")}</td>
              <td class="mono">${Array.isArray(r.actual_proof) ? escapeHtml(r.actual_proof.join(", ")) : "—"}</td>
              <td><span class="badge ${r.verdict_correct && r.proof_valid ? "badge-eligible" : "badge-ineligible"}">${r.verdict_correct && r.proof_valid ? "PASS" : "FAIL"}</span></td>
            </tr>`).join("")}</tbody>
          </table></div>` : ""}
        </div>`
      : "";

    const repHtml = rep
      ? `<div class="bm-section">
          <div class="bm-section-title">Repeatability &amp; Determinism</div>
          <div class="bm-rep-grid">
            <div class="bm-rep-item"><span>Sampled Runs</span><strong class="mono">${rep.cases_sampled ?? "n/a"} &times; ${rep.repeats_per_case ?? "n/a"}</strong></div>
            <div class="bm-rep-item"><span>Verdict Consistency</span><strong class="mono">${fmtPct(rep.verdict_consistency_rate)}</strong></div>
            <div class="bm-rep-item"><span>Proof Consistency</span><strong class="mono">${fmtPct(rep.proof_consistency_rate)}</strong></div>
            <div class="bm-rep-item"><span>Median / P95</span><strong class="mono">${rep.median_latency_ms ?? "n/a"} / ${rep.p95_latency_ms ?? "n/a"} ms</strong></div>
            <div class="bm-rep-item"><span>Concurrent Valid</span><strong class="mono">${rep.concurrent_valid_proofs ?? "n/a"} / ${rep.concurrent_total ?? "n/a"}</strong></div>
          </div>
        </div>`
      : "";

    box.innerHTML = `
      <div class="bm-meta-bar help-text">
        <span>Dataset <strong class="mono">v${escapeHtml(data.dataset_version || "n/a")}</strong></span>
        <span>Hash <code class="mono" title="${escapeHtml(String(data.dataset_hash || ""))}">${escapeHtml(String(data.dataset_hash || "").slice(0, 16))}…</code></span>
        <span>Total Cases <strong class="mono">${data.total_cases ?? "n/a"}</strong></span>
        ${data.generated_at ? `<span>Generated <span class="mono">${escapeHtml(formatCaseTimestamp(data.generated_at))}</span></span>` : ""}
      </div>
      ${kpiHtml}
      ${barsHtml}
      <div class="table-wrap">
        <table class="data-table">
          <thead><tr><th>Split</th><th>Cases</th><th>Accuracy</th><th>Macro F1</th><th>False Elig</th><th>Proof Valid</th><th>Optimal</th><th>Mean Latency</th></tr></thead>
          <tbody>${rows || `<tr><td colspan="8" class="empty-cell">No split data present.</td></tr>`}</tbody>
        </table>
      </div>
      ${calloutHtml}
      ${advHtml}
      ${repHtml}`;
  } catch {
    box.innerHTML = `<span class="validation-msg">Network error loading benchmark report.</span>`;
  }
}

async function loadObservabilityMetrics() {
  const box = document.getElementById("obs-metrics-box");
  if (!box) return;
  try {
    const res = await fetch("/api/observability/metrics");
    if (!res.ok) {
      box.textContent = "Failed to load telemetry metrics.";
      return;
    }
    const m = await res.json();
    const layers = m.layer_avg_ms || {};
    const layerEntries = [
      ["Extraction", Number(layers.extraction || 0)],
      ["Resolution", Number(layers.resolution || 0)],
      ["Evaluation", Number(layers.evaluation || 0)],
      ["Optimization", Number(layers.optimization || 0)],
    ];
    const maxLayer = Math.max(...layerEntries.map((x) => x[1]), 0.01);

    box.innerHTML = `
      <div class="stats-grid" style="margin-top:8px;">
        <div class="stat-card"><div class="stat-top"><span class="stat-label">Total Analyses</span></div><strong class="stat-value mono">${m.total_analyses ?? 0}</strong></div>
        <div class="stat-card"><div class="stat-top"><span class="stat-label">Success / Fail</span></div><strong class="stat-value mono">${m.successful_analyses ?? 0} / ${m.failed_analyses ?? 0}</strong></div>
        <div class="stat-card"><div class="stat-top"><span class="stat-label">Avg Total (ms)</span></div><strong class="stat-value mono">${m.avg_processing_ms ?? 0}</strong></div>
        <div class="stat-card"><div class="stat-top"><span class="stat-label">Layer Sum (ms)</span></div><strong class="stat-value mono">${layerEntries.reduce((a, b) => a + b[1], 0).toFixed(2)}</strong></div>
      </div>
      <div class="obs-layer-bars">
        ${layerEntries
          .map(
            ([label, val]) => `<div class="obs-layer-row">
              <span class="obs-layer-name">${label}</span>
              <div class="bm-bar-track"><div class="bm-bar-fill bm-fill-gold" style="width:${Math.max(val > 0 ? 4 : 0, Math.min(100, (val / maxLayer) * 100)).toFixed(1)}%"></div></div>
              <span class="obs-layer-val mono">${val.toFixed(2)} ms</span>
            </div>`
          )
          .join("")}
      </div>`;
  } catch {
    box.textContent = "Failed to load telemetry metrics.";
  }
}

async function runMutationSuiteUI() {
  const box = document.getElementById("mutation-results-box");
  if (!box) return;
  box.classList.remove("hidden");
  box.innerHTML = "Running isolated mutation suite...";
  const res = await fetch("/api/context-war/mutation-test", { method: "POST" });
  const data = await res.json();
  box.innerHTML = `
    <strong>Mutation Coverage: ${data.mutation_coverage_pct}%</strong> (${data.passed_mutants}/${data.total_mutants} mutants killed, ${data.surviving_mutants_count} surviving)
    <ul style="margin:8px 0 0;padding-left:18px;font-size:12px;">
      ${data.results.map((r) => `<li><span class="mono">${escapeHtml(r.mutant_id)}</span> (${escapeHtml(r.category)}): ${r.passed ? "PASS" : "FAIL"} — ${escapeHtml(r.description)}</li>`).join("")}
    </ul>`;
}

// --- Scorer ---
async function runScorer() {
  const split = (s) => s.split(",").map((x) => x.trim()).filter(Boolean);
  const payload = {
    submitted_decision: document.getElementById("sc-sub-dec").value,
    expected_decision: document.getElementById("sc-exp-dec").value,
    submitted_evidence: split(document.getElementById("sc-sub-ev").value),
    expected_evidence: split(document.getElementById("sc-exp-ev").value),
    valid_doc_ids: split(document.getElementById("sc-valid-ids").value),
  };
  const res = await fetch("/api/score", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  const box = document.getElementById("score-result-box");
  box.classList.remove("hidden");
  box.innerHTML = `
    <h4>Score: ${data.total_score} / 100 ${data.is_valid ? "" : "(INVALID SUBMISSION)"}</h4>
    <p>Decision Score: <strong>${data.decision_score} / 40</strong> · Evidence Score: <strong>${data.evidence_score} / 60</strong></p>
    <p>Matching IDs: <span class="mono">${data.matching_ids.join(", ") || "None"}</span></p>
    ${data.invalidation_reasons.length ? `<p style="color:var(--red);">${data.invalidation_reasons.map(escapeHtml).join("<br>")}</p>` : ""}`;
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderSampleSelectors() {
  const listEl = document.getElementById("sample-cases-list");
  if (listEl) {
    listEl.innerHTML = SAMPLE_SCENARIOS.map(
      (sc) => `
      <button class="sample-item" onclick="loadSampleScenario('${sc.key}', true)">
        <div>
          <strong>${escapeHtml(sc.label)}</strong>
          <span>${escapeHtml(sc.summary)}</span>
        </div>
        <span class="btn btn-ghost btn-inspect">Load</span>
      </button>`
    ).join("");
  }

  const selEl = document.getElementById("select-sample-case");
  if (selEl) {
    selEl.innerHTML =
      `<option value="">-- Select a fictional sample scenario --</option>` +
      SAMPLE_SCENARIOS.map((sc) => `<option value="${sc.key}">${escapeHtml(sc.label)}</option>`).join("");
  }
}

window.loadSampleScenario = async function (key, autoRun = false) {
  const sc = SAMPLE_SCENARIOS.find((s) => s.key === key);
  if (!sc) return;
  document.getElementById("input-case-id").value = sc.case_id;
  document.getElementById("input-question").value = sc.question;
  state.documents = sc.documents.map((d) => ({ ...d }));
  renderDocList();
  if (autoRun) {
    await runAnalysis();
  }
};

// --- Event Listeners ---
document.addEventListener("DOMContentLoaded", () => {
  renderSampleSelectors();
  const sampleSel = document.getElementById("select-sample-case");
  if (sampleSel) {
    sampleSel.addEventListener("change", (e) => {
      if (e.target.value) window.loadSampleScenario(e.target.value, true);
    });
  }
  document.querySelectorAll(".nav-item").forEach((b) =>
    b.addEventListener("click", () => switchView(b.dataset.view))
  );

  document.getElementById("mobile-menu-btn").addEventListener("click", () => {
    document.getElementById("sidebar").classList.add("open");
    document.getElementById("sidebar-backdrop")?.classList.remove("hidden");
  });
  const closeSidebarDrawer = () => {
    document.getElementById("sidebar").classList.remove("open");
    document.getElementById("sidebar-backdrop")?.classList.add("hidden");
  };
  document.getElementById("sidebar-close-btn").addEventListener("click", closeSidebarDrawer);
  document.getElementById("sidebar-backdrop")?.addEventListener("click", closeSidebarDrawer);

  const appShell = document.getElementById("app-shell");
  const collapseBtn = document.getElementById("sidebar-collapse-btn");
  if (appShell && window.innerWidth <= 1024 && window.innerWidth > 768) {
    appShell.classList.add("sidebar-collapsed");
  }
  if (collapseBtn && appShell) {
    collapseBtn.addEventListener("click", () => {
      appShell.classList.toggle("sidebar-collapsed");
    });
  }
  document.getElementById("mobile-ai-btn").addEventListener("click", () => openPanel("ai-side-panel"));
  document.getElementById("toggle-ai-panel-btn").addEventListener("click", () => openPanel("ai-side-panel"));
  document.getElementById("close-ai-panel-btn").addEventListener("click", closeAllPanels);
  document.getElementById("close-evidence-drawer-btn").addEventListener("click", closeAllPanels);
  document.getElementById("btn-open-assistant").addEventListener("click", () => openPanel("assistant-drawer"));
  document.getElementById("close-assistant-btn").addEventListener("click", closeAllPanels);
  const closeLibPreviewBtn = document.getElementById("close-lib-preview-btn");
  if (closeLibPreviewBtn) closeLibPreviewBtn.addEventListener("click", closeAllPanels);

  document.getElementById("btn-new-case-top").addEventListener("click", () => switchView("workspace"));
  document.getElementById("btn-hero-new-case").addEventListener("click", () => switchView("workspace"));
  document.getElementById("btn-hero-demo").addEventListener("click", () => switchView("demo"));
  document.getElementById("btn-empty-to-workspace").addEventListener("click", () => switchView("workspace"));
  document.getElementById("btn-refresh-cases").addEventListener("click", loadDashboard);

  document.getElementById("btn-add-doc").addEventListener("click", addDocument);
  document.getElementById("btn-parse-bulk").addEventListener("click", () =>
    parseBulkDocuments(document.getElementById("input-bulk-docs").value)
  );
  document.getElementById("input-file-upload").addEventListener("change", (e) => {
    const file = e.target.files[0];
    if (!file) return;
    e.target.value = "";
    handleWorkspaceFileUpload(file);
  });
  const wsDropzone = document.getElementById("workspace-dropzone");
  const wsFileInput = document.getElementById("input-file-upload");
  if (wsDropzone && wsFileInput) {
    wsDropzone.addEventListener("click", () => wsFileInput.click());
    wsDropzone.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        wsFileInput.click();
      }
    });
    wsDropzone.addEventListener("dragover", (e) => {
      e.preventDefault();
      wsDropzone.classList.add("is-dragover");
    });
    wsDropzone.addEventListener("dragleave", () => wsDropzone.classList.remove("is-dragover"));
    wsDropzone.addEventListener("drop", (e) => {
      e.preventDefault();
      wsDropzone.classList.remove("is-dragover");
      const file = e.dataTransfer?.files?.[0];
      if (file) handleWorkspaceFileUpload(file);
    });
  }
  const libFilterStatus = document.getElementById("library-filter-status");
  if (libFilterStatus) libFilterStatus.addEventListener("change", renderLibraryDocuments);
  const libFilterType = document.getElementById("library-filter-type");
  if (libFilterType) libFilterType.addEventListener("change", renderLibraryDocuments);
  const refreshBmBtn = document.getElementById("btn-refresh-benchmark");
  if (refreshBmBtn) refreshBmBtn.addEventListener("click", loadBenchmarkReport);
  document.getElementById("btn-clear-case").addEventListener("click", () => {
    state.documents = [];
    state.docMeta = {};
    state.analysis = null;
    setWorkspaceUploadStatus("");
    renderDocList();
    renderAnalysis();
  });
  document.getElementById("btn-run-analysis").addEventListener("click", runAnalysis);

  document.querySelectorAll("#viz-tabs .tab-btn").forEach((b) =>
    b.addEventListener("click", () => renderVisualization(b.dataset.viz))
  );
  document.querySelectorAll("#dna-tabs .tab-btn").forEach((b) =>
    b.addEventListener("click", () => renderDnaTab(b.dataset.dna))
  );

  document.querySelectorAll(".chip-btn").forEach((b) =>
    b.addEventListener("click", () => sendAssistantQuestion(b.dataset.q))
  );
  document.getElementById("assistant-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const input = document.getElementById("assistant-input");
    if (input.value.trim()) {
      sendAssistantQuestion(input.value.trim());
      input.value = "";
    }
  });

  document.getElementById("btn-demo-baseline").addEventListener("click", () => loadDemoScenario("baseline"));
  document.getElementById("btn-reset-demo").addEventListener("click", () => loadDemoScenario("baseline"));
  document.getElementById("btn-demo-exp1").addEventListener("click", () => loadDemoScenario("exp1"));
  document.getElementById("btn-demo-exp2").addEventListener("click", () => loadDemoScenario("exp2"));
  document.getElementById("btn-demo-add-corr").addEventListener("click", () => {
    if (!state.demoDocs.some((d) => d.id === "D6")) {
      state.demoDocs.push({ id: "D6", text: "Official correction to D3: Asha has a CGPA of 7.8." });
      renderDemoEditor();
      runDemoEngine();
    }
  });
  document.getElementById("btn-demo-add-conflict").addEventListener("click", () => {
    if (!state.demoDocs.some((d) => d.id === "D7")) {
      state.demoDocs.push({ id: "D7", text: "Official record: Asha has a CGPA of 6.4." });
      renderDemoEditor();
      runDemoEngine();
    }
  });
  document.getElementById("btn-demo-recompute").addEventListener("click", () => runDemoEngine());
  document.getElementById("btn-run-score").addEventListener("click", runScorer);
  const obsBtn = document.getElementById("btn-refresh-obs");
  if (obsBtn) obsBtn.addEventListener("click", loadObservabilityMetrics);
  const mutBtn = document.getElementById("btn-run-mutations");
  if (mutBtn) mutBtn.addEventListener("click", runMutationSuiteUI);

  const navAuthBtn = document.getElementById("btn-nav-auth");
  if (navAuthBtn) {
    navAuthBtn.addEventListener("click", () => {
      if (state.currentUser) switchView("account");
      else switchView("auth");
    });
  }
  const landStart = document.getElementById("btn-landing-get-started");
  if (landStart) landStart.addEventListener("click", () => switchView("auth"));
  const landDemo = document.getElementById("btn-landing-demo");
  if (landDemo) landDemo.addEventListener("click", () => switchView("demo"));

  refreshAuthState();
  switchAuthMode("login");

  renderDocList();
  loadDashboard();
  ensureRadarCaseLoaded();

  const radarResetBtn = document.getElementById("radar-reset-btn");
  if (radarResetBtn) {
    radarResetBtn.addEventListener("click", closeAllPanels);
  }
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeAllPanels();
  });
  document.addEventListener("click", (e) => {
    const openDrawer = document.querySelector(".slide-panel.open");
    if (openDrawer && !openDrawer.contains(e.target) && !e.target.closest(".ev-pill, .timeline-card, .lib-preview-btn, #toggle-ai-panel-btn, #btn-open-assistant, #mobile-ai-btn, #orbital-radar-svg, #viz-container, #dna-content")) {
      closeAllPanels();
    }
  });

  // Scroll Progress Bar + IntersectionObserver Section Reveals
  const progressEl = document.getElementById("scroll-progress");
  if (progressEl) {
    let ticking = false;
    window.addEventListener(
      "scroll",
      () => {
        if (ticking) return;
        ticking = true;
        requestAnimationFrame(() => {
          const max = document.documentElement.scrollHeight - window.innerHeight;
          const pct = max > 0 ? Math.min(100, (window.scrollY / max) * 100) : 0;
          progressEl.style.width = `${pct}%`;
          ticking = false;
        });
      },
      { passive: true }
    );
  }

  const reveals = document.querySelectorAll(".reveal-section");
  if ("IntersectionObserver" in window && reveals.length) {
    const obs = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-visible");
            obs.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.1 }
    );
    reveals.forEach((el) => obs.observe(el));
  } else {
    reveals.forEach((el) => el.classList.add("is-visible"));
  }
});


// --- Dual-Audience Authentication & Account Portals ---
async function refreshAuthState() {
  try {
    const res = await fetch("/api/auth/session");
    if (res.ok) {
      const data = await res.json();
      state.currentUser = data.authenticated ? data.user : null;
    } else {
      state.currentUser = null;
    }
  } catch {
    state.currentUser = null;
  }
  updateAuthNavbar();
}

function updateAuthNavbar() {
  const authBtn = document.getElementById("btn-nav-auth");
  const acctNav = document.getElementById("nav-account-portal");
  if (!authBtn) return;
  if (acctNav) acctNav.classList.remove("hidden");
  if (state.currentUser) {
    authBtn.textContent = `${state.currentUser.full_name.split(" ")[0]} (${state.currentUser.role})`;
  } else {
    authBtn.textContent = "Sign In";
  }
}

window.setLoginAudience = function (audience) {
  state.authAudience = audience;
  const indBtn = document.getElementById("aud-btn-ind");
  const orgBtn = document.getElementById("aud-btn-org");
  if (indBtn) indBtn.classList.toggle("active", audience === "INDIVIDUAL");
  if (orgBtn) orgBtn.classList.toggle("active", audience === "ORGANIZATION");
  switchAuthMode(state.authMode);
};

window.selectAuthAudience = window.setLoginAudience;
window.resetAuthChooser = function () {};

window.togglePwVis = function (inputId, btn) {
  const inp = document.getElementById(inputId);
  if (!inp) return;
  inp.type = inp.type === "password" ? "text" : "password";
  btn.textContent = inp.type === "password" ? "Show" : "Hide";
};

window.switchAuthMode = function (mode) {
  state.authMode = mode;
  const audLabel = state.authAudience === "ORGANIZATION" ? "Organization" : "Individual";
  const titles = {
    login: "Log in",
    register: `${audLabel} Sign up`,
    verify: "Verify Email",
    reset: "Forgot password?",
  };
  const subs = {
    login: "Please, enter your login details below.",
    register: `Create your ${audLabel.toLowerCase()} Context War account.`,
    verify: "Enter the verification token sent to your email.",
    reset: "Request a reset token and choose a new password.",
  };
  const titleEl = document.getElementById("auth-panel-title");
  const subEl = document.getElementById("auth-panel-sub");
  const altLabel = document.getElementById("auth-alt-btn-label");
  if (titleEl) titleEl.textContent = titles[mode];
  if (subEl) subEl.textContent = subs[mode];
  if (altLabel) altLabel.textContent = mode === "register" ? "Log in" : "Register";
  const fb = document.getElementById("auth-feedback");
  if (fb) fb.textContent = "";

  const box = document.getElementById("auth-form-container");
  if (!box) return;
  if (mode === "login") {
    box.innerHTML = `
      <form onsubmit="submitLogin(event)">
        <div class="split-input-wrap">
          <span class="split-input-icon" aria-hidden="true">
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>
          </span>
          <input id="auth-login-email" class="split-input" type="text" required placeholder="Email address" />
        </div>
        <div class="split-input-wrap">
          <span class="split-input-icon" aria-hidden="true">
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 10a2 2 0 0 0-2 2c0 1.02-.1 2.51-.26 4"/><path d="M14 13.12c0 2.38 0 6.38-1 8.88"/><path d="M17.29 21.02c.12-.6.43-2.3.5-3.02"/><path d="M2 12a10 10 0 0 1 18-6"/><path d="M2 16h.01"/><path d="M21.8 16c.2-2 .131-5.354 0-6"/><path d="M5 19.5C5.5 18 6 15 6 12a6 6 0 0 1 .34-2"/><path d="M8.65 22c.21-.66.45-1.32.57-2"/><path d="M9 6.8a6 6 0 0 1 9 5.2v2"/></svg>
          </span>
          <input id="auth-login-pw" class="split-input" type="password" required placeholder="Password" />
          <button type="button" class="split-pw-toggle" onclick="togglePwVis('auth-login-pw', this)">Show</button>
        </div>
        <button type="submit" class="btn-login-orange">Log in</button>
        <div class="forgot-link-wrap">
          <button type="button" class="text-link" onclick="switchAuthMode('reset')">Forgot password?</button>
        </div>
      </form>`;
  } else if (mode === "register" && state.authAudience === "INDIVIDUAL") {
    box.innerHTML = `
      <form onsubmit="submitIndividualRegister(event)">
        <div class="split-input-wrap"><input id="reg-ind-name" class="split-input" style="padding-left:12px!important;" type="text" required placeholder="Full Name" /></div>
        <div class="split-input-wrap"><input id="reg-ind-email" class="split-input" style="padding-left:12px!important;" type="text" required placeholder="Email Address" /></div>
        <div class="split-input-wrap"><input id="reg-ind-inst" class="split-input" style="padding-left:12px!important;" type="text" placeholder="Institution (Optional)" /></div>
        <div class="split-input-wrap"><input id="reg-ind-role" class="split-input" style="padding-left:12px!important;" type="text" placeholder="Role / Designation (Optional)" /></div>
        <div class="split-input-wrap">
          <input id="reg-ind-pw" class="split-input" style="padding-left:12px!important;" type="password" required placeholder="Password (min 8 chars)" />
          <button type="button" class="split-pw-toggle" onclick="togglePwVis('reg-ind-pw', this)">Show</button>
        </div>
        <div class="split-input-wrap"><input id="reg-ind-pw2" class="split-input" style="padding-left:12px!important;" type="password" required placeholder="Confirm Password" /></div>
        <button type="submit" class="btn-login-orange">Create Individual Account</button>
      </form>`;
  } else if (mode === "register" && state.authAudience === "ORGANIZATION") {
    box.innerHTML = `
      <form onsubmit="submitOrgRegister(event)">
        <div class="split-input-wrap"><input id="reg-org-name" class="split-input" style="padding-left:12px!important;" type="text" required placeholder="Organization Name" /></div>
        <div class="split-input-wrap"><input id="reg-org-email" class="split-input" style="padding-left:12px!important;" type="text" required placeholder="Official Organization Email" /></div>
        <div class="split-input-wrap">
          <select id="reg-org-type" class="split-input" style="padding-left:12px!important;">
            <option value="University">University</option>
            <option value="College">College</option>
            <option value="Placement Office">Placement Office</option>
            <option value="Educational Institution">Educational Institution</option>
            <option value="Enterprise">Enterprise</option>
            <option value="Other">Other</option>
          </select>
        </div>
        <div class="split-input-wrap"><input id="reg-org-admin" class="split-input" style="padding-left:12px!important;" type="text" required placeholder="Administrator Name" /></div>
        <div class="split-input-wrap"><input id="reg-org-phone" class="split-input" style="padding-left:12px!important;" type="text" placeholder="Contact Phone (Optional)" /></div>
        <div class="split-input-wrap">
          <input id="reg-org-pw" class="split-input" style="padding-left:12px!important;" type="password" required placeholder="Password (min 8 chars)" />
          <button type="button" class="split-pw-toggle" onclick="togglePwVis('reg-org-pw', this)">Show</button>
        </div>
        <button type="submit" class="btn-login-orange">Register Organization</button>
      </form>`;
  } else if (mode === "verify") {
    box.innerHTML = `
      <form onsubmit="submitEmailVerify(event)">
        <div class="split-input-wrap"><input id="verify-tok" class="split-input" style="padding-left:12px!important;" type="text" required placeholder="Paste verification token" /></div>
        <button type="submit" class="btn-login-orange">Verify Email</button>
        <div class="forgot-link-wrap"><button type="button" class="text-link" onclick="switchAuthMode('login')">Back to Log in</button></div>
      </form>`;
  } else {
    box.innerHTML = `
      <form onsubmit="submitResetReq(event)" style="margin-bottom:10px;">
        <div class="split-input-wrap"><input id="reset-email" class="split-input" style="padding-left:12px!important;" type="text" required placeholder="Account Email" /></div>
        <button type="submit" class="btn-white-alt" style="width:100%;margin-bottom:10px;">Request Reset Token</button>
      </form>
      <form onsubmit="submitResetConfirm(event)">
        <div class="split-input-wrap"><input id="reset-tok" class="split-input" style="padding-left:12px!important;" type="text" required placeholder="Reset Token" /></div>
        <div class="split-input-wrap"><input id="reset-new-pw" class="split-input" style="padding-left:12px!important;" type="password" required placeholder="New Password (min 8 chars)" /></div>
        <button type="submit" class="btn-login-orange">Confirm Password Reset</button>
        <div class="forgot-link-wrap"><button type="button" class="text-link" onclick="switchAuthMode('login')">Back to Log in</button></div>
      </form>`;
  }
};

function setAuthFeedback(msg, isOk = false) {
  const el = document.getElementById("auth-feedback");
  if (!el) return;
  el.style.color = isOk ? "#6ee7b7" : "#fca5a5";
  el.textContent = msg;
}

async function withSubmitLock(formEvent, fn) {
  const form = formEvent?.target;
  const btn = form?.querySelector ? form.querySelector('button[type="submit"], button') : null;
  if (btn?.disabled) return;
  const prevText = btn ? btn.textContent : "";
  if (btn) {
    btn.disabled = true;
    btn.textContent = "Working...";
  }
  try {
    await fn();
  } catch (err) {
    setAuthFeedback(err?.message || "Network error. Please retry.");
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = prevText;
    }
  }
}

window.submitLogin = async function (e) {
  e.preventDefault();
  await withSubmitLock(e, async () => {
    const res = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: document.getElementById("auth-login-email").value,
        password: document.getElementById("auth-login-pw").value,
        account_type: state.authAudience,
      }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      setAuthFeedback(data.detail || `Login failed (${res.status}).`);
      return;
    }
    state.currentUser = data.user;
    updateAuthNavbar();
    loadDashboard();
    switchView("account");
  });
};

window.submitIndividualRegister = async function (e) {
  e.preventDefault();
  await withSubmitLock(e, async () => {
    const res = await fetch("/api/auth/individual/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        full_name: document.getElementById("reg-ind-name").value,
        email: document.getElementById("reg-ind-email").value,
        institution: document.getElementById("reg-ind-inst").value || null,
        designation: document.getElementById("reg-ind-role").value || null,
        password: document.getElementById("reg-ind-pw").value,
        confirm_password: document.getElementById("reg-ind-pw2").value,
      }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      setAuthFeedback(data.detail || `Registration failed (${res.status}).`);
      return;
    }
    setAuthFeedback(
      data.dev_verification_token
        ? `Registered! Local verification token: ${data.dev_verification_token} — switch to Verify Email tab.`
        : (data.message || "Registration successful. Check your email to verify your account."),
      true
    );
  });
};

window.submitOrgRegister = async function (e) {
  e.preventDefault();
  await withSubmitLock(e, async () => {
    const res = await fetch("/api/auth/organization/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        organization_name: document.getElementById("reg-org-name").value,
        official_email: document.getElementById("reg-org-email").value,
        organization_type: document.getElementById("reg-org-type").value,
        administrator_name: document.getElementById("reg-org-admin").value,
        contact_phone: document.getElementById("reg-org-phone").value || null,
        password: document.getElementById("reg-org-pw").value,
      }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      setAuthFeedback(data.detail || `Organization registration failed (${res.status}).`);
      return;
    }
    setAuthFeedback(
      data.dev_verification_token
        ? `Org status: ${data.organization_verification_status}. Email token: ${data.dev_verification_token}`
        : `Org status: ${data.organization_verification_status}. ${data.message || "Check your email to verify."}`,
      true
    );
  });
};

window.submitEmailVerify = async function (e) {
  e.preventDefault();
  await withSubmitLock(e, async () => {
    const res = await fetch("/api/auth/verify-email", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token: document.getElementById("verify-tok").value }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      setAuthFeedback(data.detail || `Verification failed (${res.status}).`);
      return;
    }
    setAuthFeedback("Email verified! You can now Sign In.", true);
  });
};

window.submitResetReq = async function (e) {
  e.preventDefault();
  const res = await fetch("/api/auth/password-reset/request", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email: document.getElementById("reset-email").value }),
  });
  const data = await res.json();
  setAuthFeedback(data.dev_reset_token ? `Reset token: ${data.dev_reset_token}` : data.message, true);
};

window.submitResetConfirm = async function (e) {
  e.preventDefault();
  const res = await fetch("/api/auth/password-reset/confirm", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      token: document.getElementById("reset-tok").value,
      new_password: document.getElementById("reset-new-pw").value,
    }),
  });
  const data = await res.json();
  if (!res.ok) {
    setAuthFeedback(data.detail || "Reset failed.");
    return;
  }
  setAuthFeedback("Password reset complete. Please Sign In.", true);
};

window.logoutUser = async function () {
  await fetch("/api/auth/logout", { method: "POST" });
  state.currentUser = null;
  updateAuthNavbar();
  loadDashboard();
  switchView("landing");
};

async function renderAccountPortal() {
  const container = document.getElementById("account-portal-content");
  if (!container) return;
  if (!state.currentUser) {
    container.innerHTML = `<div class="card"><h3>Not Signed In</h3><p class="help-text">Sign in as an Individual or Organization to view your workspace.</p><button class="btn btn-primary" onclick="switchView('auth')">Go to Sign In</button></div>`;
    return;
  }

  const u = state.currentUser;
  if (u.account_type === "ORGANIZATION") {
    const res = await fetch("/api/auth/organization/overview");
    if (!res.ok) {
      container.innerHTML = `<div class="card"><p class="validation-msg">Failed to load organization overview.</p></div>`;
      return;
    }
    const data = await res.json();
    const org = data.organization;
    const canManageTeam = u.role === "OWNER" || u.role === "ADMINISTRATOR";

    container.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h3>${escapeHtml(org.name)} (${escapeHtml(org.org_type)})</h3>
            <span class="help-text">Org ID: <span class="mono">${escapeHtml(org.org_uid)}</span> · Role: <strong>${escapeHtml(u.role)}</strong> · Verification: <strong>${escapeHtml(org.verification_status)}</strong></span>
          </div>
          <div style="display:flex;gap:8px;">
            ${u.role !== "VIEWER" ? `<button class="btn btn-sm btn-primary" onclick="switchView('workspace')">+ New Case Analysis</button>` : ""}
            <button class="btn btn-sm btn-ghost" onclick="logoutUser()">Logout</button>
          </div>
        </div>
        <div class="stats-grid">
          <div class="stat-card"><span class="stat-label">Org Cases</span><strong class="stat-value">${data.stats.total}</strong></div>
          <div class="stat-card"><span class="stat-label">Eligible</span><strong class="stat-value">${data.stats.eligible}</strong></div>
          <div class="stat-card"><span class="stat-label">Ineligible</span><strong class="stat-value">${data.stats.ineligible}</strong></div>
          <div class="stat-card"><span class="stat-label">Team Members</span><strong class="stat-value">${data.members.length}</strong></div>
        </div>
      </div>
      <div class="analysis-two-col">
        <div class="card">
          <div class="card-header"><h3>Team Management</h3></div>
          <ul style="padding-left:18px;font-size:13px;">
            ${data.members.map((m) => `<li><strong>${escapeHtml(m.full_name)}</strong> (${escapeHtml(m.email)}) — <span class="badge badge-neutral">${escapeHtml(m.role)}</span></li>`).join("")}
          </ul>
          ${canManageTeam ? `
            <div class="divider"></div>
            <form onsubmit="inviteOrgMember(event)">
              <div class="inline-form" style="margin-bottom:8px;">
                <input id="inv-name" type="text" placeholder="Member Name" required />
                <input id="inv-email" type="text" placeholder="Email" required />
              </div>
              <div class="inline-form">
                <select id="inv-role">
                  ${u.role === "OWNER" ? `<option value="ADMINISTRATOR">ADMINISTRATOR</option>` : ""}
                  <option value="ANALYST">ANALYST</option>
                  <option value="VIEWER">VIEWER</option>
                </select>
                <input id="inv-pw" type="password" placeholder="Temp Password" required />
                <button type="submit" class="btn btn-sm btn-primary">Add Member</button>
              </div>
            </form>
          ` : `<p class="help-text">Team management requires Owner or Administrator role.</p>`}
        </div>
        <div class="card">
          <div class="card-header"><h3>Organization Audit Logs</h3></div>
          <ul style="padding-left:18px;font-size:12px;" class="mono">
            ${data.audit_logs.map((l) => `<li>${escapeHtml(l.event)} ${l.detail ? `(${escapeHtml(l.detail)})` : ""}</li>`).join("")}
          </ul>
        </div>
      </div>`;
  } else {
    const dashRes = await fetch("/api/cases");
    const dash = dashRes.ok ? await dashRes.json() : { stats: { total: 0 }, recent_cases: [] };
    container.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h3>${escapeHtml(u.full_name)}</h3>
            <span class="help-text">${escapeHtml(u.email)} · ${escapeHtml(u.institution || "Individual Analyst")} · Role: <strong>${escapeHtml(u.role)}</strong></span>
          </div>
          <div style="display:flex;gap:8px;">
            <button class="btn btn-sm btn-primary" onclick="switchView('workspace')">New Analysis</button>
            <button class="btn btn-sm btn-ghost" onclick="logoutUser()">Logout</button>
          </div>
        </div>
        <p class="help-text">My Authorized Cases: <strong>${dash.stats.total}</strong></p>
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>Case ID</th><th>Question</th><th>Decision</th><th>Action</th></tr></thead>
            <tbody>
              ${dash.recent_cases.length ? dash.recent_cases.map((c) => `<tr><td class="mono">${escapeHtml(c.case_id)}</td><td>${escapeHtml(c.question)}</td><td>${c.decision.toUpperCase()}</td><td><button class="btn btn-ghost btn-inspect" onclick="loadSavedCase(${c.id})">Inspect</button></td></tr>`).join("") : `<tr><td colspan="4" class="empty-cell">No personal cases yet.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>`;
  }
}

window.inviteOrgMember = async function (e) {
  e.preventDefault();
  const res = await fetch("/api/auth/organization/members", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      full_name: document.getElementById("inv-name").value,
      email: document.getElementById("inv-email").value,
      role: document.getElementById("inv-role").value,
      password: document.getElementById("inv-pw").value,
    }),
  });
  if (res.ok) renderAccountPortal();
};


window.selectKnowledgeGraphNode = function (nodeId) {
  state.kgSelectedNode = state.kgSelectedNode === nodeId ? null : nodeId;
  const container = document.getElementById("dna-content");
  if (container && state.kgCache) {
    renderKnowledgeGraphContent(container, state.kgCache);
  }
  if (state.kgSelectedNode && nodeId.startsWith("DOC:")) {
    inspectEvidence(nodeId.slice(4));
  }
};

function ensureKgViewState() {
  if (!state.kgView) {
    state.kgView = {
      zoom: 1,
      showEdges: true,
      showLabels: true,
      legendOpen: true,
      hiddenGroups: new Set(),
    };
  }
  return state.kgView;
}

function getKgSemanticGroup(nodeType) {
  if (nodeType === "Policy" || nodeType === "PolicyClause") return "Policy";
  if (nodeType === "OfficialCorrection") return "Correction";
  if (nodeType === "StudentAttribute" || nodeType === "Student" || nodeType === "Company" || nodeType === "PlacementDrive") return "Fact";
  if (nodeType === "EvidenceSet" || nodeType === "Decision") return "Proof";
  return "Document";
}

function rerenderCurrentKg() {
  const dnaContent = document.getElementById("dna-content");
  if (dnaContent && state._lastKg) {
    renderKnowledgeGraphContent(dnaContent, state._lastKg);
  }
}

window.kgZoom = function (delta) {
  const v = ensureKgViewState();
  v.zoom = Math.max(0.6, Math.min(2.0, Number((v.zoom + delta).toFixed(2))));
  rerenderCurrentKg();
};

window.kgResetView = function () {
  const v = ensureKgViewState();
  v.zoom = 1;
  v.showEdges = true;
  v.showLabels = true;
  v.hiddenGroups.clear();
  state.kgSelectedNode = null;
  rerenderCurrentKg();
};

window.kgToggleEdges = function () {
  const v = ensureKgViewState();
  v.showEdges = !v.showEdges;
  rerenderCurrentKg();
};

window.kgToggleLabels = function () {
  const v = ensureKgViewState();
  v.showLabels = !v.showLabels;
  rerenderCurrentKg();
};

window.kgToggleLegend = function () {
  const v = ensureKgViewState();
  v.legendOpen = !v.legendOpen;
  rerenderCurrentKg();
};

window.kgToggleGroup = function (group) {
  const v = ensureKgViewState();
  if (v.hiddenGroups.has(group)) v.hiddenGroups.delete(group);
  else v.hiddenGroups.add(group);
  rerenderCurrentKg();
};

window.kgSetAllGroups = function (showAll) {
  const v = ensureKgViewState();
  if (showAll) v.hiddenGroups.clear();
  else ["Document", "Policy", "Fact", "Correction", "Proof"].forEach((g) => v.hiddenGroups.add(g));
  rerenderCurrentKg();
};

function renderNodeGlyph(group, stroke, fill) {
  if (group === "Policy") {
    return `<polygon points="16,8 23,15 16,22 9,15" fill="${fill}" stroke="${stroke}" stroke-width="1.6"/>`;
  }
  if (group === "Correction") {
    return `<polygon points="16,8 22.5,11.7 22.5,18.3 16,22 9.5,18.3 9.5,11.7" fill="${fill}" stroke="${stroke}" stroke-width="1.6"/>`;
  }
  if (group === "Fact") {
    return `<circle cx="16" cy="15" r="6.5" fill="${fill}" stroke="${stroke}" stroke-width="1.6"/>`;
  }
  if (group === "Proof") {
    return `<path d="M16 8 L22 10.5 V15.5 C22 19 19.3 21.6 16 22.5 C12.7 21.6 10 19 10 15.5 V10.5 Z" fill="${fill}" stroke="${stroke}" stroke-width="1.6"/>`;
  }
  return `<rect x="10" y="9" width="12" height="12" rx="2" fill="${fill}" stroke="${stroke}" stroke-width="1.6"/>`;
}

function renderKnowledgeGraphContent(container, kg) {
  state._lastKg = kg;
  const view = ensureKgViewState();

  if (!kg || !Array.isArray(kg.nodes) || kg.nodes.length === 0) {
    container.innerHTML = `<div class="empty-state" style="padding:28px;"><h4>No Graph Data Available</h4><p class="help-text">Run an analysis with documents to populate the Evidence Knowledge Graph.</p></div>`;
    return;
  }

  const colOrder = {
    Student: 0,
    Company: 0,
    PlacementDrive: 0,
    Policy: 0,
    OfficialCorrection: 0,
    Document: 0,
    PolicyClause: 1,
    StudentAttribute: 2,
    EvidenceSet: 3,
    Decision: 3,
  };
  const typeColors = {
    Policy: { stroke: "#E8A849", fill: "#18140C" },
    OfficialCorrection: { stroke: "#F59E0B", fill: "#19130A" },
    Document: { stroke: "#94A3B8", fill: "#111622" },
    Student: { stroke: "#38BDF8", fill: "#0D1822" },
    Company: { stroke: "#38BDF8", fill: "#0D1822" },
    PlacementDrive: { stroke: "#38BDF8", fill: "#0D1822" },
    PolicyClause: { stroke: "#F5B942", fill: "#17140E" },
    StudentAttribute: { stroke: "#A1A1AA", fill: "#131826" },
    EvidenceSet: { stroke: "#10B981", fill: "#0C1915" },
    Decision: { stroke: "#10B981", fill: "#0B1D17" },
  };
  const edgeColors = {
    DOCUMENT_SUPERSEDES: "#71717A",
    DOCUMENT_CORRECTS: "#F59E0B",
    DOCUMENT_CONTRADICTS: "#EF4444",
    EVIDENCE_USED_IN: "#10B981",
    DECISION_DERIVED_FROM: "#10B981",
    DOCUMENT_SUPPORTS: "#94A3B8",
    FACT_ESTABLISHED_BY: "#A1A1AA",
    POLICY_CONTAINS: "#E8A849",
    POLICY_APPLIES_TO: "#E8A849",
  };

  // Count semantic groups across full real graph
  const groupCounts = { Document: 0, Policy: 0, Fact: 0, Correction: 0, Proof: 0 };
  kg.nodes.forEach((n) => {
    const g = getKgSemanticGroup(n.type);
    groupCounts[g] = (groupCounts[g] || 0) + 1;
  });

  const visibleNodes = kg.nodes.filter((n) => !view.hiddenGroups.has(getKgSemanticGroup(n.type)));
  const visibleIds = new Set(visibleNodes.map((n) => n.id));
  const visibleEdges = kg.edges.filter((e) => visibleIds.has(e.source) && visibleIds.has(e.target));

  const cols = [[], [], [], []];
  visibleNodes.forEach((n) => {
    cols[colOrder[n.type] ?? 0].push(n);
  });

  const nodeW = 178;
  const nodeH = 48;
  const gapY = 12;
  const colX = [20, 248, 476, 704];
  const maxRows = Math.max(...cols.map((c) => c.length), 1);
  const svgH = Math.max(290, maxRows * (nodeH + gapY) + 56);
  const svgW = 902;

  const pos = {};
  cols.forEach((colNodes, cIdx) => {
    const totalH = colNodes.length * nodeH + Math.max(0, colNodes.length - 1) * gapY;
    const topY = (svgH - totalH) / 2 + 8;
    colNodes.forEach((n, rIdx) => {
      pos[n.id] = { x: colX[cIdx], y: topY + rIdx * (nodeH + gapY), node: n };
    });
  });

  const sel = state.kgSelectedNode && visibleIds.has(state.kgSelectedNode) ? state.kgSelectedNode : null;
  const highlightedEdges = new Set();
  const highlightedNodes = new Set();
  if (sel) {
    highlightedNodes.add(sel);
    visibleEdges.forEach((e, idx) => {
      if (e.source === sel || e.target === sel) {
        highlightedEdges.add(idx);
        highlightedNodes.add(e.source);
        highlightedNodes.add(e.target);
      }
    });
    visibleEdges.forEach((e, idx) => {
      if (highlightedNodes.has(e.target) && e.relation === "DECISION_DERIVED_FROM") {
        highlightedEdges.add(idx);
        highlightedNodes.add(e.source);
      }
    });
  }

  const edgesSvg = view.showEdges
    ? visibleEdges
        .map((e, idx) => {
          const s = pos[e.source];
          const t = pos[e.target];
          if (!s || !t) return "";
          const sameCol = Math.abs(s.x - t.x) < 10;
          const x1 = s.x + nodeW;
          const y1 = s.y + nodeH / 2;
          const x2 = sameCol ? t.x + nodeW : t.x;
          const y2 = t.y + nodeH / 2;
          const cx1 = sameCol ? x1 + 42 : x1 + (x2 - x1) * 0.45;
          const cx2 = sameCol ? x2 + 42 : x2 - (x2 - x1) * 0.45;
          const col = edgeColors[e.relation] || "#52525B";
          const isDashed = e.relation === "DOCUMENT_SUPERSEDES" || e.relation === "DOCUMENT_CONTRADICTS";
          const dash = isDashed ? 'stroke-dasharray="5 4"' : "";

          const isGlow = sel && highlightedEdges.has(idx);
          const isDim = sel && !isGlow;
          const opacity = isGlow ? "1" : isDim ? "0.14" : "0.68";
          const sw = isGlow ? "3.0" : "1.5";
          const filterAttr = isGlow ? 'filter="url(#kgStringGlow)"' : "";
          const cls = isGlow ? 'class="kg-edge-glow"' : "";

          return `<path ${cls} d="M ${x1},${y1} C ${cx1},${y1} ${cx2},${y2} ${x2},${y2}" fill="none" stroke="${col}" stroke-opacity="${opacity}" stroke-width="${sw}" ${dash} ${filterAttr}><title>${escapeHtml(e.source)} ${escapeHtml(e.relation)} ${escapeHtml(e.target)}</title></path>`;
        })
        .join("")
    : "";

  const nodesSvg = Object.values(pos)
    .map(({ x, y, node }) => {
      const group = getKgSemanticGroup(node.type);
      const pal = typeColors[node.type] || { stroke: "#94A3B8", fill: "#131826" };
      const shortLabel = node.label.length > 20 ? node.label.slice(0, 19) + "…" : node.label;
      const isSelected = sel === node.id;
      const isConnected = sel && highlightedNodes.has(node.id);
      const isDim = sel && !isConnected;
      const opacityAttr = isDim ? 'opacity="0.22"' : 'opacity="1"';
      const sw = isSelected ? "2.4" : isConnected ? "1.9" : "1.3";
      const filterAttr = isSelected ? 'filter="url(#kgStringGlow)"' : "";
      const rx = group === "Fact" ? "20" : group === "Policy" || group === "Correction" ? "4" : "8";

      return `
      <g transform="translate(${x}, ${y})" style="cursor:pointer" ${opacityAttr} onclick="selectKnowledgeGraphNode('${escapeHtml(node.id)}')">
        <rect width="${nodeW}" height="${nodeH}" rx="${rx}" fill="${pal.fill}" stroke="${pal.stroke}" stroke-width="${sw}" ${filterAttr}/>
        ${renderNodeGlyph(group, pal.stroke, pal.fill)}
        ${view.showLabels ? `<text x="30" y="18" font-size="9" font-weight="700" fill="${pal.stroke}">${escapeHtml(node.type.toUpperCase())}</text><text x="30" y="35" font-size="11" font-weight="600" fill="#F4F4F5">${escapeHtml(shortLabel)}</text>` : `<text x="30" y="28" font-size="10.5" font-weight="600" fill="${pal.stroke}">${escapeHtml(node.id)}</text>`}
        <title>${escapeHtml(node.type)}: ${escapeHtml(node.label)}</title>
      </g>`;
    })
    .join("");

  const legendMeta = [
    { group: "Document", label: "Document", shape: "Rect", color: "#94A3B8" },
    { group: "Policy", label: "Policy / Clause", shape: "Diamond", color: "#E8A849" },
    { group: "Fact", label: "Fact / Entity", shape: "Circle", color: "#38BDF8" },
    { group: "Correction", label: "Correction", shape: "Hexagon", color: "#F59E0B" },
    { group: "Proof", label: "Proof / Verdict", shape: "Shield", color: "#10B981" },
  ];

  const legendHtml = view.legendOpen
    ? `<aside class="kg-floating-legend" aria-label="Node anatomy legend">
        <div class="kg-legend-head">
          <strong>Node Anatomy</strong>
          <div class="kg-legend-mini-btns">
            <button type="button" class="kg-mini-btn" onclick="kgSetAllGroups(true)">Show All</button>
            <button type="button" class="kg-mini-btn" onclick="kgSetAllGroups(false)">Hide All</button>
          </div>
        </div>
        <div class="kg-legend-items">
          ${legendMeta
            .map((m) => {
              const hidden = view.hiddenGroups.has(m.group);
              return `<button type="button" class="kg-legend-item${hidden ? " is-hidden-group" : ""}" onclick="kgToggleGroup('${m.group}')">
                <span class="kg-legend-dot" style="border-color:${m.color};color:${m.color};">${m.shape[0]}</span>
                <span class="kg-legend-name">${m.label}</span>
                <span class="kg-legend-count mono">${groupCounts[m.group] || 0}</span>
              </button>`;
            })
            .join("")}
        </div>
        <div class="kg-legend-edges">
          <span><i class="kg-edge-sample solid"></i> Established</span>
          <span><i class="kg-edge-sample dashed"></i> Superseded / Conflict</span>
        </div>
      </aside>`
    : "";

  container.innerHTML = `
    <div class="kg-toolbar">
      <div class="kg-stats help-text">
        <strong class="mono">${visibleNodes.length}/${kg.node_count}</strong> Nodes &bull;
        <strong class="mono">${visibleEdges.length}/${kg.edge_count}</strong> Edges
        ${sel ? ` &bull; Path: <strong class="mono text-gold">${escapeHtml(sel)}</strong>` : " &bull; Click any node to trace its path"}
      </div>
      <div class="kg-controls">
        <button type="button" class="btn btn-sm btn-ghost" onclick="kgZoom(-0.15)" title="Zoom out" aria-label="Zoom out">&minus;</button>
        <span class="kg-zoom-readout mono">${Math.round(view.zoom * 100)}%</span>
        <button type="button" class="btn btn-sm btn-ghost" onclick="kgZoom(0.15)" title="Zoom in" aria-label="Zoom in">+</button>
        <button type="button" class="btn btn-sm btn-ghost" onclick="kgToggleEdges()">Edges: ${view.showEdges ? "On" : "Off"}</button>
        <button type="button" class="btn btn-sm btn-ghost" onclick="kgToggleLabels()">Labels: ${view.showLabels ? "On" : "Off"}</button>
        <button type="button" class="btn btn-sm btn-ghost" onclick="kgToggleLegend()">${view.legendOpen ? "Hide Legend" : "Legend"}</button>
        <button type="button" class="btn btn-sm btn-ghost" onclick="kgResetView()">Reset</button>
      </div>
    </div>
    <div class="kg-canvas-wrap">
      <div class="kg-svg-scroll">
        <svg viewBox="0 0 ${svgW} ${svgH}" width="${Math.round(svgW * view.zoom)}" height="${Math.round(svgH * view.zoom)}" class="kg-svg" role="img" aria-label="Evidence Knowledge Graph">
          <defs>
            <filter id="kgStringGlow" x="-30%" y="-30%" width="160%" height="160%">
              <feGaussianBlur stdDeviation="3.2" result="blur"/>
              <feMerge>
                <feMergeNode in="blur"/>
                <feMergeNode in="SourceGraphic"/>
              </feMerge>
            </filter>
          </defs>
          <text x="20" y="18" font-size="10" font-weight="700" fill="#71717A">SOURCES &amp; ENTITIES</text>
          <text x="248" y="18" font-size="10" font-weight="700" fill="#71717A">POLICY CLAUSES</text>
          <text x="476" y="18" font-size="10" font-weight="700" fill="#71717A">ATTRIBUTES</text>
          <text x="704" y="18" font-size="10" font-weight="700" fill="#71717A">PROOF &amp; VERDICT</text>
          ${edgesSvg}
          ${nodesSvg}
        </svg>
        ${visibleNodes.length === 0 ? `<div class="kg-empty-filter">All node groups are hidden. Click <strong>Show All</strong> or <strong>Reset</strong>.</div>` : ""}
      </div>
      ${legendHtml}
    </div>
    <details class="bulk-details" style="margin-top:12px;">
      <summary>Inspect All ${kg.edge_count} Verified Graph Edges</summary>
      <ul style="margin:8px 0 0;padding-left:18px;font-size:12px;" class="mono">
        ${kg.edges.map((e) => `<li>${escapeHtml(e.source)} <strong>${escapeHtml(e.relation)}</strong> ${escapeHtml(e.target)}</li>`).join("")}
      </ul>
    </details>`;
}


// =========================================================
// PERSONAL ACADEMIC DOCUMENT LIBRARY & CASE INTEGRATION
// =========================================================

const LIBRARY_DEFAULT_CATEGORIES = [
  "Academic Transcripts",
  "Semester Mark Sheets",
  "Class 10 Mark Sheet",
  "Class 12 Mark Sheet",
  "Degree Certificates",
  "Bonafide Certificates",
  "Internship Certificates",
  "Course Completion Certificates",
  "Identity Documents",
  "Other Academic Documents",
];

const LIBRARY_ALLOWED_EXTS = [".pdf", ".doc", ".docx", ".jpg", ".jpeg", ".png"];
const LIBRARY_MAX_BYTES = 10 * 1024 * 1024;

const libraryState = {
  documents: [],
  categories: [...LIBRARY_DEFAULT_CATEGORIES],
  total: 0,
  selectedForCase: new Set(),
  pickerDocs: [],
};

function formatBytes(bytes) {
  if (!bytes || bytes < 1024) return `${bytes || 0} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatLibDate(iso) {
  if (!iso) return "Unknown";
  try {
    return new Date(iso).toLocaleDateString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
    });
  } catch {
    return iso;
  }
}

function getCategoryIconSvg(value) {
  const s = 'width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"';
  switch (value) {
    case "all":
      return `<svg ${s}><path d="M4 20h16a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.93a2 2 0 0 1-1.66-.9l-.82-1.2A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13c0 1.1.9 2 2 2Z"/></svg>`;
    case "Academic Transcripts":
      return `<svg ${s}><path d="M22 10v6M2 10l10-5 10 5-10 5z"/><path d="M6 12v5c3 3 9 3 12 0v-5"/></svg>`;
    case "Semester Mark Sheets":
      return `<svg ${s}><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="14" y2="17"/></svg>`;
    case "Class 10 Mark Sheet":
      return `<svg ${s}><circle cx="12" cy="12" r="9"/><text x="12" y="15" text-anchor="middle" font-size="8.5" font-weight="700" fill="currentColor" stroke="none">10</text></svg>`;
    case "Class 12 Mark Sheet":
      return `<svg ${s}><circle cx="12" cy="12" r="9"/><text x="12" y="15" text-anchor="middle" font-size="8.5" font-weight="700" fill="currentColor" stroke="none">12</text></svg>`;
    case "Degree Certificates":
      return `<svg ${s}><circle cx="12" cy="9" r="5.5"/><path d="m12 6.8.7 1.4 1.5.2-1.1 1.1.3 1.5-1.4-.7-1.4.7.3-1.5-1.1-1.1 1.5-.2z"/><path d="M8.5 14 7 21l5-2.5L17 21l-1.5-7"/></svg>`;
    case "Bonafide Certificates":
      return `<svg ${s}><circle cx="12" cy="9" r="5.5"/><path d="M8.5 14 7 21l5-2.5L17 21l-1.5-7"/></svg>`;
    case "Internship Certificates":
      return `<svg ${s}><rect x="3" y="7" width="18" height="13" rx="2"/><path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/><line x1="3" y1="13" x2="21" y2="13"/></svg>`;
    case "Course Completion Certificates":
      return `<svg ${s}><path d="M6 9H4.5a2.5 2.5 0 0 1 0-5H6"/><path d="M18 9h1.5a2.5 2.5 0 0 0 0-5H18"/><path d="M4 22h16"/><path d="M10 14.66V17c0 .55-.47.98-.97 1.21C7.85 18.75 7 20.24 7 22"/><path d="M14 14.66V17c0 .55.47.98.97 1.21C16.15 18.75 17 20.24 17 22"/><path d="M18 2H6v7a6 6 0 0 0 12 0V2Z"/></svg>`;
    case "Identity Documents":
      return `<svg ${s}><rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="9" cy="11" r="2"/><path d="M6.5 15.5c.7-1.2 1.6-1.8 2.5-1.8s1.8.6 2.5 1.8"/><line x1="14" y1="10" x2="18" y2="10"/><line x1="14" y1="14" x2="18" y2="14"/></svg>`;
    case "__custom__":
      return `<svg ${s}><circle cx="12" cy="12" r="9"/><line x1="12" y1="8" x2="12" y2="16"/><line x1="8" y1="12" x2="16" y2="12"/></svg>`;
    default:
      return `<svg ${s}><circle cx="12" cy="12" r="9"/><circle cx="8.5" cy="12" r="0.8" fill="currentColor"/><circle cx="12" cy="12" r="0.8" fill="currentColor"/><circle cx="15.5" cy="12" r="0.8" fill="currentColor"/></svg>`;
  }
}

function closeAllCustomSelects(exceptWrap = null) {
  document.querySelectorAll(".cw-select-wrap.is-open").forEach((wrap) => {
    if (wrap === exceptWrap) return;
    wrap.classList.remove("is-open");
    wrap.querySelector(".cw-select-trigger")?.setAttribute("aria-expanded", "false");
    wrap.querySelector(".cw-select-panel")?.classList.add("hidden");
  });
}

function syncCustomSelect(wrapId, selectEl) {
  const wrap = document.getElementById(wrapId);
  if (!wrap || !selectEl) return;
  const trigger = wrap.querySelector(".cw-select-trigger");
  const iconSlot = wrap.querySelector(".cw-select-icon");
  const labelSlot = wrap.querySelector(".cw-select-label");
  const panel = wrap.querySelector(".cw-select-panel");
  if (!trigger || !panel) return;

  const selectedOpt = selectEl.options[selectEl.selectedIndex] || selectEl.options[0];
  if (selectedOpt) {
    if (iconSlot) iconSlot.innerHTML = getCategoryIconSvg(selectedOpt.value);
    if (labelSlot) labelSlot.textContent = selectedOpt.textContent;
  }

  const checkSvg = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>`;

  panel.innerHTML = Array.from(selectEl.options)
    .map((opt) => {
      const isSelected = opt.value === selectEl.value;
      return `
        <button type="button" class="cw-select-option ${isSelected ? "is-selected" : ""}" role="option" aria-selected="${isSelected}" data-value="${escapeHtml(opt.value)}">
          <span class="cw-select-check" aria-hidden="true">${isSelected ? checkSvg : ""}</span>
          <span class="cw-select-icon" aria-hidden="true">${getCategoryIconSvg(opt.value)}</span>
          <span class="cw-select-label">${escapeHtml(opt.textContent)}</span>
        </button>`;
    })
    .join("");

  panel.querySelectorAll(".cw-select-option").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const val = btn.dataset.value;
      if (selectEl.value !== val) {
        selectEl.value = val;
        selectEl.dispatchEvent(new Event("change", { bubbles: true }));
      }
      syncCustomSelect(wrapId, selectEl);
      closeAllCustomSelects();
    });
  });

  if (!wrap.dataset.cwBound) {
    wrap.dataset.cwBound = "1";
    trigger.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = !wrap.classList.contains("is-open");
      closeAllCustomSelects(wrap);
      wrap.classList.toggle("is-open", willOpen);
      trigger.setAttribute("aria-expanded", willOpen ? "true" : "false");
      panel.classList.toggle("hidden", !willOpen);
    });
  }
}

function populateLibraryCategorySelects(categories) {
  const uploadSel = document.getElementById("library-upload-category");
  const filterSel = document.getElementById("library-filter-category");
  if (uploadSel) {
    const prev = uploadSel.value || "Academic Transcripts";
    uploadSel.innerHTML =
      categories.map((c) => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join("") +
      `<option value="__custom__">+ Custom Category...</option>`;
    if (categories.includes(prev) || prev === "__custom__") {
      uploadSel.value = prev;
    }
    syncCustomSelect("cw-upload-category-wrap", uploadSel);
  }
  if (filterSel) {
    const prevFilter = filterSel.value || "all";
    filterSel.innerHTML =
      `<option value="all">All Categories</option>` +
      categories.map((c) => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join("");
    filterSel.value = categories.includes(prevFilter) ? prevFilter : "all";
    syncCustomSelect("cw-filter-category-wrap", filterSel);
  }
}

async function loadLibraryView() {
  const authGate = document.getElementById("library-auth-gate");
  const mainBox = document.getElementById("library-main-container");
  if (!authGate || !mainBox) return;

  if (!state.currentUser) {
    authGate.classList.remove("hidden");
    mainBox.classList.add("hidden");
    return;
  }
  authGate.classList.add("hidden");
  mainBox.classList.remove("hidden");

  const q = (document.getElementById("library-search-input")?.value || "").trim();
  const category = document.getElementById("library-filter-category")?.value || "all";
  const sort = document.getElementById("library-sort-select")?.value || "newest";

  const params = new URLSearchParams();
  if (q) params.set("q", q);
  if (category && category !== "all") params.set("category", category);
  if (sort) params.set("sort", sort);

  try {
    const res = await fetch(`/api/library/documents?${params.toString()}`);
    if (res.status === 401) {
      state.currentUser = null;
      updateAuthNavbar();
      authGate.classList.remove("hidden");
      mainBox.classList.add("hidden");
      return;
    }
    if (!res.ok) throw new Error("Failed to load library.");
    const data = await res.json();
    libraryState.documents = data.documents || [];
    libraryState.total = data.total || 0;
    libraryState.categories = data.categories || [...LIBRARY_DEFAULT_CATEGORIES];

    populateLibraryCategorySelects(libraryState.categories);
    renderLibraryDocuments();
  } catch (err) {
    const grid = document.getElementById("library-doc-grid");
    if (grid) {
      grid.innerHTML = `<div class="card"><p class="validation-msg">${escapeHtml(err.message || "Error loading Document Library.")}</p></div>`;
    }
  }
}

function renderLibraryDocuments() {
  const badge = document.getElementById("library-total-badge");
  const emptyEl = document.getElementById("library-empty-state");
  const grid = document.getElementById("library-doc-grid");
  if (!badge || !emptyEl || !grid) return;

  const allDocs = libraryState.documents || [];
  let extractedCount = 0;
  let reviewCount = 0;
  let failedCount = 0;
  allDocs.forEach((doc) => {
    const st = doc.extraction_status || "pending";
    if (st === "success") extractedCount += 1;
    else if (st === "needs_review" || st === "partial") reviewCount += 1;
    else if (st === "failed") failedCount += 1;
  });
  const setTxt = (id, val) => {
    const el = document.getElementById(id);
    if (el) el.textContent = val;
  };
  setTxt("lib-stat-total", libraryState.total);
  setTxt("lib-stat-extracted", extractedCount);
  setTxt("lib-stat-review", reviewCount);
  setTxt("lib-stat-failed", failedCount);

  badge.textContent = `${libraryState.total} Document${libraryState.total === 1 ? "" : "s"}`;

  if (libraryState.total === 0) {
    emptyEl.classList.remove("hidden");
    grid.innerHTML = "";
    return;
  }
  emptyEl.classList.add("hidden");

  const statusFilter = document.getElementById("library-filter-status")?.value || "all";
  const typeFilter = document.getElementById("library-filter-type")?.value || "all";
  const visibleDocs = allDocs.filter((doc) => {
    const st = doc.extraction_status || "pending";
    if (statusFilter !== "all" && st !== statusFilter) return false;
    if (typeFilter !== "all" && String(doc.file_type || "").toUpperCase() !== typeFilter.toUpperCase()) return false;
    return true;
  });

  if (!visibleDocs.length) {
    grid.innerHTML = `<div class="card empty-state"><p class="help-text">No documents match your current search, category, status, or file-type filter.</p></div>`;
    return;
  }

  grid.innerHTML = visibleDocs
    .map((doc) => {
      const extStatus = doc.extraction_status || "pending";
      const extBadgeClass =
        extStatus === "success"
          ? "status-eligible"
          : extStatus === "failed"
          ? "status-ineligible"
          : extStatus === "needs_review" || extStatus === "partial"
          ? "status-insufficient"
          : "status-neutral";
      const extLabel =
        extStatus === "success"
          ? "Extracted"
          : extStatus === "needs_review"
          ? "Needs Review"
          : extStatus === "partial"
          ? "Partial"
          : extStatus === "failed"
          ? "Failed"
          : "Pending";
      const showRetry = extStatus === "needs_review" || extStatus === "partial" || extStatus === "failed";
      const details = doc.extraction_details || {};
      const ocrChip =
        details.ocr_confidence !== null && details.ocr_confidence !== undefined
          ? `<span class="ws-fmt-chip mono">OCR ${(details.ocr_confidence * 100).toFixed(0)}%</span>`
          : "";
      const detectedHint =
        doc.detected_category && doc.detected_category !== doc.category
          ? `<span class="lib-detected-hint">Detected: ${escapeHtml(doc.detected_category)}</span>`
          : "";
      return `
    <article class="lib-doc-card lib-card-${extStatus === "success" ? "ok" : extStatus === "failed" ? "fail" : extStatus === "needs_review" || extStatus === "partial" ? "warn" : "neutral"}" data-doc-id="${doc.id}">
      <div class="lib-doc-head">
        <div class="lib-doc-id-row">
          <span class="doc-id-tag">${escapeHtml(doc.doc_code)}</span>
          <span class="badge badge-neutral mono">${escapeHtml(doc.file_type)}</span>
          ${ocrChip}
        </div>
        <span class="status-pill ${extBadgeClass}">${extLabel}</span>
      </div>
      <h4 class="lib-doc-title" title="${escapeHtml(doc.name)}">${escapeHtml(doc.name)}</h4>
      <div class="lib-doc-meta">
        <div class="lib-doc-cat-row">
          <span class="badge badge-indigo">${escapeHtml(doc.category)}</span>
          <span class="status-pill status-neutral">${escapeHtml(doc.verification_status)}</span>
        </div>
        ${detectedHint}
        <span class="help-text mono">${formatBytes(doc.size_bytes)} &bull; ${formatLibDate(doc.created_at)}</span>
      </div>
      <div class="lib-doc-actions">
        <button type="button" class="btn btn-sm btn-ghost lib-preview-btn" onclick="previewLibraryDoc(${doc.id})">Preview</button>
        <button type="button" class="btn btn-sm btn-ghost" onclick="downloadLibraryDoc(${doc.id})">Download</button>
        <button type="button" class="btn btn-sm btn-ghost" onclick="renameLibraryDoc(${doc.id})">Rename</button>
        <button type="button" class="btn btn-sm btn-ghost" onclick="recategorizeLibraryDoc(${doc.id})">Category</button>
        ${showRetry ? `<button type="button" class="btn btn-sm btn-warning-outline" onclick="retryLibraryExtraction(${doc.id})">Retry Extract</button>` : ""}
        <button type="button" class="btn btn-sm btn-danger-outline" onclick="deleteLibraryDoc(${doc.id})">Delete</button>
      </div>
    </article>`;
    })
    .join("");
}

function getSelectedUploadCategory() {
  const sel = document.getElementById("library-upload-category");
  const customInput = document.getElementById("library-custom-category");
  if (!sel) return "Other Academic Documents";
  if (sel.value === "__custom__") {
    const customVal = (customInput?.value || "").trim();
    return customVal || "Other Academic Documents";
  }
  return sel.value || "Other Academic Documents";
}

function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(new Error("Failed to read file."));
    reader.readAsDataURL(file);
  });
}

function uploadSingleLibraryFileWithProgress(payload, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/library/documents");
    xhr.setRequestHeader("Content-Type", "application/json");
    xhr.upload.onprogress = (evt) => {
      if (evt.lengthComputable && onProgress) {
        onProgress(Math.round((evt.loaded / evt.total) * 100));
      }
    };
    xhr.onload = () => {
      let data = {};
      try {
        data = JSON.parse(xhr.responseText || "{}");
      } catch {
        data = {};
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(data);
      } else {
        reject(new Error(data.detail || `Upload failed (${xhr.status})`));
      }
    };
    xhr.onerror = () => reject(new Error("Network error during upload."));
    xhr.send(JSON.stringify(payload));
  });
}

async function handleLibraryFilesUpload(fileList) {
  if (!state.currentUser) {
    switchView("auth");
    return;
  }
  const files = Array.from(fileList || []);
  if (!files.length) return;

  const queueEl = document.getElementById("library-upload-queue");
  if (queueEl) {
    queueEl.classList.remove("hidden");
    queueEl.innerHTML = "";
  }

  const category = getSelectedUploadCategory();

  for (let i = 0; i < files.length; i++) {
    const file = files[i];
    const itemId = `lib-up-${Date.now()}-${i}`;
    const rowEl = document.createElement("div");
    rowEl.className = "upload-queue-item";
    rowEl.id = itemId;
    rowEl.innerHTML = `
      <div class="upload-queue-top">
        <span class="mono">${escapeHtml(file.name)} (${formatBytes(file.size)})</span>
        <span class="upload-status-text status-pill status-neutral">Validating...</span>
      </div>
      <div class="upload-progress-track"><div class="upload-progress-fill" style="width:0%"></div></div>
    `;
    queueEl?.appendChild(rowEl);

    const statusBadge = rowEl.querySelector(".upload-status-text");
    const fillEl = rowEl.querySelector(".upload-progress-fill");

    const ext = "." + (file.name.split(".").pop() || "").toLowerCase();
    if (!LIBRARY_ALLOWED_EXTS.includes(ext)) {
      statusBadge.textContent = "Invalid format";
      statusBadge.className = "upload-status-text status-pill status-failed";
      continue;
    }
    if (file.size <= 0 || file.size > LIBRARY_MAX_BYTES) {
      statusBadge.textContent = file.size <= 0 ? "Empty file" : "Exceeds 10 MB";
      statusBadge.className = "upload-status-text status-pill status-failed";
      continue;
    }

    try {
      statusBadge.textContent = "Uploading 0%";
      const b64 = await fileToBase64(file);
      const uploaded = await uploadSingleLibraryFileWithProgress(
        {
          name: file.name,
          category,
          mime_type: file.type || "",
          content_base64: b64,
        },
        (pct) => {
          if (fillEl) fillEl.style.width = `${pct}%`;
          statusBadge.textContent = `Uploading ${pct}%`;
        }
      );
      if (fillEl) fillEl.style.width = "100%";
      statusBadge.textContent = `Uploaded (${uploaded.doc_code})`;
      statusBadge.className = "upload-status-text status-pill status-live";
    } catch (err) {
      statusBadge.textContent = err.message || "Failed";
      statusBadge.className = "upload-status-text status-pill status-failed";
    }
  }

  await loadLibraryView();
}

window.previewLibraryDoc = function (docId) {
  const doc = libraryState.documents.find((d) => d.id === docId);
  if (!doc) return;
  document.getElementById("lib-preview-title").textContent = `${doc.doc_code} — ${doc.name}`;
  const body = document.getElementById("lib-preview-body");
  const contentUrl = `/api/library/documents/${doc.id}/content`;

  let mediaPreview = `<p class="help-text">Inline visual preview is available for PDF, JPG, and PNG files. Use Download for ${escapeHtml(doc.file_type)} files.</p>`;
  if (doc.file_type === "PDF") {
    mediaPreview = `<iframe src="${contentUrl}" title="${escapeHtml(doc.name)}" class="lib-preview-frame"></iframe>`;
  } else if (doc.file_type === "JPG" || doc.file_type === "PNG") {
    mediaPreview = `<img src="${contentUrl}" alt="${escapeHtml(doc.name)}" class="lib-preview-image" />`;
  }

  const details = doc.extraction_details || {};
  const traces = details.evidence_traces || [];
  const reviewReasons = details.review_reasons || [];
  const ocrLine =
    details.ocr_confidence !== null && details.ocr_confidence !== undefined
      ? `<span class="badge badge-neutral mono">OCR Conf: ${(details.ocr_confidence * 100).toFixed(0)}%</span>`
      : "";
  const reviewBlock = reviewReasons.length
    ? `<div class="validation-msg" style="margin:10px 0;">${reviewReasons.map((r) => `<div>&bull; ${escapeHtml(r)}</div>`).join("")}</div>`
    : "";
  const traceBlock = traces.length
    ? `<div class="lib-trace-box">
        <div class="lib-trace-head"><strong>Page-Level Evidence Traces (${traces.length})</strong></div>
        <ul class="lib-trace-list">${traces
          .map(
            (t) =>
              `<li><span class="ws-fmt-chip mono">p.${t.page_number || 1}</span> <strong>${escapeHtml(t.field_name)}</strong>: <span class="mono">${escapeHtml(String(t.field_value))}</span> <span class="status-pill ${t.validation_status === "valid" ? "status-eligible" : "status-insufficient"}">${escapeHtml(t.validation_status)}</span></li>`
          )
          .join("")}</ul>
      </div>`
    : "";

  const metaItems = [
    ["Category", doc.category],
    ["Type / Size", `${doc.file_type} • ${formatBytes(doc.size_bytes)}`],
    ["Verification", doc.verification_status || "unverified"],
    ["Method", details.extraction_method || "n/a"],
  ];
  if (details.ocr_confidence !== null && details.ocr_confidence !== undefined) {
    metaItems.push(["OCR Confidence", `${(details.ocr_confidence * 100).toFixed(0)}%`]);
  }
  if (details.page_count) {
    metaItems.push(["Pages", String(details.page_count)]);
  }

  body.innerHTML = `
    <div class="lib-preview-meta-grid">
      ${metaItems.map(([k, v]) => `<div class="lib-pm-cell"><span>${escapeHtml(k)}</span><strong class="mono">${escapeHtml(v)}</strong></div>`).join("")}
    </div>
    ${reviewBlock}
    <div class="lib-preview-viewer">${mediaPreview}</div>
    ${traceBlock}
    <div class="form-group" style="margin-top:14px;">
      <label for="lib-extracted-text-edit">Case Attachment Text / Summary</label>
      <textarea id="lib-extracted-text-edit" rows="4">${escapeHtml(doc.extracted_text || "")}</textarea>
      <p class="help-text">This text is used when you attach ${escapeHtml(doc.doc_code)} to an eligibility case.</p>
    </div>
    <div style="display:flex;gap:8px;flex-wrap:wrap;">
      <button type="button" class="btn btn-sm btn-primary" onclick="saveLibraryExtractedText(${doc.id})">Save Attachment Text</button>
      <button type="button" class="btn btn-sm btn-ghost" onclick="retryLibraryExtraction(${doc.id})">Retry Extraction</button>
      <button type="button" class="btn btn-sm btn-ghost" onclick="downloadLibraryDoc(${doc.id})">Download Original</button>
    </div>
  `;
  openPanel("library-preview-drawer");
};

let _libActionInFlight = false;
window.retryLibraryExtraction = async function (docId) {
  if (_libActionInFlight) return;
  _libActionInFlight = true;
  try {
    const res = await fetch(`/api/library/documents/${docId}/retry-extraction`, { method: "POST" });
    if (!res.ok) {
      setLibraryFeedback(await parseApiError(res, "Retry extraction failed."), "error");
      return;
    }
    setLibraryFeedback("Extraction retried successfully.", "success");
    await loadLibraryView();
    if (document.getElementById("library-preview-drawer")?.classList.contains("open")) {
      window.previewLibraryDoc(docId);
    }
  } catch {
    setLibraryFeedback("Network error while retrying extraction.", "error");
  } finally {
    _libActionInFlight = false;
  }
};

window.saveLibraryExtractedText = async function (docId) {
  const ta = document.getElementById("lib-extracted-text-edit");
  if (!ta || _libActionInFlight) return;
  _libActionInFlight = true;
  try {
    const res = await fetch(`/api/library/documents/${docId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ extracted_text: ta.value }),
    });
    if (!res.ok) {
      setLibraryFeedback(await parseApiError(res, "Failed to save attachment text."), "error");
      return;
    }
    setLibraryFeedback("Attachment text saved.", "success");
    await loadLibraryView();
    window.previewLibraryDoc(docId);
  } catch {
    setLibraryFeedback("Network error while saving attachment text.", "error");
  } finally {
    _libActionInFlight = false;
  }
};

window.downloadLibraryDoc = function (docId) {
  window.open(`/api/library/documents/${docId}/content?download=1`, "_blank");
};

window.renameLibraryDoc = async function (docId) {
  const doc = libraryState.documents.find((d) => d.id === docId);
  if (!doc) return;
  const nextName = prompt("Enter new document name:", doc.name);
  if (!nextName || !nextName.trim() || nextName.trim() === doc.name) return;
  try {
    const res = await fetch(`/api/library/documents/${docId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: nextName.trim() }),
    });
    if (!res.ok) {
      setLibraryFeedback(await parseApiError(res, "Failed to rename document."), "error");
      return;
    }
    setLibraryFeedback(`Renamed to "${nextName.trim()}".`, "success");
    await loadLibraryView();
  } catch {
    setLibraryFeedback("Network error while renaming document.", "error");
  }
};

window.recategorizeLibraryDoc = async function (docId) {
  const doc = libraryState.documents.find((d) => d.id === docId);
  if (!doc) return;
  const hint = libraryState.categories.join(", ");
  const nextCat = prompt(`Enter new category for "${doc.name}"\n(${hint}):`, doc.category);
  if (!nextCat || !nextCat.trim() || nextCat.trim() === doc.category) return;
  try {
    const res = await fetch(`/api/library/documents/${docId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ category: nextCat.trim() }),
    });
    if (!res.ok) {
      setLibraryFeedback(await parseApiError(res, "Failed to update category."), "error");
      return;
    }
    setLibraryFeedback(`Updated category to "${nextCat.trim()}".`, "success");
    await loadLibraryView();
  } catch {
    setLibraryFeedback("Network error while updating category.", "error");
  }
};

window.deleteLibraryDoc = async function (docId) {
  const doc = libraryState.documents.find((d) => d.id === docId);
  if (!doc) return;
  if (!confirm(`Delete "${doc.name}" (${doc.doc_code}) from your Document Library?`)) return;
  try {
    const res = await fetch(`/api/library/documents/${docId}`, { method: "DELETE" });
    if (!res.ok) {
      setLibraryFeedback(await parseApiError(res, "Failed to delete document."), "error");
      return;
    }
    libraryState.selectedForCase.delete(doc.id);
    setLibraryFeedback(`Deleted "${doc.name}".`, "success");
    await loadLibraryView();
  } catch {
    setLibraryFeedback("Network error while deleting document.", "error");
  }
};

// --- Workspace Case Integration ---
async function toggleWorkspaceLibraryPicker() {
  const picker = document.getElementById("workspace-lib-picker");
  const listEl = document.getElementById("workspace-lib-list");
  if (!picker || !listEl) return;

  const isHidden = picker.classList.contains("hidden");
  if (!isHidden) {
    picker.classList.add("hidden");
    return;
  }
  picker.classList.remove("hidden");

  if (!state.currentUser) {
    listEl.innerHTML = `<p class="help-text">Sign in to browse and attach documents from your personal Document Library. <button type="button" class="btn btn-sm btn-ghost" onclick="switchView('auth')">Sign In</button></p>`;
    return;
  }

  listEl.innerHTML = `<p class="help-text">Loading your Document Library...</p>`;
  try {
    const res = await fetch("/api/library/documents");
    if (!res.ok) throw new Error("Unable to load library.");
    const data = await res.json();
    libraryState.pickerDocs = data.documents || [];
    renderWorkspaceLibraryPicker();
  } catch (err) {
    listEl.innerHTML = `<p class="validation-msg">${escapeHtml(err.message)}</p>`;
  }
}

function renderWorkspaceLibraryPicker() {
  const listEl = document.getElementById("workspace-lib-list");
  const countEl = document.getElementById("workspace-lib-selected-count");
  if (!listEl) return;

  if (!libraryState.pickerDocs.length) {
    listEl.innerHTML = `<p class="help-text">Your Document Library is empty. <button type="button" class="btn btn-sm btn-ghost" onclick="switchView('library')">Open Document Library</button></p>`;
    if (countEl) countEl.textContent = "0 selected";
    return;
  }

  listEl.innerHTML = libraryState.pickerDocs
    .map((doc) => {
      const checked = libraryState.selectedForCase.has(doc.id) ? "checked" : "";
      const selectedClass = checked ? "is-selected" : "";
      return `
        <label class="workspace-lib-item ${selectedClass}">
          <input type="checkbox" value="${doc.id}" ${checked} onchange="toggleWorkspaceLibSelection(${doc.id}, this.checked)" />
          <span class="doc-id-tag">${escapeHtml(doc.doc_code)}</span>
          <span class="workspace-lib-name">${escapeHtml(doc.name)}</span>
          <span class="badge badge-neutral">${escapeHtml(doc.category)}</span>
        </label>`;
    })
    .join("");

  if (countEl) {
    countEl.textContent = `${libraryState.selectedForCase.size} selected`;
  }
}

window.toggleWorkspaceLibSelection = function (docId, isChecked) {
  if (isChecked) {
    libraryState.selectedForCase.add(docId);
  } else {
    libraryState.selectedForCase.delete(docId);
  }
  renderWorkspaceLibraryPicker();
};

function attachSelectedLibraryDocsToCase() {
  const msg = document.getElementById("doc-validation-msg");
  if (msg) msg.textContent = "";

  if (!libraryState.selectedForCase.size) {
    if (msg) msg.textContent = "Select at least one document from your library to attach.";
    return;
  }

  const existingIds = new Set(state.documents.map((d) => d.id.toLowerCase()));
  let attachedCount = 0;

  for (const docId of libraryState.selectedForCase) {
    if (state.documents.length >= 30) {
      if (msg) msg.textContent = "Stopped at 30-document maximum limit per case.";
      break;
    }
    const doc = libraryState.pickerDocs.find((d) => d.id === docId);
    if (!doc) continue;
    if (!existingIds.has(doc.doc_code.toLowerCase())) {
      state.documents.push({
        id: doc.doc_code,
        text: doc.extracted_text || `${doc.name} (${doc.category}, ${doc.file_type})`,
      });
      existingIds.add(doc.doc_code.toLowerCase());
      attachedCount++;
    }
  }

  libraryState.selectedForCase.clear();
  renderWorkspaceLibraryPicker();
  renderDocList();
  if (msg && attachedCount > 0) {
    msg.textContent = `Attached ${attachedCount} library document${attachedCount === 1 ? "" : "s"} to case packet.`;
  }
}

document.addEventListener("DOMContentLoaded", () => {
  populateLibraryCategorySelects(LIBRARY_DEFAULT_CATEGORIES);

  const fileInput = document.getElementById("library-file-input");
  const dropzone = document.getElementById("library-dropzone");
  const uploadTrigger = document.getElementById("btn-lib-upload-trigger");
  const emptyUploadBtn = document.getElementById("btn-lib-empty-upload");
  const uploadCatSel = document.getElementById("library-upload-category");
  const customCatWrap = document.getElementById("library-custom-cat-wrap");

  if (uploadTrigger && fileInput) {
    uploadTrigger.addEventListener("click", () => fileInput.click());
  }
  if (emptyUploadBtn && fileInput) {
    emptyUploadBtn.addEventListener("click", () => fileInput.click());
  }
  if (dropzone && fileInput) {
    dropzone.addEventListener("click", () => fileInput.click());
    dropzone.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        fileInput.click();
      }
    });
    dropzone.addEventListener("dragover", (e) => {
      e.preventDefault();
      dropzone.classList.add("is-dragover");
    });
    dropzone.addEventListener("dragleave", () => {
      dropzone.classList.remove("is-dragover");
    });
    dropzone.addEventListener("drop", (e) => {
      e.preventDefault();
      dropzone.classList.remove("is-dragover");
      if (e.dataTransfer?.files?.length) {
        handleLibraryFilesUpload(e.dataTransfer.files);
      }
    });
  }
  if (fileInput) {
    fileInput.addEventListener("change", (e) => {
      if (e.target.files?.length) {
        handleLibraryFilesUpload(e.target.files);
        e.target.value = "";
      }
    });
  }
  if (uploadCatSel && customCatWrap) {
    uploadCatSel.addEventListener("change", () => {
      customCatWrap.classList.toggle("hidden", uploadCatSel.value !== "__custom__");
    });
  }

  const searchInp = document.getElementById("library-search-input");
  const filterSel = document.getElementById("library-filter-category");
  const sortSel = document.getElementById("library-sort-select");
  if (searchInp) searchInp.addEventListener("input", () => loadLibraryView());
  if (filterSel) filterSel.addEventListener("change", () => loadLibraryView());
  if (sortSel) sortSel.addEventListener("change", () => loadLibraryView());

  const togglePickerBtn = document.getElementById("btn-toggle-lib-picker");
  const attachBtn = document.getElementById("btn-attach-lib-docs");
  if (togglePickerBtn) togglePickerBtn.addEventListener("click", toggleWorkspaceLibraryPicker);
  if (attachBtn) attachBtn.addEventListener("click", attachSelectedLibraryDocsToCase);

  document.addEventListener("click", (e) => {
    if (!e.target.closest(".cw-select-wrap")) closeAllCustomSelects();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeAllCustomSelects();
  });
});


// --- Step 5A Shared Helpers: Error Parsing, Library Feedback & Workspace Ingestion ---
async function parseApiError(res, fallback) {
  const statusMap = {
    400: "Invalid request.",
    401: "Authentication required. Please sign in.",
    403: "Insufficient permissions for this action.",
    404: "Requested resource was not found.",
    409: "Conflict: duplicate or already existing item.",
    413: "File exceeds the maximum allowed upload size (10 MB).",
    422: "Validation error. Check the submitted fields.",
    429: "Rate limit exceeded. Please wait and try again.",
    500: "Server error. Please try again later.",
  };
  try {
    const data = await res.json();
    if (typeof data?.detail === "string" && data.detail.trim()) return data.detail;
  } catch {
    // Non-JSON error body
  }
  return statusMap[res.status] || fallback || `Request failed (${res.status}).`;
}

function setLibraryFeedback(message, kind = "info") {
  const el = document.getElementById("library-feedback-banner");
  if (!el) return;
  el.classList.remove("hidden");
  el.style.color = kind === "error" ? "#fca5a5" : kind === "success" ? "#6ee7b7" : "var(--text-secondary)";
  el.textContent = message;
}

let _wsUploadInFlight = false;
async function handleWorkspaceFileUpload(file) {
  const ext = "." + (file.name.split(".").pop() || "").toLowerCase();
  if (ext === ".json" || ext === ".txt") {
    const reader = new FileReader();
    reader.onload = () => {
      parseBulkDocuments(String(reader.result));
      setWorkspaceUploadStatus(`Imported text records from ${file.name} (${ext.toUpperCase().slice(1)}).`, "success");
    };
    reader.onerror = () => {
      setWorkspaceUploadStatus(`Could not read ${file.name}.`, "error");
    };
    reader.readAsText(file);
    return;
  }

  const allowedBinary = [".pdf", ".docx", ".png", ".jpg", ".jpeg"];
  if (!allowedBinary.includes(ext)) {
    setWorkspaceUploadStatus(`Unsupported file format "${ext}". Use PDF, DOCX, PNG, JPG, JPEG, JSON, or TXT.`, "error");
    return;
  }
  if (file.size <= 0 || file.size > LIBRARY_MAX_BYTES) {
    setWorkspaceUploadStatus(
      file.size <= 0 ? "Uploaded file is empty." : "File exceeds the 10 MB upload limit.",
      "error"
    );
    return;
  }
  if (state.documents.length >= 30) {
    setWorkspaceUploadStatus("Maximum 30 documents allowed per case.", "error");
    return;
  }
  if (_wsUploadInFlight) return;
  _wsUploadInFlight = true;
  setWorkspaceUploadStatus(`Uploading & extracting ${file.name}...`, "info");

  try {
    const b64 = await fileToBase64(file);
    const nextId = `D${state.documents.length + 1}`;
    const res = await fetch("/api/library/workspace/ingest", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ doc_id: nextId, filename: file.name, content_base64: b64 }),
    });
    if (!res.ok) {
      const msg = await parseApiError(res, "Document ingestion failed.");
      setWorkspaceUploadStatus(msg, "error");
      return;
    }
    const ingested = await res.json();
    const docText = ingested.extracted_summary_for_case || ingested.full_text || `Uploaded ${ingested.file_type}: ${file.name}`;
    ensureDocMetaMap()[ingested.doc_id] = {
      filename: file.name,
      file_type: ingested.file_type,
      extraction_status: ingested.extraction_status,
      extraction_method: ingested.extraction_method,
      ocr_confidence: ingested.ocr_confidence,
      page_count: ingested.page_count,
      review_reasons: ingested.review_reasons || [],
    };
    state.documents.push({ id: ingested.doc_id, text: docText });
    renderDocList();
    const ocrNote = ingested.ocr_confidence != null ? ` • OCR ${(ingested.ocr_confidence * 100).toFixed(0)}%` : "";
    const tone =
      ingested.extraction_status === "failed"
        ? "error"
        : ingested.extraction_status === "needs_review" || ingested.extraction_status === "partial"
        ? "warn"
        : "success";
    setWorkspaceUploadStatus(
      `Added ${ingested.doc_id} from ${file.name} — status: ${ingested.extraction_status}${ocrNote}.`,
      tone
    );
  } catch {
    setWorkspaceUploadStatus("Network error during document ingestion.", "error");
  } finally {
    _wsUploadInFlight = false;
  }
}
