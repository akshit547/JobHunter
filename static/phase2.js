/* JobPilot phase 2 UI: resume tailoring · application kits · email drafts & sending ·
   auto-apply settings · Gmail · Prep (interviews, DSA log, drives) · stats.
   Loaded after app.js and reuses its helpers ($, api, esc, modal, toast, fmtDate, daysUntil). */
"use strict";

const isReady = (a) => a.status === "saved" && !!a.kit;
const parseKit = (a) => { try { return JSON.parse(a.kit || "{}"); } catch { return {}; } };

/* ---------- resume tailoring ---------- */
async function openTailor(body) {
  toast("Tailoring your resume…");
  try {
    const r = await api("/api/resume/tailor", { method: "POST", body });
    showTailor(r);
  } catch (err) { toast(err.message); }
}

function diffHtml(diff) {
  return `<div class="diff">${diff.map((d) => `<div class="d${d.op === "+" ? "add" : d.op === "-" ? "del" : ""}">${d.op === " " ? "&nbsp;" : d.op} ${esc(d.line)}</div>`).join("")}</div>`;
}

function showTailor(r) {
  modal(`<h3>Tailored resume</h3><p class="muted">${esc(r.label)}</p>
    <ul class="reasons">${r.changes.map((c) => `<li>${esc(c)}</li>`).join("")}</ul>
    ${r.missing_skills.length ? `<p class="muted">Not added (not on your profile): ${r.missing_skills.map((s) => `<span class="tag miss">${esc(s)}</span>`).join(" ")} — learn them or add them in Profile <b>only if true</b>.</p>` : ""}
    ${r.rejected_rewrites && r.rejected_rewrites.length ? `<p class="muted">🛡️ ${r.rejected_rewrites.length} AI rewrite(s) rejected for adding facts you don't have.</p>` : ""}
    <details><summary>Before / after diff</summary>${diffHtml(r.diff)}</details>
    <div class="row"><a class="btn" href="/api/resume/versions/${r.id}/pdf" target="_blank" rel="noopener">Open PDF</a>
    <button class="ghost" value="close">Close</button></div>`);
}

/* ---------- applications: kits, drafts, replies ---------- */
function appExtraButtons(a) {
  const b = [];
  const kit = parseKit(a);
  if (a.status === "saved" && kit.channel === "portal") b.push(`<button class="ghost small" data-kit="${a.id}">🧾 Application kit</button>`);
  if (a.status === "saved") b.push(`<button class="ghost small" data-draft="${a.id}">✉️ Email draft</button>`);
  if (!a.resume_version_id) b.push(`<button class="ghost small" data-tailorapp="${a.id}">✨ Tailor</button>`);
  else b.push(`<a class="ghost small" href="/api/resume/versions/${a.resume_version_id}/pdf" target="_blank" rel="noopener">📄 Resume v${a.resume_version_id}</a>`);
  if (["applied", "oa", "interview"].includes(a.status) && !a.replied_at) b.push(`<button class="ghost small" data-replied="${a.id}">💬 Got a reply</button>`);
  if (a.replied_at) b.push(`<span class="tag have">replied ${fmtDate(a.replied_at)}</span>`);
  return b.join("");
}

function appExtraClick(e) {
  const d = e.target.dataset;
  if (d.kit) { openKit(Number(d.kit)); return true; }
  if (d.draft) { openDraftForApp(Number(d.draft)); return true; }
  if (d.tailorapp) { openTailor({ application_id: Number(d.tailorapp) }).then(loadApps); return true; }
  if (d.replied) { api(`/api/applications/${d.replied}/replied`, { method: "POST" }).then(() => { toast("Noted — counts toward your stats"); loadApps(); }); return true; }
  return false;
}

async function openKit(id) {
  const a = await api(`/api/applications/${id}`);
  const kit = parseKit(a);
  const rows = Object.entries(kit.answers || {}).map(([k, v]) => `<label>${esc(k)}</label>
    <div class="copyrow"><textarea readonly rows="${String(v).length > 70 ? 3 : 1}">${esc(v)}</textarea><button type="button" class="ghost small" data-copy>Copy</button></div>`).join("");
  modal(`<h3>Application kit</h3><p class="muted">${esc(a.title)} @ ${esc(a.company)}. Open the posting, upload the tailored PDF,
    paste these answers, press Submit on the site, then tap <b>Mark applied</b>.</p>
    <div class="row">${kit.apply_url ? `<a class="btn" href="${esc(kit.apply_url)}" target="_blank" rel="noopener noreferrer">Open posting ↗</a>` : ""}
    <a class="ghost" href="${esc(kit.resume_pdf)}" target="_blank" rel="noopener">📄 Tailored resume PDF</a></div>
    ${rows}
    <div class="row"><button class="primary" value="applied">Mark applied</button><button class="ghost" value="close">Close</button></div>`,
    async (v) => { if (v === "applied") { await api(`/api/applications/${id}`, { method: "PATCH", body: { status: "applied" } }); toast("Marked applied — follow-up in 7 days"); loadApps(); } });
}

document.addEventListener("click", (e) => {
  if (e.target.matches("[data-copy]")) {
    const t = e.target.previousElementSibling;
    navigator.clipboard.writeText(t.value).then(() => toast("Copied"), () => { t.select(); document.execCommand("copy"); toast("Copied"); });
  }
});

async function openDraftForApp(appId, kind = "application", contactId = null) {
  try {
    const existing = (await api("/api/drafts?status=draft")).drafts.find((d) => d.application_id === appId && d.kind === kind && (!contactId || d.contact_id === contactId));
    const d = existing || await api("/api/drafts", { method: "POST", body: { kind, application_id: appId, contact_id: contactId } });
    openDraft(d);
  } catch (err) { toast(err.message); }
}

async function openDraft(d) {
  const info = await api("/api/drafts");
  const mode = info.gmail ? "Sends from your Gmail (send-only access)." : "Gmail not connected — Send will save a .eml in data/outbox (NOT sent). Connect Gmail in Profile.";
  modal(`<h3>${d.kind === "referral" ? "Referral request" : "Application email"}</h3>
    <p class="muted">${esc(mode)} Sent today: ${info.sent_today}/${info.daily_cap}. The tailored resume PDF is attached automatically.</p>
    <label>To<input name="to_email" value="${esc(d.to_email)}" placeholder="recruiter@company.com"></label>
    <label>Subject<input name="subject" value="${esc(d.subject)}"></label>
    <label>Message<textarea name="body" style="min-height:240px">${esc(d.body)}</textarea></label>
    <div class="row"><button class="primary" value="send">Send</button><button class="ghost" value="save">Save draft</button>
    <button class="ghost" value="close">Close</button></div>`,
    async (v, f) => {
      if (v !== "send" && v !== "save") return;
      const body = Object.fromEntries(new FormData(f));
      try {
        await api(`/api/drafts/${d.id}`, { method: "PATCH", body });
        if (v === "send") {
          const r = await api(`/api/drafts/${d.id}/send`, { method: "POST" });
          toast(r.status === "sent" ? "Sent ✓" : "Saved to outbox (simulated — Gmail not connected)");
        } else toast("Draft saved");
      } catch (err) { toast(err.message); }
      if (typeof loadApps === "function") loadApps().catch(() => {});
    });
}

/* referrals: ask for a referral from a contact */
$("#contacts-list").addEventListener("click", async (e) => {
  const cid = Number(e.target.dataset.refer);
  if (!cid) return;
  const c = ($("#contacts-list")._data || []).find((x) => x.id === cid);
  const apps = (await api("/api/applications")).applications.filter((a) => !["offer", "rejected"].includes(a.status));
  if (!apps.length) return toast("Save a job first, then ask for a referral for it");
  const same = apps.filter((a) => c && c.company && a.company.toLowerCase().includes(c.company.toLowerCase()));
  modal(`<h3>Ask ${esc(c.name || "contact")} for a referral</h3><label>For which application?</label>
    <select name="app">${(same.length ? same : apps).concat(same.length ? apps.filter((a) => !same.includes(a)) : [])
      .map((a) => `<option value="${a.id}">${esc(a.title)} @ ${esc(a.company)}</option>`).join("")}</select>
    <div class="row"><button class="primary" value="go">Write draft</button><button class="ghost" value="close">Cancel</button></div>`,
    (v, f) => { if (v === "go") setTimeout(() => openDraftForApp(Number(f.app.value), "referral", cid), 50); });
});

/* ---------- stats ---------- */
$("#stats-btn").addEventListener("click", async () => {
  const p = $("#stats-panel");
  if (!p.hidden) { p.hidden = true; return; }
  const s = await api("/api/stats");
  const table = (rows) => rows.length ? `<table class="stats"><tr><th></th><th>Sent</th><th>Replies</th><th>Rate</th></tr>${rows.map((g) =>
    `<tr><td>${esc(g.name)}${g.small_sample ? ' <span class="muted">*</span>' : ""}</td><td>${g.sent}</td><td>${g.replies}</td>
    <td><div class="bar"><span style="width:${g.reply_rate}%"></span></div>${g.reply_rate}%</td></tr>`).join("")}</table>` : '<p class="muted">No data yet.</p>';
  const maxW = Math.max(1, ...s.weekly.map((w) => w.applied));
  p.innerHTML = `<h3>Stats</h3><p>${s.sent} sent · ${s.replies} replies · <b>${s.reply_rate}%</b> reply rate</p>
    <h4>By source</h4>${table(s.by_source)}<h4>Tailored vs base resume</h4>${table(s.by_resume)}
    <h4>Applications per week</h4><div class="weeks">${s.weekly.map((w) => `<div title="${w.week}: ${w.applied}"><span style="height:${(w.applied / maxW) * 100}%"></span></div>`).join("")}</div>
    <p class="muted">* fewer than 5 applications — don't read much into it yet. Mark replies with “Got a reply”.</p>`;
  p.hidden = false;
});

