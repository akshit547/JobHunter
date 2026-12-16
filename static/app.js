/* JobPilot front-end: vanilla JS, no build step.
   Sections: helpers · tabs · chat (Home) · share-to-JobPilot · applications · referrals · prep · profile · PWA */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const STATUSES = ["saved", "applied", "oa", "interview", "offer", "rejected"];
const STATUS_LABEL = { saved: "Saved", applied: "Applied", oa: "Online test", interview: "Interview", offer: "Offer", rejected: "Rejected" };

async function api(path, opts = {}) {
  const init = { ...opts, headers: { ...(opts.body && !(opts.body instanceof FormData) ? { "Content-Type": "application/json" } : {}), ...(opts.headers || {}) } };
  if (init.body && typeof init.body !== "string" && !(init.body instanceof FormData)) init.body = JSON.stringify(init.body);
  const r = await fetch(path, init);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || data.error || `HTTP ${r.status}`);
  return data;
}

function toast(msg) {
  const t = $("#toast"); t.textContent = msg; t.classList.add("show");
  clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove("show"), 2600);
}

function fmtDate(d) {
  if (!d) return "";
  const dt = new Date(d.length === 10 ? d + "T00:00:00" : d);
  return isNaN(dt) ? d : dt.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}
function daysUntil(d) {
  if (!d) return null;
  const t = new Date(d.slice(0, 10) + "T00:00:00"), now = new Date(); now.setHours(0, 0, 0, 0);
  return Math.round((t - now) / 86400000);
}

/* ---------- tabs ---------- */
function show(view) {
  $$(".view").forEach((v) => v.classList.toggle("active", v.id === "view-" + view));
  $$(".tabs button").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
  ({ apps: loadApps, refs: loadContacts, profile: loadProfile, prep: loadPrep, home: loadReminders }[view] || (() => {}))();
  history.replaceState(null, "", view === "home" ? "/" : "#" + view);
}
$$(".tabs button").forEach((b) => b.addEventListener("click", () => show(b.dataset.view)));

/* ---------- chat ---------- */
const chatEl = $("#chat");

function addMsg(role, html, wide = false) {
  const d = document.createElement("div");
  d.className = `msg ${role}${wide ? " wide" : ""}`;
  d.innerHTML = html;
  chatEl.appendChild(d);
  chatEl.scrollTop = chatEl.scrollHeight;
  return d;
}

function scoreColor(s) { return s >= 70 ? "var(--good)" : s >= 45 ? "var(--accent)" : "var(--warn)"; }

function jobCard(item) {
  const j = item.job || item, m = item.match;
  const dl = j.deadline ? `<span class="tag warn">Apply by ${fmtDate(j.deadline)}</span>` : "";
  const score = m ? `<div class="score" style="--p:${m.score};--c:${scoreColor(m.score)}" title="Match score"><b>${m.score}</b></div>` : "";
  const reasons = m && m.reasons.length ? `<ul class="reasons">${m.reasons.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>` : "";
  const have = m ? m.matched_skills.slice(0, 6).map((s) => `<span class="tag have">✓ ${esc(s)}</span>`).join("") : "";
  const miss = m ? m.missing_skills.slice(0, 6).map((s) => `<span class="tag miss">${esc(s)}</span>`).join("") : "";
  const also = (j.also_on || []).length ? ` · also on ${j.also_on.map(esc).join(", ")}` : "";
  return `<div class="job" data-id="${j.id}">
    <div class="job-head">${score}<div style="flex:1">
      <div class="job-title">${esc(j.title)}</div>
      <div class="job-meta">${esc(j.company)} · ${esc(j.location || "—")}${j.remote ? " · Remote" : ""}${j.salary ? " · " + esc(j.salary) : ""}</div>
    </div></div>
    ${reasons}
    <div class="tags">${dl}${have}${miss ? miss : ""}</div>
    ${m && m.missing_skills.length ? `<div class="attrib">Missing skills shown in red — learn or highlight related work.</div>` : ""}
    <div class="row">
      <button class="primary small" data-save="${j.id}">Save to tracker</button>
      <button class="ghost small" data-tailor="${j.id}">✨ Tailor resume</button>
      ${j.url ? `<a class="ghost small btn-link" href="${esc(j.url)}" target="_blank" rel="noopener noreferrer">Open posting ↗</a>` : ""}
    </div>
    <div class="attrib">${esc(j.attribution || j.source)}${also}${j.posted_at ? " · posted " + fmtDate(j.posted_at) : ""}</div>
  </div>`;
}

