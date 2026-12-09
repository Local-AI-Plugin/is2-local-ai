// Operator console: upload -> intake review -> candidate report -> COA decision.
// Plain JS, no build step. Every value from the API is escaped before rendering.
"use strict";

const $ = (selector) => document.querySelector(selector);
const S = {
  runs: [], run: null, tab: "intake", intake: null, selected: null, fullBrief: false,
  candidate: null, coa: null, pending: 0, error: "", note: "", adding: false, timer: null,
};
const FINISHED = new Set(["feasible", "unresolved", "blocked", "infeasible", "invalid_candidate", "error"]);
const STATUS_TEXT = {
  running: "working", awaiting_review: "awaiting review", feasible: "COA ready",
  unresolved: "COA ready", blocked: "blocked", infeasible: "infeasible",
  invalid_candidate: "candidate failed checks", error: "error",
};
const TABS = ["intake", "candidate", "coa"];
const STATUS_CHIP = {
  "to review": "", edited: "edited", clarify: "warn", missing: "warn", empty: "",
  confirmed: "confirmed",
};
const ICON_ALERT = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v6M12 16.5v.5"/></svg>';
const ICON_LOCK = '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/></svg>';

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
// "2026-12-08T22:51:34.98+00:00" -> "2026-12-08 22:51Z" (the board runs on UTC).
const when = (iso) => { const d = new Date(iso); return isNaN(d) ? String(iso ?? "") : `${d.toISOString().slice(0, 16).replace("T", " ")}Z`; };
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

async function api(method, path, body) {
  const options = { method, headers: {} };
  if (body instanceof FormData) options.body = body;
  else if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await fetch(path, options);
  const data = response.headers.get("content-type")?.includes("json") ? await response.json() : null;
  if (!response.ok) {
    const detail = data?.detail;
    const message = typeof detail === "string" ? detail
      : detail?.reasons ? `${detail.message}: ${detail.reasons.join("; ")}`
      : Array.isArray(detail) ? detail.map((d) => d.msg).join("; ")
      : `${response.status} ${response.statusText}`;
    throw new Error(message);
  }
  return data;
}

// Loading ------------------------------------------------------------------------------

// "#<run id>/<tab>": a reload stays on the same run; the bare address opens home.
function linked() {
  const [run, tab] = decodeURIComponent(location.hash.slice(1)).split("/");
  return { run: run || null, tab: TABS.includes(tab) ? tab : null };
}

async function loadRuns(selectId) {
  S.runs = await api("GET", "/api/runs");
  const id = selectId === undefined ? linked().run : selectId;
  await selectRun(S.runs.some((r) => r.run_id === id) ? id : null);
}

async function selectRun(id) {
  clearTimeout(S.timer);
  Object.assign(S, { run: null, intake: null, candidate: null, coa: null, selected: null, error: "", adding: false });
  if (id) S.run = await api("GET", `/api/runs/${encodeURIComponent(id)}`);
  syncRunList();
  await loadDetails();
  const link = linked();
  if (S.run && link.run === S.run.run_id && link.tab) S.tab = link.tab;
  else if (S.run && S.run.has_review && !S.intake?.committed) S.tab = "intake";
  else if (S.coa) S.tab = S.coa.review_status === "pending" ? "candidate" : "coa";
  render();
  schedulePoll();
}

function syncRunList() {
  if (S.run) S.runs = S.runs.map((r) => (r.run_id === S.run.run_id ? S.run : r));
}

async function loadDetails() {
  const run = S.run;
  if (!run) return;
  const base = `/api/runs/${encodeURIComponent(run.run_id)}`;
  if (run.has_review && !S.intake && run.status !== "running") {
    // The first view re-runs the intake check on a preview of the commit.
    S.checking = true; render();
    try { S.intake = await api("GET", `${base}/intake`); } catch (e) { S.error = e.message; }
    finally { S.checking = false; }
  }
  if (run.candidate_version_id) {
    [S.candidate, S.coa] = await Promise.all([api("GET", `${base}/candidate`), api("GET", `${base}/coa`)]);
  }
}