/* ---------- auto-apply settings + Gmail (Profile) ---------- */
async function loadAutoApplyCard() {
  const [s, g] = await Promise.all([api("/api/settings"), api("/api/gmail/status")]);
  $("#autoapply-card").innerHTML = `<h3>🚀 Auto-apply</h3>
    <p class="muted">Say “apply to my top 5 matches” in chat. For each job scoring at least the minimum, JobPilot tailors your
    resume and prepares the application. Employer portals get a ready-to-submit kit (you press Submit). Posts with a recruiter
    email get an email with your tailored resume attached.</p>
    <label class="tag" style="display:inline-flex;gap:6px;align-items:center;margin:6px 0"><input type="checkbox" id="auto-send" ${s.auto_send ? "checked" : ""}>
      Auto-send emails on command (skip per-email review)</label>
    <p class="muted">When on, emails go out as soon as you give the command — max ${s.daily_cap}/day, only to addresses from posts you shared or contacts you added.</p>
    <label class="muted">Minimum match score: <b id="ms-val">${s.min_score}</b></label>
    <input type="range" id="min-score" min="30" max="90" step="5" value="${s.min_score}" style="width:100%">
    <h3 style="margin-top:14px">Gmail</h3>
    ${g.connected ? `<p class="ok">Connected (send-only). <button class="ghost small" id="gmail-off">Disconnect</button></p>`
      : g.configured ? `<p class="muted">Not connected.</p><a class="btn" href="/api/gmail/connect">Connect Gmail (send-only)</a>`
      : `<p class="muted">Not set up: add GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET to .env (see README). Until then sends are simulated into data/outbox.</p>`}`;
  $("#auto-send").addEventListener("change", async (e) => {
    if (e.target.checked && !confirm("Emails will be sent without a final review when you give the apply command (max 10/day). Turn on?")) { e.target.checked = false; return; }
    await api("/api/settings", { method: "PUT", body: { auto_send: e.target.checked } }); toast(e.target.checked ? "Auto-send on" : "Auto-send off");
  });
  $("#min-score").addEventListener("input", (e) => { $("#ms-val").textContent = e.target.value; });
  $("#min-score").addEventListener("change", (e) => api("/api/settings", { method: "PUT", body: { min_score: Number(e.target.value) } }).then(() => toast("Saved")));
  const off = $("#gmail-off");
  if (off) off.addEventListener("click", async () => { await api("/api/gmail/disconnect", { method: "POST" }); loadAutoApplyCard(); });
}