chatEl.addEventListener("click", async (e) => {
  const id = e.target.dataset.save;
  if (id) {
    try { await api("/api/applications", { method: "POST", body: { job_id: Number(id) } }); toast("Saved to Applications"); e.target.textContent = "Saved ✓"; e.target.disabled = true; }
    catch (err) { toast(err.message); }
  }
  if (e.target.dataset.tailor) return openTailor({ job_id: Number(e.target.dataset.tailor) });
  if (e.target.dataset.goto === "apps-ready") { appFilter = "ready"; return show("apps"); }
  const sv = e.target.dataset.sharesave;
  if (sv) saveShared(e.target);
});

function looksLikePost(t) {
  return t.length > 160 && /(hiring|apply|intern|opening|role|position|vacanc|job|join our|we're looking|we are looking)/i.test(t);
}

async function send(text) {
  text = text.trim();
  if (!text) return;
  addMsg("user", esc(text));
  if (looksLikePost(text)) return extractShared(text);
  const wait = addMsg("bot", '<span class="typing">Searching</span>');
  try {
    const r = await api("/api/chat", { method: "POST", body: { message: text } });
    wait.remove();
    renderBotReply(r);
  } catch (err) { wait.innerHTML = "⚠️ " + esc(err.message); }
}

function renderBotReply(r) {
  let html = `<div>${esc(r.reply)}</div>`;
  if (r.jobs && r.jobs.length) html += r.jobs.map(jobCard).join("");
  if (r.autoapply && r.autoapply.count) html += `<div class="row"><button class="primary small" data-goto="apps-ready">Review in Applications →</button></div>`;
  if (r.attribution && r.attribution.length) html += `<div class="attrib">${r.attribution.map((a) => `<a href="${esc(a.url)}" target="_blank" rel="noopener">${esc(a.text)}</a>`).join(" · ")}</div>`;
  addMsg("bot", html, !!(r.jobs && r.jobs.length));
}

$("#chat-form").addEventListener("submit", (e) => { e.preventDefault(); const i = $("#chat-input"); const t = i.value; i.value = ""; i.style.height = ""; send(t); });
$("#chat-input").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#chat-form").requestSubmit(); } });
$("#chat-input").addEventListener("input", (e) => { e.target.style.height = "auto"; e.target.style.height = Math.min(e.target.scrollHeight, 140) + "px"; });

$("#quick-chips").addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b) return;
  if (b.dataset.q) send(b.dataset.q);
  if (b.dataset.action === "share") openShare();
  if (b.dataset.action === "refresh") refreshJobs();
});
$("#share-btn").addEventListener("click", openShare);

async function refreshJobs() {
  const m = addMsg("bot", '<span class="typing">Fetching fresh jobs from all sources (cached sources are skipped)</span>');
  try {
    const r = await api("/api/jobs/refresh", { method: "POST" });
    const lines = r.sources.map((s) => `${s.status === "ok" ? "✅" : s.status === "cached" ? "💾" : s.status === "skipped" ? "⏭️" : "⚠️"} ${s.source}: ${s.message}`).join("\n");
    m.innerHTML = `<div>Done. ${r.kept} India-eligible intern/entry jobs stored (${r.new} new).</div><div class="attrib" style="white-space:pre-wrap">${esc(lines)}</div>`;
  } catch (err) { m.innerHTML = "⚠️ " + esc(err.message); }
}