function schedulePoll() {
  clearTimeout(S.timer);
  if (!S.run || S.run.status !== "running") return;
  S.timer = setTimeout(async () => {
    const before = S.run.status;
    S.run = await api("GET", `/api/runs/${encodeURIComponent(S.run.run_id)}`);
    syncRunList();
    if (S.run.status !== before) {
      if (S.run.status === "awaiting_review") S.intake = null;
      await loadDetails();
      if (S.candidate && S.tab === "intake") S.tab = "candidate";
      S.runs = await api("GET", "/api/runs");
    }
    render();
    schedulePoll();
  }, 500);
}

// Review actions -----------------------------------------------------------------------

// Changes are sent one at a time, in order: an edit saved on blur always reaches the
// server before a Confirm click that caused the blur.
let queue = Promise.resolve();
function reviewChange(method, path, body) {
  S.pending += 1; S.error = ""; render();
  const runId = S.run.run_id;
  queue = queue.then(async () => {
    try {
      const view = await api(method, `/api/runs/${encodeURIComponent(runId)}${path}`, body);
      if (S.run?.run_id === runId) S.intake = view;
    } catch (e) {
      S.error = e.message;
    } finally {
      S.pending -= 1; render();
    }
  });
  return queue;
}

function field(name) { return S.intake.fields.find((f) => f.name === name); }

async function confirmAndNext(name) {
  const current = field(name);
  await reviewChange("PUT", `/fields/${name}/confirmed`, { confirmed: !current.confirmed });
  if (!current.confirmed && !S.error) {
    const order = S.intake.fields.map((f) => f.name);
    const start = order.indexOf(name);
    const next = [...order.slice(start + 1), ...order.slice(0, start)].find((n) => !field(n).confirmed);
    if (next) { S.selected = next; S.adding = false; render(); }
  }
}

async function commit() {
  S.error = "";
  try {
    S.run = await api("POST", `/api/runs/${encodeURIComponent(S.run.run_id)}/commit`);
    S.intake.committed = true;
    S.run.status = "running";
  } catch (e) { S.error = e.message; }
  render();
  schedulePoll();
}

async function decide(decision) {
  S.error = "";
  try {
    await api("POST", `/api/runs/${encodeURIComponent(S.run.run_id)}/decision`, { decision, note: S.note });
    S.coa = await api("GET", `/api/runs/${encodeURIComponent(S.run.run_id)}/coa`);
    S.runs = await api("GET", "/api/runs");
  } catch (e) { S.error = e.message; }
  render();
}

// Rendering ----------------------------------------------------------------------------

function render() {
  const hash = S.run ? `#${encodeURIComponent(S.run.run_id)}/${S.tab}` : "";
  if (location.hash !== hash) history.replaceState(null, "", hash || location.pathname);
  renderHeader();
  renderSteps();
  renderTabs();
  const view = $("#view");
  const focused = document.activeElement;
  const keep = focused && view.contains(focused) && focused.dataset.keep;
  if (!S.run) view.innerHTML = homeView();
  else if (S.tab === "intake") view.innerHTML = intakeView();
  else if (S.tab === "candidate") view.innerHTML = candidateView();
  else view.innerHTML = coaView();
  if (keep) view.querySelector(`[data-keep="${CSS.escape(keep)}"]`)?.focus();
}

function renderHeader() {
  const select = $("#run-select");
  select.innerHTML = `<option value="" ${S.run ? "" : "selected"}>${S.runs.length ? "Home · all briefs" : "No briefs uploaded yet"}</option>`
    + S.runs.map((r) => `<option value="${esc(r.run_id)}" ${r.run_id === S.run?.run_id ? "selected" : ""}>${esc(runName(r))} · ${esc(r.file_name)} · ${esc(STATUS_TEXT[r.status] || r.status || "")}</option>`).join("");
  select.disabled = !S.runs.length;
}

function renderSteps() {
  const strip = $("#run-strip");
  strip.hidden = !S.run;
  if (!S.run) return;
  $("#steps").innerHTML = S.run.steps.map((s, i) => `
    <li class="step-${s.state}"><span class="step-dot">${s.state === "done" ? "✓" : s.state === "error" ? "!" : i + 1}</span>${esc(s.name)}</li>`).join("");
  const status = S.run.status;
  const message = status === "running" || S.checking ? null
    : status === "awaiting_review" ? "Paused at stage: confirm the intake fields, then commit."
    : status === "error" ? `Error: ${S.run.error || "see the run log"}`
    : status === "blocked" ? `Blocked: ${S.run.error || "intake did not pass"}`
    : S.coa ? `COA ${S.coa.review_status === "pending" ? "awaiting your decision" : S.coa.review_status}`
    : status || "";
  if (message === null) $("#run-message").innerHTML = working(phaseText());
  else $("#run-message").textContent = message;
  const settled = S.coa && S.coa.review_status !== "pending";
  $("#run-message").className = status === "running" || S.checking ? "muted" : settled ? "cyan" : "";
}