/* ---------- Prep tab ---------- */
let prepPane = "interviews";
$("#prep-tabs").addEventListener("click", (e) => {
  const p = e.target.dataset.p; if (!p) return;
  prepPane = p;
  $$("#prep-tabs button").forEach((b) => b.classList.toggle("on", b.dataset.p === p));
  $$(".prep-pane").forEach((el) => { el.hidden = el.id !== "prep-" + p; });
  loadPrep();
});

async function loadPrep() {
  if (prepPane === "skills") return loadSkillGaps();
  const r = await api("/api/prep");
  if (prepPane === "interviews") renderInterviews(r);
  if (prepPane === "dsa") renderDsa(r.dsa);
  if (prepPane === "drives") renderDrives(r.drives);
}

function renderInterviews(r) {
  const topicList = (t) => `<ul class="reasons">${t.topics.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
    ${t.job_skills.length ? `<div class="tags">${t.job_skills.map((s) => `<span class="tag ${s.have ? "have" : "miss"}">${s.have ? "✓ " : ""}${esc(s.skill)}</span>`).join("")}</div>` : ""}
    <div class="attrib">Also prepare: ${t.general.map(esc).join(" · ")}</div>`;
  const cards = r.interviews.map((t) => `<div class="card"><div class="job-title">${esc(t.title)} @ ${esc(t.company)}</div>
    <div class="job-meta">${t.status === "oa" ? "Online test" : "Interview"} · ${esc(t.track.toUpperCase())} track</div>${topicList(t)}</div>`).join("");
  $("#prep-interviews").innerHTML = (cards || `<p class="muted">When an application reaches “Online test” or “Interview”, its prep list shows up here.</p>`)
    + `<div class="card"><h3>Syllabus by track</h3>${Object.entries(r.tracks).map(([k, v]) => `<details><summary>${esc(k.toUpperCase())}</summary><ul class="reasons">${v.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></details>`).join("")}</div>`;
}

function renderDsa(s) {
  api("/api/prep/dsa").then((r) => {
    const topics = Object.entries(s.by_topic).sort((a, b) => b[1] - a[1]);
    $("#prep-dsa").innerHTML = `<div class="card"><div class="statrow"><div><b>${s.total}</b><span>solved</span></div><div><b>🔥 ${s.streak}</b><span>day streak</span></div>
      <div><b>${s.last_7_days}</b><span>this week</span></div></div>
      <div class="tags">${topics.map(([t, n]) => `<span class="tag">${esc(t)} · ${n}</span>`).join("")}</div></div>
      <form class="card form" id="dsa-form"><h3>Log a problem</h3>
        <label>Problem<input name="title" required placeholder="Two Sum"></label>
        <div class="grid2"><label>Topic<input name="topic" list="dsa-topics" placeholder="Arrays"></label>
        <label>Difficulty<select name="difficulty"><option>easy</option><option selected>medium</option><option>hard</option></select></label></div>
        <div class="grid2"><label>Status<select name="status"><option>solved</option><option>revisit</option><option>attempted</option></select></label>
        <label>Link<input name="url" placeholder="https://leetcode.com/problems/…"></label></div>
        <label>Notes<input name="notes" placeholder="key idea"></label>
        <datalist id="dsa-topics">${["Arrays", "Strings", "Hashing", "Two pointers", "Sliding window", "Linked list", "Stack", "Queue", "Trees", "BST", "Heap", "Graphs", "DP", "Greedy", "Binary search", "Backtracking", "Bit manipulation", "Math"].map((t) => `<option>${t}</option>`).join("")}</datalist>
        <div class="row"><button class="primary">Add</button></div></form>
      <div class="list">${r.items.slice(0, 50).map((i) => `<div class="card"><div style="display:flex;justify-content:space-between"><div>
        <div class="job-title">${i.url ? `<a href="${esc(i.url)}" target="_blank" rel="noopener noreferrer">${esc(i.title)}</a>` : esc(i.title)}</div>
        <div class="job-meta">${esc(i.topic || "—")} · ${esc(i.difficulty)} · ${fmtDate(i.solved_on)}${i.notes ? " · " + esc(i.notes) : ""}</div></div>
        <span class="status ${i.status === "solved" ? "offer" : "interview"}">${esc(i.status)}</span></div>
        <button class="ghost small" data-dsadel="${i.id}">Delete</button></div>`).join("")}</div>`;
    $("#dsa-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      await api("/api/prep/dsa", { method: "POST", body: Object.fromEntries(new FormData(e.target)) }); toast("Logged"); loadPrep();
    });
  });
}