async function loadChatHistory() {
  try {
    const h = await api("/api/chat/history");
    if (!h.messages.length) {
      addMsg("bot", "Hi! I'm JobPilot ✈️\nTell me what you're looking for — e.g. “backend internships in Pune”, “remote React roles”, or paste a hiring post you saw anywhere and I'll pull out the role, company, contact and deadline.\n\nTip: upload your resume in Profile so I can score matches.");
      return;
    }
    for (const m of h.messages) {
      if (m.role === "user") addMsg("user", esc(m.content));
      else renderBotReply({ reply: m.content, jobs: (m.payload && m.payload.jobs) || [] });
    }
  } catch { /* offline */ }
}

async function loadReminders() {
  try {
    const r = await api("/api/applications/reminders");
    const el = $("#reminders");
    const items = [
      ...r.deadlines.map((a) => `<div>⏰ <b>${daysUntil(a.deadline) < 0 ? "Deadline passed" : "Deadline " + fmtDate(a.deadline)}</b> — ${esc(a.title)} @ ${esc(a.company)}</div>`),
      ...r.follow_ups.map((a) => `<div>📨 <b>Follow up</b> — ${esc(a.title)} @ ${esc(a.company)} (applied ${fmtDate(a.applied_at)})</div>`),
    ];
    el.hidden = !items.length;
    el.innerHTML = items.join("");
  } catch { /* ignore */ }
}

/* ---------- share to JobPilot ---------- */
function openShare(prefill = "") {
  modal(`<h3>Share a hiring post</h3>
    <p class="muted">Paste text from LinkedIn, X, WhatsApp, email or a careers page. JobPilot never scrapes those sites — it only reads what you paste.</p>
    <textarea name="text" id="share-text" style="min-height:180px" placeholder="We're hiring SDE interns…">${esc(prefill)}</textarea>
    <div class="row"><button class="primary" value="go">Extract details</button><button value="cancel" class="ghost">Cancel</button></div>`,
    (v, f) => { if (v === "go" && f.text.value.trim()) { addMsg("user", esc(f.text.value.trim())); extractShared(f.text.value.trim()); } });
}

async function extractShared(text) {
  const m = addMsg("bot", '<span class="typing">Reading the post</span>');
  try {
    const r = await api("/api/share/extract", { method: "POST", body: { text } });
    m.classList.add("wide");
    m.innerHTML = shareCard(r);
    m._extracted = r;
    chatEl.scrollTop = chatEl.scrollHeight;
  } catch (err) { m.innerHTML = "⚠️ " + esc(err.message); }
}

function shareCard(x) {
  const f = (k, label, type = "text") => `<label>${label}<input name="${k}" type="${type}" value="${esc(x[k] || "")}"></label>`;
  const c = x.contact || {};
  return `<div><b>Here's what I found</b> <span class="muted">(${esc(x.method)}) — check and edit before saving.</span></div>
  <form class="form share-form">
    <div class="grid2">${f("role", "Role")}${f("company", "Company")}</div>
    <div class="grid2">${f("location", "Location")}${f("deadline", "Deadline", "date")}</div>
    ${f("apply_url", "Apply link")}
    <div class="grid2"><label>Contact name<input name="contact_name" value="${esc(c.name || "")}"></label>
    <label>Contact email<input name="contact_email" value="${esc(c.email || "")}"></label></div>
    <div class="grid2"><label>Contact phone<input name="contact_phone" value="${esc(c.phone || "")}"></label>
    <label>Contact profile<input name="contact_url" value="${esc(c.profile_url || "")}"></label></div>
    ${x.match ? `<div class="tags" style="margin-top:10px"><span class="tag">Match ${x.match.score}</span>${x.match.missing_skills.map((s) => `<span class="tag miss">${esc(s)}</span>`).join("")}</div>` : ""}
    ${x.warnings && x.warnings.length ? `<div class="attrib">${x.warnings.map(esc).join("<br>")}</div>` : ""}
    <div class="row"><button type="button" class="primary small" data-sharesave="1">Save to tracker${(c.name || c.email) ? " + referrals" : ""}</button></div>
  </form>`;
}