function renderTabs() {
  const tabs = $("#tabs");
  tabs.hidden = !S.run;
  if (!S.run) return;
  const i = S.intake;
  const unconfirmed = i ? i.fields.filter((f) => !f.confirmed).length : 0;
  const blocking = i ? i.checks.blocking.length : 0;
  const intakeBadge = !i ? ["—", ""] : i.committed ? ["committed", ""]
    : blocking ? [plural(blocking, "blocking result"), "warn"]
    : unconfirmed ? [`${unconfirmed} to confirm`, "warn"] : ["ready", "pass"];
  const c = S.candidate;
  const candidateBadge = !c ? ["not generated", ""]
    : c.blocking.length ? [plural(c.blocking.length, "violation"), "warn"]
    : c.unresolved.length ? [`${c.unresolved.length} unresolved`, "warn"] : ["all pass", "pass"];
  const coaBadge = !S.coa ? ["not generated", ""]
    : S.coa.review_status === "pending" ? ["awaiting decision", "warn"] : [S.coa.review_status, "pass"];
  const items = [["intake", "Intake", intakeBadge], ["candidate", "Candidate report", candidateBadge], ["coa", "COA", coaBadge]];
  tabs.innerHTML = items.map(([id, label, [badge, kind]], n) => `
    <button class="tab" role="tab" type="button" data-tab="${id}" aria-selected="${S.tab === id}">
      <span class="tab-num">${n + 1}</span>${label}<span class="chip ${kind}">${esc(badge)}</span>
    </button>`).join("");
}

const runName = (r) => r.revision_label || r.label || r.run_id;
// Run ids start with their UTC start time: 20261209T052023Z-BriefA_R1.
const started = (r) => {
  const m = /^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})/.exec(r.run_id);
  return m ? `${m[1]}-${m[2]}-${m[3]} ${m[4]}:${m[5]}Z` : "";
};

function homeView() {
  const upload = `<div class="panel empty">
    <h2>Upload a mission brief</h2>
    <p>The model extracts its fields on the board, then you review and confirm them.</p>
    <button class="btn btn-primary" type="button" data-action="open-upload">Upload a brief</button>
  </div>`;
  if (!S.runs.length) return upload;
  const rows = S.runs.map((r) => `<tr>
      <td><strong>${esc(runName(r))}</strong><br><span class="muted">${esc(r.file_name)}</span></td>
      <td>${esc(r.mission_id)}</td>
      <td>${esc(STATUS_TEXT[r.status] || r.status || "")}</td>
      <td class="muted">${esc(started(r))}</td>
      <td class="row-actions">
        <button class="btn btn-small" type="button" data-action="open-run" data-run="${esc(r.run_id)}">Continue</button>
        <button class="btn btn-small" type="button" data-action="clear-run" data-run="${esc(r.run_id)}" ${r.status === "running" ? "disabled" : ""}>Clear</button>
      </td></tr>`).join("");
  return `<section class="view" style="gap:20px">${upload}
    <section class="view" style="gap:8px" aria-label="Briefs already loaded">
      <span class="label">Continue a brief already loaded</span>
      <section class="panel table-wrap"><table>
        <thead><tr><th class="label">Revision</th><th class="label">Mission</th><th class="label">Status</th><th class="label">Started</th><th></th></tr></thead>
        <tbody>${rows}</tbody></table></section>
      <p class="muted" style="font-size:13px">Clear removes a revision completely (its runs, reports, search index and knowledge graph records, including an approved COA), so the same brief can be uploaded again from scratch.</p>
      ${errorLine()}
    </section></section>`;
}

