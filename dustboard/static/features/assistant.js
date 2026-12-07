/* The right-column card: "Today" at a glance (no AI needed) and an optional "Ask Dustboard" box.
 * The assistant only proposes actions. Nothing happens until a button is pressed, and the server checks each one again. */
(() => {
  const D = window.Dustboard, { api, esc, toast } = D;
  const $ = id => document.getElementById(id);

  const style = document.createElement("style");
  style.textContent = `
    .today h2 { margin: 0 0 12px; }
    .glance { margin: 0 0 12px; padding: 0; list-style: none; display: grid; gap: 8px; font-size: 14px; }
    .glance li { display: flex; justify-content: space-between; gap: 12px; color: var(--color-text-2); }
    .glance li b { font-weight: 400; color: var(--color-text); text-align: right; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .glance li.warn b { color: var(--color-accent); }
    .today .ask { margin-top: auto; display: grid; gap: 8px; min-height: 0; }
    .today .ask-out { min-height: 0; overflow-y: auto; display: grid; gap: 8px; }
    .ask-q { color: var(--color-muted); font-size: 13px; }
    .ask-a { margin: 0; font-size: 14px; line-height: 1.5; color: var(--color-text); white-space: pre-wrap; text-wrap: pretty; }
    .ask-row { display: flex; gap: 8px; }
    .ask-row input { flex: 1; min-width: 0; height: 40px; padding: 0 12px; border-radius: 10px; border: 1px solid var(--color-line-2); background: var(--color-sunk); color: var(--color-text); font: inherit; font-size: 14px; }
    .ask-row input:focus-visible { outline: 2px solid var(--color-accent); outline-offset: 1px; }
    .ask-go { height: 40px; padding: 0 16px; border-radius: 10px; border: 0; background: var(--color-text); color: var(--color-on-light); font: 500 14px var(--font-ui); cursor: pointer; }
    .ask-go:disabled { cursor: not-allowed; background: var(--color-disabled); color: var(--color-muted); }
    .ask-sugg { display: flex; flex-wrap: wrap; gap: 8px; }
    .ask-sugg button { height: 32px; padding: 0 12px; border-radius: 16px; border: 1px solid var(--color-line); background: transparent; color: var(--color-text-2); font: 13px var(--font-ui); cursor: pointer; }
    .ask-sugg button:hover { color: var(--color-text); background: var(--color-raised); }
    .ask-act { display: block; width: 100%; min-height: 40px; padding: 8px 12px; border-radius: 10px; border: 1px solid var(--color-accent); background: var(--color-accent-soft); color: var(--color-text); font: 500 14px var(--font-ui); text-align: left; cursor: pointer; }
    .ask-act:disabled { opacity: 0.5; cursor: not-allowed; }
    .ask-off { margin: 0; font-size: 13px; color: var(--color-muted); }
  `;
  document.head.appendChild(style);

  const panel = document.createElement("section");
  panel.className = "panel fill today";
  panel.innerHTML = `<h2>Today</h2><ul class="glance" id="glance"></ul>
    <div class="ask"><div class="ask-out" id="askOut" aria-live="polite"></div>
      <div id="askBox"></div></div>`;
  D.addPanel(panel, "side-bottom");

  // ---------- at a glance ----------
  const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  function nextRun(sched) {
    const now = new Date(); let best = null;
    for (const s of sched.filter(x => x.enabled)) for (let add = 0; add < 8; add++) {
      const d = new Date(now); d.setDate(now.getDate() + add); d.setHours(s.hour, s.min, 0, 0);
      if (s.days.includes(d.getDay()) && d > now) { if (!best || d < best.at) best = { at: d, name: s.name }; break; }
    }
    return best;
  }
  const dayWord = d => { const t = new Date(); t.setHours(0, 0, 0, 0); const diff = Math.round((new Date(d).setHours(0, 0, 0, 0) - t) / 864e5); return diff === 0 ? "today" : diff === 1 ? "tomorrow" : DAYS[d.getDay()]; };
  let lastGlance = 0;
  async function glance(force) {
    if (!force && Date.now() - lastGlance < 120000) return; lastGlance = Date.now();
    const rows = [];
    const [sched, hist, parts, fresh] = await Promise.all([api("schedules"), api("history"), api("parts"), api("rooms/freshness")].map(p => p.catch(() => null)));
    if (sched) { const n = nextRun(sched); rows.push(["Next scheduled run", n ? `${dayWord(n.at)} ${n.at.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}` : (sched.length ? "none enabled" : "none set")]); }
    if (hist && hist[0]) { const h = hist[0]; rows.push(["Last clean", `${esc(h.what)} · ${h.sqm} m²`, h.ok ? "" : "warn"]); }
    if (fresh) { const n = Object.values(fresh.maps).flat().filter(r => r.overdue).length; rows.push(["Rooms overdue", n ? `${n} to clean` : "none", n ? "warn" : ""]); }
    if (parts) { const w = parts.filter(p => p.status !== "ok"); rows.push(["Parts", w.length ? w.map(p => `${esc(p.name)}${p.status === "replace" ? " (replace)" : ""}`).join(", ") : "all fine", w.length ? "warn" : ""]); }
    $("glance").innerHTML = rows.map(([k, v, c]) => `<li class="${c || ""}"><span>${esc(k)}</span><b title="${esc(v)}">${v}</b></li>`).join("");
  }
  D.onState(s => { if (s.connected) glance(false); });

  // ---------- ask ----------
  let configured = false;
  function drawAskBox() {
    const box = $("askBox");
    if (!configured) { box.innerHTML = '<p class="ask-off">Ask questions or give orders in plain words. <button type="button" class="linkbtn" id="askSetup">Set up the assistant</button></p>'; return; }
    box.innerHTML = `<div class="ask-sugg">${["When was each room last cleaned?", "Why did it get stuck?", "Clean the living room"].map(q => `<button type="button" data-q="${esc(q)}">${esc(q)}</button>`).join("")}</div>
      <form class="ask-row" id="askForm"><input id="askIn" maxlength="500" autocomplete="off" placeholder="Ask Dustboard" aria-label="Ask Dustboard"><button class="ask-go" id="askGo" type="submit">Ask</button></form>`;
  }
  async function loadConfig() { try { configured = (await api("assistant/settings")).configured; } catch (_) { configured = false; } drawAskBox(); }
  async function ask(text) {
    const out = $("askOut"), go = $("askGo"); if (!text.trim()) return;
    out.innerHTML = `<div class="ask-q">${esc(text)}</div><p class="ask-a">Thinking…</p>`; go.disabled = true;
    try {
      const r = await api("assistant/ask", { text });
      out.innerHTML = `<div class="ask-q">${esc(text)}</div><p class="ask-a">${esc(r.answer)}</p>` + r.actions.map(a => `<button type="button" class="ask-act" data-run="${esc(a.id)}">${esc(a.label)}<br><small>Press to confirm</small></button>`).join("");
      $("askIn").value = "";
    } catch (e) { out.innerHTML = `<div class="ask-q">${esc(text)}</div><p class="ask-a">${esc(e.message)}</p>`; }
    go.disabled = false;
  }
  panel.addEventListener("submit", e => { if (e.target.id === "askForm") { e.preventDefault(); ask($("askIn").value); } });
  panel.addEventListener("click", async e => {
    const q = e.target.closest("[data-q]"); if (q) { ask(q.dataset.q); return; }
    if (e.target.closest("#askSetup")) { $("settingsBtn").click(); return; }
    const run = e.target.closest("[data-run]"); if (!run) return;
    run.disabled = true;
    try { const r = await api("assistant/run", { id: run.dataset.run }); toast(r.ok ? "Done" : "The robot did not confirm"); run.remove(); glance(true); }
    catch (err) { toast("Failed: " + err.message); run.disabled = false; }
  });

  // ---------- settings ----------
  const box = document.createElement("div");
  box.innerHTML = `<p style="margin:0 0 12px;color:var(--color-text-2);font-size:14px">Optional. Your question and a short summary of the robot's recent activity (state, room names, recent cleans, schedules) go to the provider you choose. Your email, robot id, password and codes are never sent. The assistant can only suggest actions; each one needs your click.</p>
    <div class="sx-field"><label for="aiProv">Provider</label><select id="aiProv"></select></div>
    <div class="sx-field"><label for="aiModel">Model</label><input id="aiModel" type="text" autocomplete="off" spellcheck="false"></div>
    <div class="sx-field" id="aiBaseRow"><label for="aiBase">Address (for Ollama, LM Studio or OpenAI)</label><input id="aiBase" type="text" autocomplete="off" spellcheck="false"></div>
    <div class="sx-field"><label for="aiKey">API key</label><input id="aiKey" type="password" autocomplete="off"></div>
    <div class="sx-row"><button class="sx-btn" type="button" id="aiSave">Save</button><button class="sx-btn danger" type="button" id="aiClear">Remove key</button></div>
    <p class="sx-msg" id="aiMsg" role="alert"></p>`;
  const say = (t, ok) => { $("aiMsg").textContent = t || ""; $("aiMsg").className = "sx-msg" + (ok ? " ok" : ""); };
  let cfg = null;
  function fill(c) {
    cfg = c;
    $("aiProv").innerHTML = '<option value="">Off</option>' + Object.entries(c.providers).map(([k, v]) => `<option value="${esc(k)}"${k === c.provider ? " selected" : ""}>${esc(v)}</option>`).join("");
    $("aiModel").value = c.model; $("aiModel").placeholder = c.default_model[c.provider] || "";
    $("aiBase").value = c.base_url; $("aiBase").placeholder = c.default_base.openai;
    $("aiKey").value = ""; $("aiKey").placeholder = c.has_key ? "Saved. Type a new key to replace it" : (c.provider === "openai" ? "Optional for a local model" : "Paste your API key");
    $("aiBaseRow").hidden = c.provider !== "openai"; configured = c.configured; drawAskBox();
  }
  D.addSettingsSection("Assistant", box, async () => { say(""); try { fill(await api("assistant/settings")); } catch (e) { say(e.message); } });
  $("aiProv").addEventListener("change", () => { $("aiBaseRow").hidden = $("aiProv").value !== "openai"; if (cfg) $("aiModel").placeholder = cfg.default_model[$("aiProv").value] || ""; });
  $("aiSave").addEventListener("click", async () => {
    const body = { provider: $("aiProv").value, model: $("aiModel").value.trim(), base_url: $("aiBase").value.trim(), api_key: $("aiKey").value.trim() };
    try { fill(await api("assistant/settings", body, "PUT")); say("Saved.", true); } catch (e) { say(e.message); }
  });
  $("aiClear").addEventListener("click", async () => { try { fill(await api("assistant/settings", { clear_key: true }, "PUT")); say("Key removed.", true); } catch (e) { say(e.message); } });

  loadConfig();
})();