async function saveShared(btn) {
  const msg = btn.closest(".msg"), form = btn.closest("form"), x = msg._extracted || {};
  const data = Object.fromEntries(new FormData(form));
  const body = { role: data.role, company: data.company, location: data.location, deadline: data.deadline, apply_url: data.apply_url,
    contact: { name: data.contact_name, email: data.contact_email, phone: data.contact_phone, profile_url: data.contact_url },
    text: x.text || "", skills: x.skills || [] };
  try {
    const r = await api("/api/share/save", { method: "POST", body });
    btn.textContent = "Saved ✓"; btn.disabled = true;
    toast(r.contact_id ? "Saved to Applications and Referrals" : "Saved to Applications");
    loadReminders();
  } catch (err) { toast(err.message); }
}

/* ---------- modal helper ---------- */
function modal(html, onClose) {
  const d = $("#modal"), body = $("#modal-body");
  body.innerHTML = html;
  d.showModal();
  d.onclose = () => onClose && onClose(d.returnValue, body);
}

/* ---------- applications ---------- */
let appFilter = "all";
function renderStatusFilter(counts) {
  const all = Object.values(counts).reduce((a, b) => a + b, 0);
  $("#status-filter").innerHTML = [["all", `All ${all}`], ["ready", `🚀 Ready ${counts.ready || 0}`], ...STATUSES.map((s) => [s, `${STATUS_LABEL[s]} ${counts[s] || 0}`])]
    .map(([k, l]) => `<button data-f="${k}" class="${appFilter === k ? "on" : ""}">${l}</button>`).join("");
}
$("#status-filter").addEventListener("click", (e) => { const f = e.target.dataset.f; if (f) { appFilter = f; loadApps(); } });

async function loadApps() {
  const r = await api("/api/applications");
  r.counts.ready = r.applications.filter(isReady).length;
  renderStatusFilter(r.counts);
  const list = r.applications.filter((a) => appFilter === "all" || (appFilter === "ready" ? isReady(a) : a.status === appFilter));
  $("#apps-list").innerHTML = list.length ? list.map(appCard).join("") : `<p class="muted">Nothing here yet. Save jobs from the Home chat or paste a hiring post.</p>`;
}

function appCard(a) {
  const dd = daysUntil(a.deadline), fu = daysUntil(a.follow_up_at);
  const dl = a.deadline ? `<span class="${dd < 0 ? "overdue" : dd <= 3 ? "due" : "muted"}">Deadline ${fmtDate(a.deadline)}${dd >= 0 && dd <= 3 ? ` (${dd}d)` : ""}</span>` : "";
  const fol = a.follow_up_at && a.status === "applied" ? `<span class="${fu <= 0 ? "due" : "muted"}">Follow up ${fu <= 0 ? "now" : fmtDate(a.follow_up_at)}</span>` : "";
  return `<div class="card" data-id="${a.id}">
    <div style="display:flex;justify-content:space-between;gap:8px"><div><div class="job-title">${esc(a.title)}</div>
    <div class="job-meta">${esc(a.company)}${a.source ? " · " + esc(a.source) : ""}</div></div>
    <span class="status ${a.status}">${STATUS_LABEL[a.status] || a.status}</span></div>
    <div class="row">${dl} ${fol}</div>
    ${a.notes ? `<div class="muted" style="margin-top:6px">${esc(a.notes)}</div>` : ""}
    <div class="row">
      <select data-status="${a.id}" aria-label="Status">${STATUSES.map((s) => `<option value="${s}" ${s === a.status ? "selected" : ""}>${STATUS_LABEL[s]}</option>`).join("")}</select>
      <button class="ghost small" data-edit="${a.id}">Edit</button>
      ${a.status === "applied" && fu !== null && fu <= 0 ? `<button class="ghost small" data-followed="${a.id}">Followed up ✓</button>` : ""}
      ${appExtraButtons(a)}
      ${a.url ? `<a class="ghost small btn-link" href="${esc(a.url)}" target="_blank" rel="noopener noreferrer">Open ↗</a>` : ""}
    </div></div>`;
}