async function clearRun(id) {
  const run = S.runs.find((r) => r.run_id === id);
  if (!run) return;
  const runsOf = S.runs.filter((r) => r.run_id === id || (run.staging_graph && r.staging_graph === run.staging_graph));
  const text = run.staging_graph
    ? `Clear ${runName(run)}?\n\nThis deletes ${plural(runsOf.length, "run")} of this revision, their reports, the search index and every knowledge graph record of it, including an approved COA. Uploading the brief again starts from scratch.`
    : `Remove this run of ${runName(run)}? It never reached the knowledge graph.`;
  if (!window.confirm(text)) return;
  S.error = "";
  try {
    await api("DELETE", `/api/runs/${encodeURIComponent(id)}`);
  } catch (e) { S.error = e.message; }
  const current = S.run && runsOf.some((r) => r.run_id === S.run.run_id) ? null : S.run?.run_id ?? null;
  const error = S.error;
  await loadRuns(current);
  S.error = error; render();
}

// "Loading weights." -> ".." -> "..." while a phase lasts (one shared cycle, so a
// re-render does not restart it).
let dotCount = 1;
function working(text) {
  return `${esc(text)}<span class="dots" aria-hidden="true">${".".repeat(dotCount)}</span>`;
}
setInterval(() => {
  dotCount = dotCount % 3 + 1;
  document.querySelectorAll(".dots").forEach((d) => { d.textContent = ".".repeat(dotCount); });
}, 450);

function phaseText() {
  return S.checking ? "Making Intake Checks" : S.run?.phase || "Working";
}

function errorLine() {
  return S.error ? `<p class="error" role="alert">${esc(S.error)}</p>` : "";
}

// Intake -------------------------------------------------------------------------------

function intakeView() {
  if (!S.intake) {
    const text = S.run.status === "running" || S.checking ? working(phaseText())
      : esc(S.run.status === "error" && !S.run.has_review ? "The run stopped before extraction, so there is nothing to review. Fix the error above and upload the brief again."
        : S.run.has_review ? "Loading the review…"
        : "This brief revision was already committed by an earlier run, so there is nothing to review here.");
    return `<div class="panel empty"><h2>${text}</h2>${errorLine()}</div>`;
  }
  const i = S.intake;
  if (!S.selected || !field(S.selected)) S.selected = (i.fields.find((f) => !f.confirmed) || i.fields[0]).name;
  const confirmed = i.fields.filter((f) => f.confirmed).length;
  const gate = i.gate;
  const report = S.run.exports.includes("intake-report.md")
    ? `<a class="btn" href="/api/runs/${encodeURIComponent(S.run.run_id)}/exports/intake-report.md" download>Export intake report (.md)</a>`
    : "";
  const action = i.committed
    ? `<span class="cyan">Committed. Fields are read-only.</span>${report}`
    : gate.locked
      ? `<span class="amber">${esc(gate.reasons.join(" · "))}</span>
         <button class="btn" type="button" disabled>${ICON_LOCK}Commit and generate COA</button>`
      : `<span class="cyan">All fields confirmed · no blocking results</span>
         <button class="btn btn-primary" type="button" data-action="commit">Commit and generate COA</button>`;
  const required = i.fields.filter((f) => f.required);
  const optional = i.fields.filter((f) => !f.required);
  return `<div class="view">
    <div class="view-head">
      <div><h1>Review extracted fields</h1>
        <p>${confirmed} of ${i.fields.length} confirmed. Each value was copied from the brief; any edit must be confirmed again.</p></div>
      <div class="head-actions">${action}</div>
    </div>
    ${errorLine()}
    <div class="split">
      <section class="panel field-list" aria-label="Fields">
        <span class="label">Required</span>${required.map(fieldRow).join("")}
        <div class="group-optional"><span class="label">Optional</span>${optional.map(fieldRow).join("")}</div>
      </section>
      ${detailPane(field(S.selected))}
    </div>
    ${checksSection()}
  </div>`;
}

function fieldRow(f) {
  const live = f.entries.filter((e) => !e.removed);
  const preview = live.map((e) => e.value).join(" · ") || (f.required ? "No value" : "Not given");
  return `<button class="field-row" type="button" data-select="${esc(f.name)}" aria-current="${f.name === S.selected}">
    <span class="top"><span>${esc(f.label)}</span><span class="chip ${STATUS_CHIP[f.status] ?? ""}">${esc(f.status)}</span></span>
    <span class="preview">${esc(preview)}</span>
  </button>`;
}

