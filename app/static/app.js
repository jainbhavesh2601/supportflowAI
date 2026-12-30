"use strict";

const $ = (selector) => document.querySelector(selector);
let token = null;
let session = 0;
let selected = null;
let documentId = null;
let offset = 0;
let documentOffset = 0;
const limit = 10;

function message(text, error = false) {
  const target = $("#message");
  target.textContent = text;
  target.classList.toggle("error", error);
  target.hidden = !text;
}

async function api(path, options = {}) {
  const currentSession = session;
  const headers = new Headers(options.headers || {});
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (options.body && !(options.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const response = await fetch(`/api/v1${path}`, { ...options, headers, cache: "no-store" });
  const data = await response.json().catch(() => ({}));
  if (session !== currentSession) throw new Error("Session changed. Please try again.");
  if (!response.ok) {
    const detail = data.detail;
    const text = typeof detail === "string" ? detail : detail?.message || JSON.stringify(detail || "Request failed");
    throw new Error(`${text}${detail?.job_id ? ` (job ID: ${detail.job_id})` : ""} [${response.status}]`);
  }
  return data;
}

function run(action) {
  return async (event) => {
    event?.preventDefault();
    const submit = event?.submitter || (event?.currentTarget?.tagName === "BUTTON" ? event.currentTarget : null);
    if (submit) submit.disabled = true;
    message("");
    try { await action(event); } catch (error) { message(error.message || "Request failed", true); }
    finally { if (submit) submit.disabled = false; }
  };
}

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function resetWorkspace() {
  selected = null; documentId = null; offset = 0; documentOffset = 0;
  $("#ticket-list").replaceChildren(); $("#workflows").replaceChildren(); $("#analyses").replaceChildren();
  $("#document-list").replaceChildren(); $("#document-page-info").textContent = "";
  $("#document-status").replaceChildren(); $("#document-status").hidden = true;
  $("#refresh-document").hidden = true; $("#ticket-actions").hidden = true;
  $("#selected-title").textContent = "Select a ticket";
  $("#selected-description").textContent = "Choose a ticket to start a grounded workflow.";
  $("#filter").value = ""; $("#document-filter").value = ""; $("#ticket-form").reset(); $("#upload").reset();
}

$("#register").addEventListener("submit", run(async (event) => {
  const form = event.currentTarget;
  await api("/auth/register", { method: "POST", body: JSON.stringify(Object.fromEntries(new FormData(form))) });
  form.reset(); message("Organization created. Sign in to continue.");
}));

$("#login").addEventListener("submit", run(async (event) => {
  const form = event.currentTarget;
  const data = await api("/auth/login", { method: "POST", body: JSON.stringify(Object.fromEntries(new FormData(form))) });
  token = data.access_token; session += 1; form.reset(); resetWorkspace();
  $("#auth").hidden = true; $("#workspace").hidden = false; $("#logout").hidden = false;
  await loadTickets();
  await loadDocuments();
}));

$("#logout").addEventListener("click", async () => {
  const previousToken = token;
  token = null; session += 1; resetWorkspace();
  const currentSession = session;
  $("#workspace").hidden = true; $("#logout").hidden = true; $("#auth").hidden = false;
  message("Signing out from all sessions…");
  try {
    const response = await fetch("/api/v1/auth/logout", { method: "POST", headers: { Authorization: `Bearer ${previousToken}` }, cache: "no-store" });
    if (!response.ok) throw new Error();
    if (session === currentSession) message("Signed out from all sessions.");
  } catch {
    if (session === currentSession) message("Signed out locally, but server-side revocation failed. Sign in and try again.", true);
  }
});

async function loadTickets() {
  const query = new URLSearchParams({ limit, offset });
  if ($("#filter").value) query.set("status", $("#filter").value);
  const page = await api(`/tickets?${query}`);
  const list = $("#ticket-list"); list.replaceChildren();
  if (!page.items.length) list.append(el("p", "No tickets on this page."));
  for (const ticket of page.items) {
    const row = el("button", undefined, "ticket-row"); row.type = "button";
    row.classList.toggle("active", ticket.id === selected?.id);
    row.append(el("strong", ticket.title), el("span", ticket.status.replaceAll("_", " ")));
    row.addEventListener("click", run(async () => { await selectTicket(ticket); }));
    list.append(row);
  }
  $("#page-info").textContent = `${page.total ? page.offset + 1 : 0}–${page.offset + page.items.length} of ${page.total}`;
  $("#prev").disabled = offset === 0; $("#next").disabled = offset + limit >= page.total;
}

async function selectTicket(ticket) {
  selected = ticket;
  $("#selected-title").textContent = ticket.title;
  $("#selected-description").textContent = ticket.description;
  $("#ticket-status").value = ticket.status;
  $("#ticket-actions").hidden = false;
  $("#workflows").replaceChildren(); $("#analyses").replaceChildren();
  await loadAnalyses(ticket.id);
  await loadWorkflows(ticket.id);
  await loadTickets();
}

$("#ticket-form").addEventListener("submit", run(async (event) => {
  const form = event.currentTarget;
  const ticket = await api("/tickets", { method: "POST", body: JSON.stringify(Object.fromEntries(new FormData(form))) });
  form.reset(); offset = 0; $("#filter").value = "";
  await selectTicket(ticket);
  if (ticket.automatic_analysis_queue_status === "enqueued") message("Ticket created. Automatic analysis queued.");
  else if (ticket.automatic_analysis_queue_status) message("Ticket created, but automatic analysis queueing could not be confirmed. Check the analysis history.", true);
  else message("Ticket created.");
}));
$("#refresh-tickets").addEventListener("click", run(loadTickets));
$("#filter").addEventListener("change", run(async () => { offset = 0; await loadTickets(); }));
$("#prev").addEventListener("click", run(async () => { offset = Math.max(0, offset - limit); await loadTickets(); }));
$("#next").addEventListener("click", run(async () => { offset += limit; await loadTickets(); }));
$("#save-status").addEventListener("click", run(async () => {
  const ticket = await api(`/tickets/${selected.id}`, { method: "PATCH", body: JSON.stringify({ status: $("#ticket-status").value }) });
  await selectTicket(ticket); message("Ticket updated.");
}));

$("#upload").addEventListener("submit", run(async (event) => {
  const form = event.currentTarget;
  const doc = await api("/documents", { method: "POST", body: new FormData(form) });
  documentId = doc.id; form.reset(); renderDocument(doc); documentOffset = 0; $("#document-filter").value = "";
  $("#refresh-document").hidden = false; message("Document queued for ingestion.");
  await loadDocuments();
}));
function renderDocument(doc) {
  const target = $("#document-status"); target.hidden = false;
  target.textContent = `${doc.filename}: ${doc.status}${doc.error ? ` — ${doc.error}` : ""}`;
}
$("#refresh-document").addEventListener("click", run(async () => { renderDocument(await api(`/documents/${documentId}`)); await loadDocuments(); }));

async function loadDocuments() {
  const query = new URLSearchParams({ limit, offset: documentOffset });
  if ($("#document-filter").value) query.set("status", $("#document-filter").value);
  const page = await api(`/documents?${query}`);
  const list = $("#document-list"); list.replaceChildren();
  if (!page.items.length) list.append(el("p", "No documents on this page."));
  for (const doc of page.items) {
    const row = el("div", undefined, "ticket-row");
    row.append(el("strong", doc.filename), el("span", `${doc.status}${doc.error ? ` — ${doc.error}` : ""}`));
    list.append(row);
  }
  $("#document-page-info").textContent = `${page.total ? page.offset + 1 : 0}–${page.offset + page.items.length} of ${page.total}`;
  $("#document-prev").disabled = documentOffset === 0;
  $("#document-next").disabled = documentOffset + limit >= page.total;
}
$("#documents-refresh").addEventListener("click", run(loadDocuments));
$("#document-filter").addEventListener("change", run(async () => { documentOffset = 0; await loadDocuments(); }));
$("#document-prev").addEventListener("click", run(async () => { documentOffset = Math.max(0, documentOffset - limit); await loadDocuments(); }));
$("#document-next").addEventListener("click", run(async () => { documentOffset += limit; await loadDocuments(); }));

$("#start-analysis").addEventListener("click", run(async () => {
  const ticketId = selected.id;
  await api(`/tickets/${ticketId}/analyses`, { method: "POST" });
  await loadAnalyses(ticketId); message("Analysis queued. Refresh analyses to check progress.");
}));
$("#refresh-analyses").addEventListener("click", run(async () => loadAnalyses(selected.id)));

async function loadAnalyses(ticketId) {
  const analyses = await api(`/tickets/${ticketId}/analyses`);
  if (selected?.id !== ticketId) return;
  const target = $("#analyses"); target.replaceChildren();
  if (!analyses.length) target.append(el("p", "No analyses yet."));
  for (const analysis of analyses) {
    const card = el("article", undefined, "workflow");
    card.append(el("h4", `Analysis · ${analysis.status.replaceAll("_", " ")}`));
    if (analysis.summary) card.append(el("p", `Category: ${analysis.category}; priority: ${analysis.priority}; sentiment: ${analysis.sentiment}.\n${analysis.summary}`));
    if (analysis.error) card.append(el("p", `Error: ${analysis.error}`));
    target.append(card);
  }
}

$("#start-workflow").addEventListener("click", run(async () => {
  const ticketId = selected.id;
  await api(`/tickets/${ticketId}/workflows`, { method: "POST" });
  await loadWorkflows(ticketId); message("Draft queued. Refresh drafts to check progress.");
}));
$("#refresh-workflows").addEventListener("click", run(async () => loadWorkflows(selected.id)));

async function loadWorkflows(ticketId) {
  const workflows = await api(`/tickets/${ticketId}/workflows`);
  if (selected?.id !== ticketId) return;
  const target = $("#workflows"); target.replaceChildren();
  if (!workflows.length) target.append(el("p", "No drafts yet."));
  for (const workflow of workflows) {
    const card = el("article", undefined, "workflow");
    card.append(el("h4", `Draft · ${workflow.status.replaceAll("_", " ")}`));
    if (workflow.escalated) card.append(el("p", `Escalated: ${(workflow.escalation_reasons || []).join(", ")}. Administrator review required.`));
    if (workflow.analysis) card.append(el("p", `Category: ${workflow.analysis.category}; priority: ${workflow.analysis.priority}; sentiment: ${workflow.analysis.sentiment}.\n${workflow.analysis.summary || ""}`));
    if (workflow.error) card.append(el("p", `Error: ${workflow.error}`));
    if (workflow.generated_answer) card.append(el("p", workflow.generated_answer));
    if (workflow.reviewed_answer) card.append(el("p", `Reviewed answer: ${workflow.reviewed_answer}`));
    if (workflow.review_reason) card.append(el("p", `Review reason: ${workflow.review_reason}`));
    if (workflow.citations?.length) {
      card.append(el("h4", "Sources")); const sources = el("ul", undefined, "sources");
      for (const citation of workflow.citations) {
        const item = el("li", `${citation.filename}, page ${citation.page}, section ${citation.position}`);
        if (citation.excerpt) {
          const details = el("details"); details.append(el("summary", "Read source excerpt"), el("p", citation.excerpt)); item.append(details);
        }
        sources.append(item);
      }
      card.append(sources);
    }
    if (workflow.status === "awaiting_review") {
      const label = el("label", "Reviewed answer (optional if a draft exists)");
      const answer = el("textarea"); answer.value = workflow.generated_answer || ""; label.append(answer); card.append(label);
      const reasonLabel = el("label", "Reason (required to reject)"); const reason = el("input"); reason.maxLength = 2000; reasonLabel.append(reason); card.append(reasonLabel);
      const actions = el("div", undefined, "actions");
      for (const decision of ["approve", "reject"]) {
        const button = el("button", decision === "approve" ? "Approve draft" : "Reject draft", decision === "reject" ? "secondary" : "");
        button.type = "button";
        button.addEventListener("click", run(async () => {
          const body = { decision }; if (answer.value.trim() && decision === "approve") body.edited_answer = answer.value.trim();
          if (reason.value.trim()) body.reason = reason.value.trim();
          await api(`/tickets/${ticketId}/workflows/${workflow.id}/review`, { method: "POST", body: JSON.stringify(body) });
          await loadWorkflows(ticketId); message(`Draft ${decision === "approve" ? "approved" : "rejected"}. No customer message was sent.`);
        }));
        actions.append(button);
      }
      card.append(actions);
    }
    target.append(card);
  }
}