$("#apps-list").addEventListener("change", async (e) => {
  const id = e.target.dataset.status;
  if (id) { await api(`/api/applications/${id}`, { method: "PATCH", body: { status: e.target.value } }); toast("Status updated"); loadApps(); }
});
$("#apps-list").addEventListener("click", async (e) => {
  if (appExtraClick(e)) return;
  if (e.target.dataset.edit) editApp(Number(e.target.dataset.edit));
  if (e.target.dataset.followed) { await api(`/api/applications/${e.target.dataset.followed}/followed-up`, { method: "POST" }); toast("Next follow-up in 7 days"); loadApps(); }
});
$("#add-app").addEventListener("click", () => editApp(null));

async function editApp(id) {
  const a = id ? (await api(`/api/applications/${id}`)) : { title: "", company: "", url: "", status: "saved", deadline: "", notes: "", follow_up_at: "" };
  modal(`<h3>${id ? "Edit" : "Add"} application</h3>
    <label>Role<input name="title" required value="${esc(a.title)}"></label>
    <label>Company<input name="company" required value="${esc(a.company)}"></label>
    <label>Link<input name="url" value="${esc(a.url)}"></label>
    <div class="grid2"><label>Deadline<input type="date" name="deadline" value="${esc((a.deadline || "").slice(0, 10))}"></label>
    <label>Follow-up date<input type="date" name="follow_up_at" value="${esc((a.follow_up_at || "").slice(0, 10))}"></label></div>
    <label>Status<select name="status">${STATUSES.map((s) => `<option value="${s}" ${s === a.status ? "selected" : ""}>${STATUS_LABEL[s]}</option>`).join("")}</select></label>
    <label>Notes<textarea name="notes">${esc(a.notes)}</textarea></label>
    ${a.events ? `<div class="attrib">${a.events.map((ev) => `${fmtDate(ev.at)} · ${esc(ev.kind)} ${esc(ev.detail)}`).join("<br>")}</div>` : ""}
    <div class="row"><button class="primary" value="save">Save</button><button class="ghost" value="cancel">Cancel</button>${id ? '<button class="ghost danger" value="delete">Delete</button>' : ""}</div>`,
    async (v, f) => {
      const body = Object.fromEntries(new FormData(f));
      try {
        if (v === "save" && body.title && body.company) {
          await api(id ? `/api/applications/${id}` : "/api/applications", { method: id ? "PATCH" : "POST", body });
          toast("Saved");
        } else if (v === "delete" && confirm("Delete this application?")) {
          await api(`/api/applications/${id}`, { method: "DELETE" }); toast("Deleted");
        }
      } catch (err) { toast(err.message); }
      loadApps();
    });
}