function detailPane(f) {
  const locked = S.intake.committed;
  const entries = f.entries.map((e) => entryBlock(f, e, locked)).join("");
  const addBox = !locked && (S.adding || !f.entries.some((e) => !e.removed)) ? `
    <label class="entry"><span class="label">${f.entries.length ? "Add another value" : "Add a value"}</span>
      <textarea rows="2" data-add="${esc(f.name)}" data-keep="add-${esc(f.name)}" placeholder="Type the value, then click Add"></textarea>
      <span><button class="btn btn-small" type="button" data-action="add" data-field="${esc(f.name)}">Add</button></span>
    </label>` : "";
  const confirm = locked ? "" : `
    <div class="detail-actions">
      ${f.entries.some((e) => !e.removed) && !S.adding ? `<button class="btn" type="button" data-action="show-add">Add another value</button>` : ""}
      <button class="btn btn-primary" type="button" data-action="confirm" data-field="${esc(f.name)}">${f.confirmed ? "Unconfirm" : "Confirm and next"}</button>
    </div>`;
  return `<section class="panel detail" aria-label="${esc(f.label)}">
    <div class="detail-head">
      <div><h2>${esc(f.label)}</h2>
        <span class="muted" style="font-size:12px">METT-TC factor: ${esc(f.factor)} · <span class="mono">${esc(f.name)}</span>${f.required ? "" : " · optional"}</span></div>
      <span class="chip ${STATUS_CHIP[f.status] ?? ""}">${esc(f.status)}</span>
    </div>
    ${entries || `<p class="muted">The model found no statement for this field.${f.required ? " It is required: add a value or upload a corrected brief." : ""}</p>`}
    ${addBox}
    ${sourceBlock(f)}
    ${confirm}
    ${S.pending ? `<span class="busy">Re-running the intake check…</span>` : ""}
  </section>`;
}

function entryBlock(f, e, locked) {
  const origin = e.origin === "operator" ? "Entered by operator"
    : e.removed ? "Removed by operator" : e.edited ? "Edited from the extracted value" : `Extracted from paragraph ${e.paragraph}`;
  const actions = locked ? "" : `<span class="entry-actions">
      ${e.origin === "extracted" && (e.edited || e.removed) ? `<button class="link" type="button" data-action="revert" data-entry="${esc(e.id)}">Revert to extracted</button>` : ""}
      ${!e.removed ? `<button class="link" type="button" data-action="remove" data-entry="${esc(e.id)}">Remove</button>` : ""}
    </span>`;
  return `<div class="entry ${e.removed ? "removed" : ""}">
    <div class="entry-meta"><span class="label">${esc(origin)}</span>${actions}</div>
    <textarea rows="${f.name.endsWith("Time") || f.name.endsWith("Deadline") ? 1 : 3}" data-entry="${esc(e.id)}" data-keep="entry-${esc(e.id)}" ${locked || e.removed ? "disabled" : ""} aria-label="${esc(f.label)} value">${esc(e.value)}</textarea>
    ${e.edited ? `<span class="muted" style="font-size:12px">Extracted: “${esc(e.extracted)}”</span>` : ""}
    ${e.clarification && !e.removed ? `<p class="note">Needs clarification: ${esc(e.clarification)}. Enter an ISO date-time such as 2026-11-26T12:00:00Z.</p>` : ""}
  </div>`;
}

function sourceBlock(f) {
  const evidence = f.entries.filter((e) => !e.removed && e.evidence).map((e) => e.evidence);
  const paragraphs = new Set(f.entries.filter((e) => e.paragraph != null).map((e) => e.paragraph));
  const shown = S.fullBrief ? S.intake.passages : S.intake.passages.filter((p) => paragraphs.has(p.paragraph));
  const hit = (sentence) => evidence.some((ev) => ev.includes(sentence.trim()));
  const body = shown.length ? shown.map((p) => `
    <p><span class="pid">[${p.paragraph}]</span><span>${p.heading ? `<span class="heading">${esc(p.heading)}</span>` : ""}${p.sentences.map((s) => `<span class="${hit(s) ? "hit" : "sentence"}">${esc(s)}</span>`).join(" ")}</span></p>`).join("")
    : `<p class="muted">No source sentence: this value comes from the operator.</p>`;
  const where = paragraphs.size ? `paragraph ${[...paragraphs].join(", ")}` : "none";
  return `<div class="entry">
    <div class="entry-meta"><span class="label">Source · ${esc(where)}</span>
      <button class="link" type="button" data-action="toggle-brief">${S.fullBrief ? "Show cited paragraphs only" : "Show full brief"}</button></div>
    <div class="source">${body}</div>
  </div>`;
}