function renderDrives(list) {
  $("#prep-drives").innerHTML = `<button class="primary small" id="drive-add" style="margin-bottom:10px">＋ Add campus drive</button>
    ${list.length ? list.map((d) => `<div class="card"><div style="display:flex;justify-content:space-between;gap:8px"><div>
      <div class="job-title">${esc(d.company)}${d.role ? " — " + esc(d.role) : ""}</div>
      <div class="job-meta">${d.ctc ? esc(d.ctc) + " · " : ""}${d.drive_date ? "Drive " + fmtDate(d.drive_date) : ""}${d.register_by ? " · Register by " + fmtDate(d.register_by) : ""}</div></div>
      <span class="status">${esc(d.status)}</span></div>
      <div class="row"><span class="tag ${d.eligible === false ? "miss" : d.eligible ? "have" : ""}">${d.eligible === false ? "Not eligible" : d.eligible ? "Eligible" : "Check eligibility"}${d.eligibility_note && d.eligibility_note !== "eligible" ? ": " + esc(d.eligibility_note) : ""}</span>
      ${daysUntil(d.register_by) !== null && daysUntil(d.register_by) >= 0 && daysUntil(d.register_by) <= 3 ? `<span class="due">Registration closes in ${daysUntil(d.register_by)}d</span>` : ""}</div>
      ${d.notes ? `<div class="muted">${esc(d.notes)}</div>` : ""}
      <div class="row"><button class="ghost small" data-driveedit="${d.id}">Edit</button></div></div>`).join("")
      : '<p class="muted">Add drives announced by your placement cell; JobPilot checks CGPA/branch eligibility and reminds you before registration closes.</p>'}`;
  $("#prep-drives")._data = list;
}