/* ---------- referrals ---------- */
const CSTAT = { to_contact: "To contact", asked: "Asked", referred: "Referred", declined: "No response" };
async function loadContacts() {
  const r = await api("/api/contacts");
  $("#contacts-list").innerHTML = r.contacts.length ? r.contacts.map((c) => `<div class="card">
    <div style="display:flex;justify-content:space-between;gap:8px"><div><div class="job-title">${esc(c.name || c.email || "Unnamed")}</div>
    <div class="job-meta">${esc(c.role)}${c.role && c.company ? " · " : ""}${esc(c.company)}</div></div>
    <span class="status">${CSTAT[c.status] || c.status}</span></div>
    <div class="row muted">${c.email ? `<a href="mailto:${esc(c.email)}">${esc(c.email)}</a>` : ""} ${c.phone ? esc(c.phone) : ""}
      ${c.profile_url ? `<a href="${esc(c.profile_url)}" target="_blank" rel="noopener noreferrer">profile ↗</a>` : ""}</div>
    ${c.notes ? `<div class="muted">${esc(c.notes)}</div>` : ""}
    <div class="row"><select data-cstatus="${c.id}">${Object.entries(CSTAT).map(([k, l]) => `<option value="${k}" ${k === c.status ? "selected" : ""}>${l}</option>`).join("")}</select>
    <button class="ghost small" data-cedit="${c.id}">Edit</button><button class="ghost small" data-refer="${c.id}">🤝 Ask for referral</button></div></div>`).join("")
    : `<p class="muted">No contacts yet.</p>`;
  $("#contacts-list")._data = r.contacts;
}
$("#contacts-list").addEventListener("change", async (e) => {
  const id = e.target.dataset.cstatus;
  if (id) { await api(`/api/contacts/${id}`, { method: "PATCH", body: { status: e.target.value } }); toast("Updated"); }
});
$("#contacts-list").addEventListener("click", (e) => {
  const id = e.target.dataset.cedit;
  if (id) editContact(($("#contacts-list")._data || []).find((c) => c.id === Number(id)));
});
$("#add-contact").addEventListener("click", () => editContact(null));
function editContact(c) {
  const v = c || { name: "", company: "", role: "", email: "", phone: "", profile_url: "", notes: "" };
  const inp = (k, l) => `<label>${l}<input name="${k}" value="${esc(v[k])}"></label>`;
  modal(`<h3>${c ? "Edit" : "Add"} contact</h3>${inp("name", "Name")}<div class="grid2">${inp("company", "Company")}${inp("role", "Their role")}</div>
    <div class="grid2">${inp("email", "Email")}${inp("phone", "Phone")}</div>${inp("profile_url", "Profile link")}
    <label>Notes<textarea name="notes">${esc(v.notes)}</textarea></label>
    <div class="row"><button class="primary" value="save">Save</button><button class="ghost" value="cancel">Cancel</button>${c ? '<button class="ghost danger" value="delete">Delete</button>' : ""}</div>`,
    async (val, f) => {
      const body = Object.fromEntries(new FormData(f));
      if (val === "save") await api(c ? `/api/contacts/${c.id}` : "/api/contacts", { method: c ? "PATCH" : "POST", body });
      if (val === "delete" && confirm("Delete contact?")) await api(`/api/contacts/${c.id}`, { method: "DELETE" });
      loadContacts();
    });
}

/* ---------- prep ---------- */
async function loadSkillGaps() {
  try {
    const r = await api("/api/jobs/skill-gaps");
    $("#prep-skills").innerHTML = `<h3>Skills to learn next</h3><p class="muted">Most-requested skills you don't list yet, across your top-matching stored jobs.</p>
      <div class="tags">${r.gaps.map((g) => `<span class="tag miss">${esc(g.skill)} · ${g.count}</span>`).join("") || '<span class="muted">Refresh jobs and upload your resume first.</span>'}</div>`;
  } catch { $("#prep-skills").innerHTML = ""; }
}

/* ---------- profile ---------- */
let profile = null;
async function loadProfile() {
  profile = await api("/api/profile");
  $("#resume-status").textContent = profile._resume_loaded ? `Resume loaded (${profile._resume_file || "resume.pdf"}). Upload again to merge new details — your edits are kept.` : "No resume uploaded yet.";
  const p = profile, e = p.education || {}, pr = p.preferences || {};
  const inp = (n, l, v) => `<label>${l}<input name="${n}" value="${esc(v || "")}"></label>`;
  const area = (n, l, v, hint = "one per line") => `<label>${l} <span class="muted">(${hint})</span><textarea name="${n}">${esc((v || []).join("\n"))}</textarea></label>`;
  $("#profile-form").innerHTML = `<h3>Your details</h3>
    ${inp("name", "Name", p.name)}<div class="grid2">${inp("email", "Email", p.email)}${inp("phone", "Phone", p.phone)}</div>
    ${inp("headline", "Headline", p.headline)}
    <div class="grid2">${inp("edu.college", "College", e.college)}${inp("edu.degree", "Degree", e.degree)}</div>
    <div class="grid2">${inp("edu.branch", "Branch", e.branch)}${inp("edu.grad_year", "Graduation year", e.grad_year)}</div>
    ${inp("edu.cgpa", "CGPA", e.cgpa)}
    <label>Skills <span class="muted">(comma separated)</span><textarea name="skills">${esc((p.skills || []).join(", "))}</textarea></label>
    ${area("projects", "Projects", p.projects)}${area("experience", "Experience", p.experience)}
    ${area("certifications", "Certifications", p.certifications)}${area("achievements", "Achievements", p.achievements)}
    ${area("links", "Links", p.links)}
    <h3 style="margin-top:16px">Preferences</h3>
    <label>Target roles <span class="muted">(comma separated)</span><input name="pref.roles" value="${esc((pr.roles || []).join(", "))}"></label>
    <label>Preferred locations <span class="muted">(comma separated)</span><input name="pref.locations" value="${esc((pr.locations || []).join(", "))}"></label>
    <label>Looking for</label><div class="chips">${["internship", "fresher"].map((t) => `<label class="tag"><input type="checkbox" name="pref.job_types" value="${t}" ${(pr.job_types || []).includes(t) ? "checked" : ""} style="width:auto"> ${t}</label>`).join("")}
    <label class="tag"><input type="checkbox" name="pref.remote_ok" ${pr.remote_ok ? "checked" : ""} style="width:auto"> remote OK</label></div>
    <div class="row"><button class="primary">Save profile</button></div>`;
  loadSources();
  loadAutoApplyCard();
}