function checksSection() {
  const c = S.intake.checks;
  const cards = [];
  for (const r of c.results) {
    const block = r.outcome === "violation" || r.outcome === "error";
    const label = r.outcome === "pass" ? ["PASS", "cyan"] : block ? ["VIOLATION · BLOCKS COMMIT", "block"] : [r.outcome.toUpperCase(), "amber"];
    cards.push(checkCard(label, r.check, [r.explanation, r.detail].filter(Boolean).join(" — "), block));
  }
  for (const f of c.builder_findings) {
    cards.push(checkCard(f.blocking ? ["VIOLATION · BLOCKS COMMIT", "block"] : ["FINDING", "amber"],
      "Mission builder", f.message, f.blocking));
  }
  for (const x of c.clarifications) {
    cards.push(checkCard(["NEEDS CLARIFICATION", "amber"], field(x.field)?.label || x.field, `“${x.value}”: ${x.reason}`, false));
  }
  const uncited = S.intake.uncited.length
    ? `<p class="muted" style="font-size:12px">Not used by any field: ${S.intake.uncited.map((u) => `[${u.paragraph}] “${esc(u.sentence)}”`).join("; ")}</p>` : "";
  const rejected = S.intake.rejected.length
    ? `<p class="muted" style="font-size:12px">${plural(S.intake.rejected.length, "model entry")} rejected by verification: ${S.intake.rejected.map((r) => `${esc(r.field)} (${esc(r.reason)})`).join("; ")}</p>` : "";
  return `<section class="view" style="gap:10px" aria-label="Intake checks">
    <span class="label">Intake checks · re-run after every change</span>
    <div class="checks">${cards.join("")}</div>${uncited}${rejected}
  </section>`;
}

function checkCard([text, kind], name, explanation, blocking) {
  const style = kind === "block" ? `<span class="chip block" style="align-self:flex-start">${text}</span>` : `<span class="outcome ${kind}">${text}</span>`;
  return `<div class="panel check ${blocking ? "blocking" : ""}">${style}<span class="name">${esc(name)}</span><span class="explain">${esc(explanation)}</span></div>`;
}

// Candidate report ---------------------------------------------------------------------

function notGenerated(kind) {
  const s = S.run.status;
  if (s === "running") return `<div class="panel empty"><h2>${working(phaseText())}</h2></div>`;
  const text = s === "blocked" ? `No ${kind}: the run was blocked. ${S.run.error || ""}`
    : s === "error" ? `No ${kind}: the run failed. ${S.run.error || ""}`
    : s === "infeasible" ? `No ${kind}: the vehicle snapshot does not meet the mission's conditions.`
    : `Commit the intake review to generate the ${kind}.`;
  return `<div class="panel empty"><h2>${esc(text)}</h2></div>`;
}

