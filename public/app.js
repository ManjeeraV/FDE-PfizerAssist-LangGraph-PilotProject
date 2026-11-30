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

async function ask(question) {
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