function editDrive(d) {
  const v = d || { company: "", role: "", drive_date: "", register_by: "", ctc: "", min_cgpa: "", branches: "", status: "upcoming", notes: "" };
  const inp = (k, l, t = "text") => `<label>${l}<input type="${t}" name="${k}" value="${esc(v[k] ?? "")}"></label>`;
  modal(`<h3>${d ? "Edit" : "Add"} campus drive</h3>${inp("company", "Company")}${inp("role", "Role")}
    <div class="grid2">${inp("drive_date", "Drive date", "date")}${inp("register_by", "Register by", "date")}</div>
    <div class="grid2">${inp("ctc", "CTC / stipend")}${inp("min_cgpa", "Min CGPA")}</div>
    ${inp("branches", "Eligible branches (comma separated, blank = all)")}
    <label>Status<select name="status">${["upcoming", "registered", "appeared", "selected", "rejected", "skipped"].map((s) => `<option ${s === v.status ? "selected" : ""}>${s}</option>`).join("")}</select></label>
    <label>Notes<textarea name="notes">${esc(v.notes || "")}</textarea></label>
    <div class="row"><button class="primary" value="save">Save</button><button class="ghost" value="close">Cancel</button>${d ? '<button class="ghost danger" value="delete">Delete</button>' : ""}</div>`,
    async (val, f) => {
      try {
        if (val === "save") await api(d ? `/api/prep/drives/${d.id}` : "/api/prep/drives", { method: d ? "PATCH" : "POST", body: Object.fromEntries(new FormData(f)) });
        if (val === "delete") await api(`/api/prep/drives/${d.id}`, { method: "DELETE" });
      } catch (err) { toast(err.message); }
      loadPrep();
    });
}

document.addEventListener("click", async (e) => {
  const t = e.target;
  if (t.id === "drive-add") editDrive(null);
  if (t.dataset.driveedit) editDrive(($("#prep-drives")._data || []).find((d) => d.id === Number(t.dataset.driveedit)));
  if (t.dataset.dsadel) { await api(`/api/prep/dsa/${t.dataset.dsadel}`, { method: "DELETE" }); loadPrep(); }
});

/* drive reminders join the Home banner */
const _loadReminders = loadReminders;
loadReminders = async function () {
  await _loadReminders();
  try {
    const r = await api("/api/applications/reminders");
    if (r.drives && r.drives.length) {
      const el = $("#reminders");
      el.innerHTML += r.drives.map((d) => `<div>🏫 <b>Campus drive</b> — ${esc(d.company)} ${d.register_by ? "registration closes " + fmtDate(d.register_by) : "on " + fmtDate(d.drive_date)}</div>`).join("");
      el.hidden = false;
    }
  } catch { /* ignore */ }
};