function candidateView() {
  const c = S.candidate;
  if (!c) return notGenerated("candidate report");
  const findings = [...c.blocking.map((r) => [r, "VIOLATION", "The candidate failed this check and cannot be approved."]),
    ...c.unresolved.map((r) => [r, "NEEDS YOUR JUDGMENT", "This check could not be decided automatically. Decide it when you review the COA."])];
  const hasDetail = c.results.some((r) => r.detail);
  const summary = c.blocking.length ? "The candidate failed a check."
    : c.unresolved.length ? `The plan is valid. ${plural(c.unresolved.length, "check")} could not be decided automatically.`
    : "Every check passed.";
  return `<div class="view">
    <div class="view-head">
      <div><h1>Candidate report</h1><p>${esc(summary)}</p></div>
      <div class="head-actions">
        <a class="btn" href="/api/runs/${encodeURIComponent(S.run.run_id)}/exports/candidate-report.md" download>Export report (.md)</a>
        <button class="btn btn-primary" type="button" data-tab="coa">Review COA</button>
      </div>
    </div>
    ${findings.map(([r, kicker, why]) => `
      <section class="callout"><span class="amber">${ICON_ALERT}</span>
        <div><span class="kicker">${kicker}</span><h3>${esc(r.check)}</h3>
        <p class="muted">${esc(r.explanation)}</p><p class="muted" style="margin-top:6px">${why}</p></div>
      </section>`).join("")}
    <section class="panel table-wrap" aria-label="Check results"><table>
      <thead><tr><th class="label">Check</th><th class="label">Outcome</th><th class="label">Explanation</th>${hasDetail ? '<th class="label">Detail</th>' : ""}</tr></thead>
      <tbody>${c.results.map((r) => {
        const kind = r.outcome === "pass" ? "pass" : "warn";
        return `<tr class="${r.outcome === "pass" ? "" : "highlight"}"><td><strong>${esc(r.check)}</strong></td><td><span class="chip ${kind}">${esc(r.outcome)}</span></td><td>${esc(r.explanation)}</td>${hasDetail ? `<td class="muted">${esc(r.detail)}</td>` : ""}</tr>`;
      }).join("")}</tbody>
    </table></section>
    <section class="view" style="gap:8px" aria-label="Coverage limits">
      <span class="label">What these checks do not cover</span>
      <ul class="limits">${c.coverage_limits.map((l) => `<li>${esc(l)}</li>`).join("")}</ul>
      <p class="muted" style="font-size:12px">Checked ${esc(when(c.checked_at))} · coverage: ${esc(c.coverage)}</p>
    </section>
  </div>`;
}

// COA ----------------------------------------------------------------------------------

function coaView() {
  const coa = S.coa;
  if (!coa) return notGenerated("course of action");
  const c = S.candidate;
  const decided = coa.review_status !== "pending";
  const steps = coa.steps.map((s, n) => `
    <div class="tl-step"><div class="tl-rail"><span class="tl-num">${s.position}</span>${n < coa.steps.length - 1 ? '<span class="tl-line"></span>' : ""}</div>
      <div class="tl-body"><strong>${esc(s.action)}</strong><span class="muted">${esc(s.task)}</span></div></div>`).join("");
  const objectives = coa.objectives.map((o) => `${esc(o.area)}: ${esc(o.condition)}`).join("<br>") || "—";
  const unresolvedDeadline = c?.unresolved.some((r) => r.check === "Completion deadline");
  const deadlines = coa.deadlines.map((d) => esc(d.value)).join(", ") || "—";
  const warnings = (c?.unresolved || []).map((r) => `
    <button class="link amber" type="button" data-tab="candidate" style="display:flex;gap:10px;align-items:flex-start;line-height:1.5">
      ${ICON_ALERT}<span>Unresolved: ${esc(r.check)}. View the candidate report.</span></button>`).join("");
  const blocked = c?.blocking.length > 0;
  const panel = decided ? `
      <p class="cyan">Recorded: <strong>${esc(coa.decision?.decision || coa.review_status)}</strong> by ${esc(coa.decision?.decided_by || "operator")} at ${esc(when(coa.decision?.decided_at))}.</p>
      ${coa.decision?.note ? `<p class="muted">Note: ${esc(coa.decision.note)}</p>` : ""}
      <a class="btn" href="/api/runs/${encodeURIComponent(S.run.run_id)}/exports/coa.md" download>Export COA (.md)</a>`
    : `${warnings}
      <label>Note (saved with the decision)
        <textarea rows="4" id="note" data-keep="note" placeholder="Why approve or reject">${esc(S.note)}</textarea></label>
      <button class="btn btn-primary" type="button" data-action="approve" ${blocked ? "disabled" : ""}>Approve this COA</button>
      ${blocked ? `<p class="note">A failed check blocks approval.</p>` : ""}
      <button class="btn" type="button" data-action="reject">Reject</button>`;
  return `<div class="view">
    <div class="view-head">
      <div><h1>Course of action · ${esc(coa.mission_id)}</h1>
        <p>Candidate ${esc(coa.candidate_status)} · review <strong style="color:var(--text)">${esc(coa.review_status)}</strong></p></div>
    </div>
    ${errorLine()}
    <div class="split">
      <div style="flex:999 1 480px;min-width:0;display:flex;flex-direction:column;gap:20px">
        <section class="panel timeline" aria-label="Plan steps"><span class="label" style="margin-bottom:16px">Plan · ${plural(coa.steps.length, "step")}</span>${steps}</section>
        <section class="panel facts" aria-label="Mission details">
          <div><span class="label">Objectives</span><span>${objectives}</span></div>
          <div><span class="label">Vehicle</span><span>${esc(coa.vehicle || "—")}</span></div>
          <div><span class="label">Deadline</span><span class="${unresolvedDeadline ? "amber" : ""}">${deadlines}${unresolvedDeadline ? " (feasibility unresolved)" : ""}</span></div>
        </section>
      </div>
      <section class="panel decision" aria-label="Operator decision"><h2>Your decision</h2>${panel}</section>
    </div>
  </div>`;
}

