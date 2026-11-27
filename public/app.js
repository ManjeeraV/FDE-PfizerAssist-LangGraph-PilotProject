// Calls the FastAPI backend (same origin).
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const inr = (v) => (v == null ? "" : "INR " + Number(v).toLocaleString("en-IN", { maximumFractionDigits: 2 }));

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
    $("explanation").textContent = d.query_type === "reject" ? d.answer : (d.explanation || d.answer);
    $("next").textContent = d.next_action || "—";
    $("checksWrap").hidden = !table($("checks"), d.checks || []);
    $("rowsWrap").hidden = !table($("rows"), d.rows || []);
    $("trace").innerHTML = (d.trace || []).map((t) => `<li>${esc(t)}</li>`).join("");
    $("evidence").textContent = (d.evidence || []).map((e) => `${e.tool}(${JSON.stringify(e.args)})\n${JSON.stringify(e.result, null, 1).slice(0, 3000)}`).join("\n\n") || "No tool was called.";
    $("out").hidden = false;
    $("status").textContent = `${d.query_type} · ${d.model_calls} investigate call(s)`;
  } catch (err) {
    $("status").textContent = `Something went wrong: ${err.message}. Check /api/health and the logs.`;
  } finally { $("go").disabled = false; }
}

$("ask").addEventListener("submit", (e) => { e.preventDefault(); const q = $("q").value.trim(); if (q) ask(q); });
document.querySelectorAll(".chip").forEach((b) => b.addEventListener("click", () => { $("q").value = b.dataset.q; ask(b.dataset.q); }));