$("#profile-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target), g = (k) => (fd.get(k) || "").toString().trim();
  const lines = (k) => g(k).split("\n").map((s) => s.trim()).filter(Boolean);
  const csv = (k) => g(k).split(",").map((s) => s.trim()).filter(Boolean);
  const body = { ...profile, name: g("name"), email: g("email"), phone: g("phone"), headline: g("headline"),
    education: { ...(profile.education || {}), college: g("edu.college"), degree: g("edu.degree"), branch: g("edu.branch"), grad_year: g("edu.grad_year"), cgpa: g("edu.cgpa") },
    skills: csv("skills"), projects: lines("projects"), experience: lines("experience"), certifications: lines("certifications"),
    achievements: lines("achievements"), links: lines("links"),
    preferences: { ...(profile.preferences || {}), roles: csv("pref.roles"), locations: csv("pref.locations"), job_types: fd.getAll("pref.job_types"), remote_ok: fd.get("pref.remote_ok") === "on" } };
  try { await api("/api/profile", { method: "PUT", body }); toast("Profile saved"); loadProfile(); } catch (err) { toast(err.message); }
});

$("#resume-file").addEventListener("change", async (e) => {
  const f = e.target.files[0]; if (!f) return;
  const fd = new FormData(); fd.append("file", f);
  toast("Reading resume…");
  try { await api("/api/profile/resume", { method: "POST", body: fd }); toast("Resume parsed — review the fields below"); loadProfile(); }
  catch (err) { toast(err.message); }
  e.target.value = "";
});

async function loadSources() {
  try {
    const r = await api("/api/jobs/sources");
    $("#sources").innerHTML = r.sources.map((s) => `<div class="src-row"><div><b>${esc(s.name)}</b><div class="muted">${esc(s.note)}</div></div>
      <div class="${s.enabled ? "ok" : "skip"}" style="text-align:right">${s.enabled ? "on" : "off"}<div class="muted">${s.last_status ? esc(s.last_status) + " · " + s.count : ""}</div></div></div>`).join("")
      + `<div class="attrib">${r.total_jobs} jobs stored. ${esc(r.mode)}</div>`;
  } catch { $("#sources").textContent = "—"; }
}

/* ---------- PWA ---------- */
let deferredPrompt = null;
window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); deferredPrompt = e; $("#install-btn").hidden = false; });
$("#install-btn").addEventListener("click", async () => { if (!deferredPrompt) return; deferredPrompt.prompt(); await deferredPrompt.userChoice; deferredPrompt = null; $("#install-btn").hidden = true; });
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});

/* ---------- boot ---------- */
(async function boot() {
  try { const s = await api("/api/profile/status"); $("#llm-pill").textContent = s.llm.provider === "mock" ? "AI: rule-based" : `AI: ${s.llm.provider}`; } catch { $("#llm-pill").textContent = "offline"; }
  await loadChatHistory();
  loadReminders();
  const params = new URLSearchParams(location.search);
  const shared = params.get("share");
  if (shared) { history.replaceState(null, "", "/"); addMsg("user", esc(shared)); extractShared(shared); }
  const hash = location.hash.slice(1);
  if (["apps", "refs", "prep", "profile"].includes(hash)) show(hash);
})();