// Events -------------------------------------------------------------------------------

document.addEventListener("click", async (event) => {
  const target = event.target.closest("[data-tab],[data-select],[data-action]");
  if (!target) return;
  if (target.dataset.tab) { S.tab = target.dataset.tab; S.error = ""; render(); return; }
  if (target.dataset.select) { S.selected = target.dataset.select; S.adding = false; render(); return; }
  const action = target.dataset.action;
  if (action === "open-upload") openUpload();
  else if (action === "home") { event.preventDefault(); selectRun(null); }
  else if (action === "open-run") selectRun(target.dataset.run);
  else if (action === "clear-run") clearRun(target.dataset.run);
  else if (action === "commit") commit();
  else if (action === "confirm") confirmAndNext(target.dataset.field);
  else if (action === "revert") reviewChange("POST", `/entries/${target.dataset.entry}/revert`);
  else if (action === "remove") reviewChange("DELETE", `/entries/${target.dataset.entry}`);
  else if (action === "toggle-brief") { S.fullBrief = !S.fullBrief; render(); }
  else if (action === "show-add") { S.adding = true; render(); $(`[data-add]`)?.focus(); }
  else if (action === "add") {
    const box = $(`[data-add="${CSS.escape(target.dataset.field)}"]`);
    if (!box.value.trim()) { S.error = "Type a value first."; render(); return; }
    S.adding = false;
    await reviewChange("POST", `/fields/${target.dataset.field}/entries`, { value: box.value });
  }
  else if (action === "approve") decide("approved");
  else if (action === "reject") decide("rejected");
});

// Edits are saved when the box loses focus, so the intake check re-runs once per edit.
document.addEventListener("change", (event) => {
  const box = event.target;
  if (box.matches("textarea[data-entry]")) {
    reviewChange("PATCH", `/entries/${box.dataset.entry}`, { value: box.value });
  }
});
document.addEventListener("input", (event) => {
  if (event.target.id === "note") S.note = event.target.value;
});

$("#run-select").addEventListener("change", (event) => selectRun(event.target.value || null));
$("#open-upload").addEventListener("click", openUpload);
$("#cancel-upload").addEventListener("click", () => $("#upload-dialog").close());

$("#upload-form").addEventListener("input", (event) => {
  const form = new FormData(event.currentTarget);
  const [brief, revision, label] = ["brief_id", "revision", "label"].map((k) => String(form.get(k) || "").trim());
  const used = label || (brief && revision ? `${brief}_R${revision}` : "");
  $("#label-preview").innerHTML = used
    ? `Revision label: <strong>${esc(used)}</strong>. It must match any "Document revision:" line in the brief.`
    : `Revision label: enter a Brief ID and Revision. It must match any "Document revision:" line in the brief.`;
});

function openUpload() {
  $("#upload-error").textContent = "";
  $("#upload-dialog").showModal();
}

$("#upload-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.target);
  if (!form.get("label")) form.delete("label");
  const submit = event.target.querySelector("[type=submit]");
  submit.disabled = true;
  try {
    const run = await api("POST", "/api/runs", form);
    $("#upload-dialog").close();
    event.target.reset();
    S.tab = "intake";
    await loadRuns(run.run_id);
  } catch (e) {
    $("#upload-error").textContent = e.message;
  } finally {
    submit.disabled = false;
  }
});

api("GET", "/api/health").then((h) => {
  $("#system").innerHTML = `<span><span class="dot"></span>Model: ${esc(h.model)} · prompt ${esc(h.prompt)}</span>`;
}).catch(() => {
  $("#system").innerHTML = `<span class="amber">Server unreachable</span>`;
});
loadRuns().catch((e) => { S.error = e.message; render(); });
