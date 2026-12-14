// Calls the FastAPI backend (same origin).
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const inr = (v) => (v == null ? "" : "INR " + Number(v).toLocaleString("en-IN", { maximumFractionDigits: 2 }));

// Minimal, safe markdown: text is HTML-escaped first, then **bold**, headings, bullet/numbered lists and paragraphs.
function md(text) {
  const inline = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/`([^`]+)`/g, "<code>$1</code>");
  // the model sometimes packs "**Label:** value **Label:** value" on one line: put each label on its own line
  // (only on plain lines: a bullet / numbered line keeps its labels together)
  const src = String(text ?? "").split("\n")
    .map((l) => (/^\s*([-*•]|\d+[.)])\s/.test(l) ? l : l.replace(/\s+(\*\*[^*\n]{1,40}:\*\*)/g, "\n$1")))
    .join("\n");
  let html = "", list = null;
  const close = () => { if (list) { html += `</${list}>`; list = null; } };
  for (const raw of src.split(/\n/)) {
    const line = raw.trim();
    let m;
    if (!line) { close(); continue; }
    if ((m = line.match(/^#{1,4}\s+(.*)/))) { close(); html += `<h4>${inline(m[1])}</h4>`; }
    else if ((m = line.match(/^[-*•]\s+(.*)/))) { if (list !== "ul") { close(); html += "<ul>"; list = "ul"; } html += `<li>${inline(m[1])}</li>`; }
    else if ((m = line.match(/^\d+[.)]\s+(.*)/))) { if (list !== "ol") { close(); html += "<ol>"; list = "ol"; } html += `<li>${inline(m[1])}</li>`; }
    else { close(); html += `<p>${inline(line)}</p>`; }
  }
  close();
  return html;
}

// Workflow trace as a timeline: "4.2 investigate_claim trip 1: [...]" -> pill 4.2, name, tag TRIP 1, detail box
function traceStep(t) {
  const m = String(t).match(/^(\d+(?:\.\d+)?)?\s*([a-z_]+)(.*)$/i) || [null, "", String(t), ""];
  const num = m[1] || "•", name = m[2];
  let rest = (m[3] || "").trim(), tag = "";
  const trip = rest.match(/^trip\s+(\d+):?\s*/i);
  if (trip) { tag = "trip " + trip[1]; rest = rest.slice(trip[0].length); }
  rest = rest.replace(/^[:\-]\s*/, "").replace(/^>\s*/, "");
  if (name === "gate") { const g = rest.match(/^(\w+)\s*\((.*)\)$/); if (g) { tag = g[1]; rest = g[2]; } }
  else if (/^extract/.test(name)) tag = "model";
  else if (/tools$/.test(name)) tag = "tools";
  else if (/^policy_check/.test(name)) tag = "rules";
  else if (/^respond/.test(name)) tag = "end";
  else if (/^escalate/.test(name)) tag = "escalate";
  else if (name === "reject") tag = "reject";
  const cls = /tools$/.test(name) ? "tool" : /^respond/.test(name) ? "ok" : /^escalate/.test(name) ? "esc"
    : name === "reject" ? "rej" : num.startsWith("4") ? "clm" : num.startsWith("5") ? "stk" : "core";
  return `<li class="st ${cls}"><span class="no">${esc(num)}</span><div><div class="nm">${esc(name)}` +
    (tag ? ` <span class="tag">${esc(tag)}</span>` : "") + `</div>` + (rest ? `<div class="dt">${esc(rest)}</div>` : "") + `</div></li>`;
}

// One card per tool call: tool name, its arguments as chips, a one-line result summary and the JSON result
function evidenceCard(e, i) {
  const args = Object.entries(e.args || {}).filter(([, v]) => v !== null && v !== "")
    .map(([k, v]) => `<span class="arg"><b>${esc(k)}</b> ${esc(typeof v === "object" ? JSON.stringify(v) : v)}</span>`).join("");
  const r = e.result;
  const n = Array.isArray(r) ? r.length : r && typeof r === "object"
    ? (Object.values(r).find(Array.isArray) || []).length : null;
  const found = r && typeof r === "object" && "found" in r ? (r.found ? "found" : "not found") : null;
  const sum = [found, n ? `${n} row${n === 1 ? "" : "s"}` : null].filter(Boolean).join(" · ");
  const json = JSON.stringify(r, null, 2) || "";
  return `<div class="evc"><div class="evh"><span class="evn">${i + 1}</span><span class="evt">${esc(e.tool)}</span>${args}` +
    (sum ? `<span class="evs ${found === "not found" ? "bad" : ""}">${esc(sum)}</span>` : "") + `</div>` +
    `<pre class="evj">${esc(json.length > 4000 ? json.slice(0, 4000) + "\n… (truncated)" : json)}</pre></div>`;
}

function table(el, rows) {
  if (!rows.length) { el.innerHTML = ""; return false; }
  const cols = Object.keys(rows[0]);
  el.innerHTML = "<tr>" + cols.map((c) => `<th>${esc(c)}</th>`).join("") + "</tr>" +
    rows.map((r) => "<tr>" + cols.map((c) => `<td class="${c === "result" ? "r-" + esc(r[c]) : ""}">${esc(typeof r[c] === "object" ? JSON.stringify(r[c]) : r[c])}</td>`).join("") + "</tr>").join("");
  return true;
}

function closeDrill() {
  const d = document.getElementById("drill");
  if (d) d.hidden = true;
  document.querySelectorAll(".dash .sel").forEach((x) => x.classList.remove("sel"));
}

async function ask(question) {
  // while the workflow runs: minimize the widget panels, close the records panel and clear the old answer
  closeDrill();
  document.querySelectorAll(".wpanel").forEach((p) => setMin(p, true, false));
  $("out").hidden = true;
  $("status").textContent = "Running the workflow…";
  $("go").disabled = true;
  try {
    const res = await fetch("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question }) });
    const d = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(d.error || `Server returned ${res.status}`);
    const st = d.status || (d.query_type === "reject" ? "OUT OF SCOPE" : "");
    $("badge").textContent = st;
    $("badge").className = "badge b-" + st.replace(/\s/g, "");
    $("value").textContent = d.value_inr != null && d.query_type !== "reject" ? inr(d.value_inr) + " at PTS" : "";
    $("owner").textContent = d.escalate_to ? "→ " + d.escalate_to : "";
    $("codes").innerHTML = (d.reason_codes || []).map((c) => `<span>${esc(c)}</span>`).join("");
    $("explanation").innerHTML = md(d.query_type === "reject" ? d.answer : (d.explanation || d.answer));
    $("next").textContent = d.next_action || "—";
    showUsage(d.tokens);
    $("checksWrap").hidden = !table($("checks"), d.checks || []);
    $("rowsWrap").hidden = !table($("rows"), d.rows || []);
    $("trace").innerHTML = (d.trace || []).map(traceStep).join("");
    $("traceHead").textContent = `Workflow trace · ${(d.trace || []).length} steps`;
    const ev = d.evidence || [];
    $("evidence").innerHTML = ev.length ? ev.map(evidenceCard).join("") : `<p class="ev-none">No tool was called.</p>`;
    $("evidenceHead").textContent = `Tool evidence · ${ev.length} call${ev.length === 1 ? "" : "s"}`;
    $("out").hidden = false;
    $("status").textContent = `${d.query_type} · ${d.model_calls} investigate call(s)`;
  } catch (err) {
    $("status").textContent = `Something went wrong: ${err.message}. Check /api/health and the logs.`;
  } finally { $("go").disabled = false; }
}

$("ask").addEventListener("submit", (e) => { e.preventDefault(); const q = $("q").value.trim(); if (q) ask(q); });
// Clicking a sample only fills the box; the user reviews/edits it and clicks Ask to run
document.querySelectorAll(".chip").forEach((b) => b.addEventListener("click", () => {
  $("q").value = b.dataset.q;
  $("q").focus();
  document.querySelectorAll(".chip").forEach((c) => c.classList.toggle("picked", c === b));
}));

// Header pills: model + key status and data date from /api/health
fetch("/api/health").then((r) => r.json()).then((h) => {
  const ok = h.model_key_set;
  $("model").innerHTML = `<span class="dot ${ok ? "" : "off"}"></span>${esc(h.model)} · ${ok ? "online" : "key missing"}`;
  if (h.as_of) $("asof").textContent = "Data as of " + ((d) => `${+d[2]} ${"Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ")[+d[1] - 1]} ${d[0]}`)(h.as_of.split("-"));
}).catch(() => { $("model").innerHTML = `<span class="dot off"></span>API unreachable`; });

// ------------------------------------------------------------ dashboard widgets (read-only)
const lakh = (v) => "₹" + (v >= 1e7 ? (v / 1e7).toFixed(2) + " Cr" : (v / 1e5).toFixed(1) + " L");
let drillRows = [], drillName = "";

function tile(key, cls, label, value, sub) {
  return `<div class="k ${cls}" data-key="${esc(key)}" tabindex="0" role="button"><div class="l">${esc(label)}</div>` +
    `<div class="v">${esc(value)}</div><div class="s">${esc(sub)}</div></div>`;
}

async function loadDash() {
  try {
    const s = await (await fetch("/api/stats")).json();
    const colors = { expired: "red", "0-30": "or", "30-60": "am", "60-90": "yl", "90-365": "gr" };
    $("dashBatchSub").textContent = "batch master";
    $("dashBatches").innerHTML = s.batch_buckets.map((b) => tile("batches:" + b.key, colors[b.key], b.label, b.batches,
      (b.blocked ? "blocked · " : "") + `${b.with_stock} with stock` + (b.with_stock ? " · " + lakh(b.stock_value_inr) : ""))).join("");
    const c = s.claims;
    $("dashClaims").innerHTML =
      tile("pending", "bl", "Pending claims", c.pending, `${c.pending_overdue} open > ${c.settlement_days} days`) +
      tile("pending_value", "bl", "Pending amount", lakh(c.pending_inr), "claim value, or qty × PTS") +
      tile("pending_no_invoice", "am wide", "Pending without invoice no.", c.no_invoice, `${lakh(c.no_invoice_inr)} · need Area Manager approval (§5.4)`);
    const max = Math.max(...c.by_cnf.map((x) => x.pending), 1);
    $("dashCnf").innerHTML = `<div class="l">Pending by C&amp;F agent</div>` + c.by_cnf.map((x) =>
      `<div class="bar" data-key="pending_cnf:${esc(x.cnf_code)}" tabindex="0" role="button"><span class="n">${esc(x.cnf_code)}</span>` +
      `<span class="t"><i style="width:${(100 * x.pending / max).toFixed(0)}%"></i></span><span class="c">${x.pending} · ${lakh(x.pending_inr)}</span></div>`).join("");
    $("dash").hidden = false;
  } catch (e) { /* widgets are optional: the query box still works */ }
}

async function drill(key, el) {
  document.querySelectorAll(".dash .k, .dash .bar").forEach((x) => x.classList.toggle("sel", x === el));
  const r = await fetch("/api/stats/records?key=" + encodeURIComponent(key));
  const d = await r.json();
  if (!r.ok) { $("drillTitle").textContent = d.error || "Not found"; $("drillTable").innerHTML = ""; $("drill").hidden = false; return; }
  drillRows = d.rows; drillName = key.replace(/[^a-z0-9-]+/gi, "_");
  $("drillTitle").textContent = `${d.title} · ${d.rows.length} records`;
  const show = d.rows.slice(0, 200);
  if (!show.length) { $("drillTable").innerHTML = `<tr><td>No records.</td></tr>`; }
  else {
    const cols = Object.keys(show[0]);
    $("drillTable").innerHTML = "<tr>" + cols.map((c) => `<th>${esc(c)}</th>`).join("") + "</tr>" + show.map((row) => "<tr>" + cols.map((c) => {
      const v = row[c];
      if (c === "claim_no") return `<td><a href="#" class="ql" data-q="Review claim ${esc(v)}">${esc(v)}</a></td>`;
      if (c === "batch_no" && d.kind === "batch") return `<td><a href="#" class="ql" data-q="What is the expiry date of batch ${esc(v)}">${esc(v)}</a></td>`;
      const num = typeof v === "number";
      const red = (c === "days_open" && v > 30) || (c === "days_to_expiry" && v < 60);
      return `<td class="${num ? "r" : ""}${red ? " age" : ""}">${esc(num ? v.toLocaleString("en-IN") : v)}</td>`;
    }).join("") + "</tr>").join("");
  }
  $("drillFoot").textContent = `Showing ${show.length} of ${d.rows.length}` +
    (d.kind === "claim" ? " · click a claim no. to load it into the query box, then press Ask" : " · click a batch no. to load it into the query box, then press Ask");
  $("drill").hidden = false;
  setMin($("drill"), false, false);
  $("drill").scrollIntoView({ behavior: "smooth", block: "nearest" });
}

document.addEventListener("click", (e) => {
  const w = e.target.closest(".dash [data-key]");
  if (w) { drill(w.dataset.key, w); return; }
  const q = e.target.closest("a.ql");
  if (q) { e.preventDefault(); $("q").value = q.dataset.q; $("q").focus(); window.scrollTo({ top: 0, behavior: "smooth" }); }
});
document.addEventListener("keydown", (e) => {
  const w = e.target.closest && e.target.closest(".dash [data-key]");
  if (w && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); drill(w.dataset.key, w); }
});
$("drillClose").addEventListener("click", closeDrill);
$("drillCsv").addEventListener("click", () => {
  if (!drillRows.length) return;
  const cols = Object.keys(drillRows[0]);
  const cell = (v) => { const s = String(v ?? ""); return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
  const csv = [cols.join(","), ...drillRows.map((r) => cols.map((c) => cell(r[c])).join(","))].join("\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
  a.download = `pfizer_assist_${drillName}.csv`;
  a.click();
  URL.revokeObjectURL(a.href);
});
loadDash();

// Minimize / restore the Batch expiry and Claims widget panels (remembered in this browser)
function setMin(panel, min, remember = true) {
  panel.classList.toggle("min", min);
  const b = panel.querySelector(".wmin");
  b.textContent = min ? "+" : "–";
  b.title = min ? "Restore" : "Minimize";
  b.setAttribute("aria-expanded", String(!min));
  if (remember) { try { localStorage.setItem("pa-min-" + panel.id, min ? "1" : "0"); } catch (e) { /* private mode */ } }
}
document.querySelectorAll(".wpanel, .rpanel").forEach((p) => {
  let saved = null;
  try { saved = localStorage.getItem("pa-min-" + p.id); } catch (e) { /* ignore */ }
  if (saved === "1") setMin(p, true);
  p.querySelector(".wmin").addEventListener("click", (e) => { e.stopPropagation(); setMin(p, !p.classList.contains("min")); });
  p.querySelector("h2").addEventListener("dblclick", () => setMin(p, !p.classList.contains("min")));
});

// Token usage: this question (pills under the answer) and a running total for this browser tab (header)
const num = (n) => (n || 0).toLocaleString("en-IN");
const usd = (n) => "$" + (n || 0).toFixed(4);
function sessionTotals() { try { return JSON.parse(sessionStorage.getItem("paTokensUsd")) || { total: 0, cost: 0, q: 0 }; } catch { return { total: 0, cost: 0, q: 0 }; } }
function renderSession() {
  const t = sessionTotals();
  $("sessTok").innerHTML = `Session: ${num(t.total)} tokens · ${t.q} question${t.q === 1 ? "" : "s"} · ≈ ${usd(t.cost)}<a id="tokReset">reset</a>`;
  $("tokReset").onclick = () => { sessionStorage.removeItem("paTokensUsd"); renderSession(); };
}
function showUsage(u) {
  if (!u) { $("usage").innerHTML = ""; return; }
  const t = sessionTotals();
  sessionStorage.setItem("paTokensUsd", JSON.stringify({ total: t.total + u.total, cost: t.cost + (u.cost_usd || 0), q: t.q + 1 }));
  renderSession();
  const counts = {};
  (u.nodes || []).forEach((n) => { counts[n] = (counts[n] || 0) + 1; });
  const steps = Object.entries(counts).map(([n, c]) => esc(n) + (c > 1 ? ` ×${c}` : "")).join(" · ");
  $("usage").innerHTML = `<span>This question: <b>${num(u.total)} tokens</b></span><span>Input <b>${num(u.input)}</b></span>` +
    `<span>Output <b>${num(u.output)}</b></span><span>Model calls <b>${u.calls}</b></span><span>≈ <b>${usd(u.cost_usd)}</b></span>` +
    (steps ? `<span class="unote">Calls: ${steps} · gpt-4o-mini list price</span>` : `<span class="unote">No model call for this question.</span>`);
}
renderSession();
