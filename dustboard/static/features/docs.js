/* The manual (with search and a table of contents) and the changelog. Both are built from data sent by the server and
 * drawn with createElement and textContent, so nothing from the documents is ever inserted as HTML. */
(() => {
  const D = window.Dustboard, { api } = D;
  const I = window.I18n, T = I.t;
  const shown = n => n.isConnected && n.offsetParent !== null;

  const style = document.createElement("style");
  style.textContent = `
    .doc-head { display: flex; align-items: center; justify-content: space-between; gap: 16px; flex-wrap: wrap; margin: 0 0 24px; }
    .doc-head h2 { margin: 0; font-size: 22px; font-weight: 500; }
    .doc-search { position: relative; flex: 0 1 360px; min-width: 200px; }
    .doc-search input { width: 100%; height: 40px; padding: 0 56px 0 12px; border-radius: 10px; border: 1px solid var(--color-line-2); background: var(--color-sunk); color: var(--color-text); font: 14px var(--font-ui); }
    .doc-search input:focus-visible { outline: 2px solid var(--color-accent); outline-offset: 1px; }
    .doc-search kbd { position: absolute; right: 12px; top: 10px; padding: 0 6px; border-radius: 6px; border: 1px solid var(--color-line-2); color: var(--color-muted); font: 12px/18px var(--font-figure); pointer-events: none; }
    .doc-count { margin: 8px 0 0; min-height: 18px; font-size: 13px; color: var(--color-muted); }
    .doc-layout { display: grid; grid-template-columns: 224px minmax(0, 1fr); gap: 32px; flex: 1 1 auto; min-height: 0; }
    .doc-toc { overflow-y: auto; min-height: 0; padding-right: 8px; display: grid; gap: 4px; align-content: start; }
    .doc-toc button { display: block; width: 100%; padding: 8px 12px; border: 0; border-radius: 8px; background: transparent; color: var(--color-text-2); font: 14px var(--font-ui); text-align: left; cursor: pointer; transition: color var(--dur-micro) var(--ease), background-color var(--dur-micro) var(--ease); }
    .doc-toc button:hover { color: var(--color-text); background: var(--color-raised); }
    .doc-toc button[aria-current="true"] { color: var(--color-text); background: var(--color-raised-2); }
    .doc-toc .sub { padding: 4px 12px 4px 24px; font-size: 13px; color: var(--color-muted); }
    .doc-toc .sub[hidden] { display: none; }
    .doc-body { overflow-y: auto; min-height: 0; max-width: 760px; padding-right: 16px; scroll-behavior: smooth; }
    .doc-body h3 { margin: 40px 0 16px; padding-top: 24px; border-top: 1px solid var(--color-line); font-size: 20px; font-weight: 500; }
    .doc-body h3:first-child { margin-top: 0; padding-top: 0; border-top: 0; }
    .doc-body h4 { margin: 32px 0 8px; font-size: 16px; font-weight: 500; }
    .doc-body p, .doc-body li { color: var(--color-text-2); font-size: 15px; line-height: 1.6; text-wrap: pretty; }
    .doc-body p { margin: 0 0 12px; }
    .doc-body ul, .doc-body ol { margin: 0 0 12px; padding-left: 24px; display: grid; gap: 8px; }
    .doc-body strong { color: var(--color-text); font-weight: 500; }
    .doc-body code { padding: 2px 6px; border-radius: 6px; background: var(--color-sunk); color: var(--color-text); font: 13px var(--font-figure); }
    .doc-body a { color: var(--color-accent); text-underline-offset: 3px; }
    .doc-body mark { background: var(--color-accent-soft); color: var(--color-text); border-radius: 3px; padding: 0 2px; }
    .doc-pre { position: relative; margin: 0 0 12px; border-radius: 10px; border: 1px solid var(--color-line); background: var(--color-bg); }
    .doc-pre pre { margin: 0; padding: 12px 64px 12px 12px; overflow-x: auto; font: 13px/1.6 var(--font-figure); color: var(--color-text); }
    .doc-pre button { position: absolute; top: 8px; right: 8px; height: 28px; padding: 0 12px; border: 0; border-radius: 8px; background: var(--color-raised); color: var(--color-text-2); font: 13px var(--font-ui); cursor: pointer; }
    .doc-pre button:hover { color: var(--color-text); background: var(--color-raised-2); }
    .doc-empty { padding: 24px 0; color: var(--color-text-2); }
    .doc-empty button { margin-left: 8px; }
    .upd { margin: 0 0 24px; padding: 16px 20px; border-radius: 12px; border: 1px solid var(--color-accent); background: var(--color-accent-soft); }
    .upd p { margin: 0 0 12px; font-size: 14px; color: var(--color-text-2); }
    .upd p:last-child { margin: 12px 0 0; font-size: 13px; }
    .upd .upd-title { color: var(--color-text); font-size: 15px; }
    .upd a { color: var(--color-accent); text-underline-offset: 3px; }
    .upd-cmd { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 8px 8px 8px 12px; border-radius: 10px; border: 1px solid var(--color-line); background: var(--color-bg); }
    .upd-cmd code { min-width: 0; overflow-wrap: anywhere; font: 13px var(--font-figure); color: var(--color-text); }
    .upd-cmd button { flex: none; height: 28px; padding: 0 12px; border: 0; border-radius: 8px; background: var(--color-raised); color: var(--color-text-2); font: 13px var(--font-ui); cursor: pointer; }
    .upd-cmd button:hover { color: var(--color-text); background: var(--color-raised-2); }
    .rel { margin: 0 0 40px; }
    .rel-head { display: flex; align-items: baseline; flex-wrap: wrap; gap: 8px 16px; margin: 0 0 12px; }
    .rel-head h3 { margin: 0; padding: 0; border: 0; font: 500 22px var(--font-ui); }
    .rel-date { color: var(--color-muted); font-size: 14px; }
    .rel-now { padding: 2px 8px; border-radius: 10px; background: var(--color-accent-soft); color: var(--color-text); font-size: 12px; }
    .rel h4 { margin: 24px 0 8px; font-size: 13px; font-weight: 500; color: var(--color-muted); }
    .doc-layout, .doc-body, .doc-toc { min-width: 0; }
    @media (max-width: 1023.98px) {
      .doc-layout { grid-template-columns: minmax(0, 1fr); gap: 16px; }
      .doc-toc { display: flex; overflow-x: auto; overflow-y: hidden; scrollbar-width: none; gap: 4px; padding: 0; }
      .doc-toc button { flex: none; width: auto; white-space: nowrap; }
      .doc-toc .sub { display: none; }
      .doc-body { overflow: visible; padding: 0; }
      .doc-search { flex: 1 1 100%; }
    }
  `;
  document.head.appendChild(style);

  const el = (tag, props, ...kids) => { const n = document.createElement(tag); if (props) for (const [k, v] of Object.entries(props)) { if (k === "text") n.textContent = v; else if (k in n) n[k] = v; else n.setAttribute(k, v); } n.append(...kids.filter(k => k != null)); return n; };

  // ---------- drawing tokens and blocks, with search highlights ----------
  const esc = s => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  function marked(text, terms) {
    if (!terms.length) return [document.createTextNode(text)];
    const re = new RegExp(`(${terms.map(esc).join("|")})`, "gi"), out = [];
    text.split(re).forEach((part, i) => out.push(i % 2 ? el("mark", { text: part }) : document.createTextNode(part)));
    return out;
  }
  function tokens(list, terms) {
    const out = [];
    for (const t of list) {
      if (t.t === "text") out.push(...marked(t.v, terms));
      else if (t.t === "code") out.push(el("code", null, ...marked(t.v, terms)));
      else if (t.t === "b") out.push(el("strong", null, ...marked(t.v, terms)));
      else if (t.t === "a") out.push(el("a", { href: t.href, target: "_blank", rel: "noopener noreferrer" }, ...marked(t.v, terms)));
    }
    return out;
  }
  function blocks(list, terms) {
    return list.map(b => {
      if (b.type === "p") return el("p", null, ...tokens(b.inline, terms));
      if (b.type === "ul" || b.type === "ol") return el(b.type, null, ...b.items.map(i => el("li", null, ...tokens(i, terms))));
      const copy = el("button", { type: "button", text: T("f.docs.copy") });
      copy.addEventListener("click", async () => { try { await navigator.clipboard.writeText(b.text); copy.textContent = T("f.docs.copied"); } catch (_) { copy.textContent = T("f.docs.select_copy"); } setTimeout(() => { copy.textContent = T("f.docs.copy"); }, 1600); });
      return el("div", { className: "doc-pre" }, el("pre", { text: b.text }), copy);
    });
  }
  const plain = list => list.map(b => b.type === "code" ? b.text : b.type === "p" ? b.inline.map(t => t.v).join("") : (b.items || []).map(i => i.map(t => t.v).join("")).join(" ")).join(" ");

  // ---------- the manual ----------
  const manual = el("section");
  const search = el("input", { type: "search", placeholder: "Search the manual", autocomplete: "off", spellcheck: false });
  search.setAttribute("aria-label", "Search the manual");
  search.setAttribute("data-i18n-placeholder", "f.docs.search"); search.setAttribute("data-i18n-aria-label", "f.docs.search");
  const count = el("p", { className: "doc-count", role: "status" });
  const toc = el("nav", { className: "doc-toc" }); toc.setAttribute("aria-label", "Manual contents"); toc.setAttribute("data-i18n-aria-label", "f.docs.contents");
  const body = el("div", { className: "doc-body" });
  manual.append(el("div", { className: "doc-head" }, el("h2", { text: "Manual", "data-i18n": "f.docs.manual" }), el("div", { className: "doc-search" }, search, el("kbd", { text: "/" }))), count, el("div", { className: "doc-layout" }, toc, body));
  let data = null, active = "";

  function words(q) { return q.toLowerCase().split(/\s+/).filter(w => w.length > 1 || /\d/.test(w)); }
  function render() {
    if (!data) return;
    const terms = words(search.value), show = [];
    body.replaceChildren(); toc.replaceChildren();
    let topics = 0;
    for (const sec of data.sections) {
      const secMatch = terms.length && terms.every(t => sec.title.toLowerCase().includes(t));
      const hits = sec.topics.filter(t => !terms.length || secMatch || terms.every(w => (t.title + " " + plain(t.blocks)).toLowerCase().includes(w)));
      const introHit = !terms.length || secMatch || terms.every(w => plain(sec.intro).toLowerCase().includes(w));
      if (!hits.length && !(introHit && terms.length && sec.intro.length)) continue;
      topics += hits.length;
      const group = el("div"); group.id = "doc-" + sec.id;
      group.append(el("h3", { text: sec.title }));
      if (!terms.length || introHit) group.append(...blocks(sec.intro, terms));
      for (const t of hits) { const h = el("h4", { text: t.title }); h.id = "doc-" + t.id; group.append(h, ...blocks(t.blocks, terms)); }
      body.append(group);
      const head = el("button", { type: "button", text: sec.title }); head.dataset.target = "doc-" + sec.id; toc.append(head);
      for (const t of hits) { const sub = el("button", { type: "button", className: "sub", text: t.title }); sub.dataset.target = "doc-" + t.id; sub.dataset.sec = "doc-" + sec.id; sub.hidden = !!terms.length ? false : true; toc.append(sub); }
    }
    count.textContent = terms.length ? (topics ? T("f.docs.matches", { n: topics }) : "") : "";
    if (terms.length && !topics) body.append(el("div", { className: "doc-empty" }, T("f.docs.nothing", { q: search.value.trim() }), (() => { const b = el("button", { type: "button", className: "linkbtn", text: T("f.docs.clear") }); b.addEventListener("click", () => { search.value = ""; render(); search.focus(); }); return b; })()));
    mark(active || (toc.querySelector("button") || {}).dataset?.target);
  }
  function mark(id) {
    active = id || "";
    const sec = (toc.querySelector(`[data-target="${CSS.escape(active)}"]`) || {}).dataset?.sec || active;
    toc.querySelectorAll("button").forEach(b => { b.setAttribute("aria-current", String(b.dataset.target === active || b.dataset.target === sec)); if (b.classList.contains("sub") && !search.value.trim()) b.hidden = b.dataset.sec !== sec; });
  }
  toc.addEventListener("click", e => { const b = e.target.closest("button[data-target]"); if (!b) return; const t = document.getElementById(b.dataset.target); if (t) { t.scrollIntoView({ block: "start" }); mark(b.dataset.target); } });
  body.addEventListener("scroll", () => {                       // the table of contents follows the reader
    const top = body.getBoundingClientRect().top + 8; let cur = null;
    for (const h of body.querySelectorAll("h3[id], h4[id], div[id^='doc-']")) { if (h.getBoundingClientRect().top <= top) cur = h.id; else break; }
    if (cur && cur !== active) mark(cur);
  }, { passive: true });
  let timer = 0;
  search.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(render, 120); });
  search.addEventListener("keydown", e => { if (e.key === "Escape") { search.value = ""; render(); } });
  document.addEventListener("keydown", e => { if (e.key === "/" && !manual.hidden && !/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName)) { e.preventDefault(); search.focus(); } });
  // The documents come from the server in the chosen language (it falls back to English); a language change reloads them.
  async function loadManual() {
    if (!data) { try { data = await api("docs/manual?lang=" + encodeURIComponent(I.lang)); } catch (e) { body.textContent = e.message; return false; } }
    return true;
  }
  D.addPage("manual", "f.docs.manual", manual, async () => {
    if (!(await loadManual())) return;
    render(); search.focus({ preventScroll: true });
  }, "appbar");
  I.apply(manual);

  // ---------- the changelog ----------
  const log = el("section");
  const lbody = el("div", { className: "doc-body" }), ltoc = el("nav", { className: "doc-toc" }); ltoc.setAttribute("aria-label", "Versions"); ltoc.setAttribute("data-i18n-aria-label", "f.docs.versions");
  log.append(el("div", { className: "doc-head" }, el("h2", { text: "Changelog", "data-i18n": "f.docs.changelog" })), el("div", { className: "doc-layout" }, ltoc, lbody));
  let loaded = false;
  const banner = el("div", { className: "upd", hidden: true });
  log.insertBefore(banner, log.querySelector(".doc-layout"));
  async function showUpdate() {
    let u; try { u = await api("update"); } catch (_) { return; }
    banner.hidden = !u.available; if (!u.available) return;
    const copy = el("button", { type: "button", text: T("f.docs.copy") });
    copy.addEventListener("click", async () => { try { await navigator.clipboard.writeText(u.command); copy.textContent = T("f.docs.copied"); } catch (_) { copy.textContent = T("f.docs.select_copy"); } setTimeout(() => { copy.textContent = T("f.docs.copy"); }, 1600); });
    banner.replaceChildren(
      el("p", { className: "upd-title" }, el("strong", { text: T("f.docs.update_title", { latest: u.latest }) }), " " + (u.published ? T("f.docs.update_have_pub", { current: u.current, published: u.published }) : T("f.docs.update_have", { current: u.current }))),
      el("p", { text: T("f.docs.update_run") }),
      el("div", { className: "cmd upd-cmd" }, el("code", { text: u.command }), copy),
      el("p", { className: "upd-foot" }, el("a", { href: u.url, target: "_blank", rel: "noopener noreferrer", text: T("f.docs.update_notes") }), "  ·  " + T("f.docs.update_foot")));
  }
  ltoc.addEventListener("click", e => { const b = e.target.closest("button[data-target]"); if (!b) return; document.getElementById(b.dataset.target).scrollIntoView({ block: "start" }); ltoc.querySelectorAll("button").forEach(x => x.setAttribute("aria-current", String(x === b))); });
  async function loadLog() {
    if (loaded) return;
    try {
      const c = await api("docs/changelog?lang=" + encodeURIComponent(I.lang)); loaded = true;
      for (const v of c.versions) {
        const sec = el("article", { className: "rel" }); sec.id = "rel-" + v.version;
        sec.append(el("div", { className: "rel-head" }, el("h3", { text: T("f.docs.version", { v: v.version }) }), el("span", { className: "rel-date", text: v.date }), v.version === c.version ? el("span", { className: "rel-now", text: T("f.docs.here") }) : null));
        sec.append(...blocks(v.summary, []));
        for (const g of v.groups) sec.append(el("h4", { text: g.title }), ...blocks(g.blocks, []));
        lbody.append(sec);
        const b = el("button", { type: "button", text: v.version === c.version ? T("f.docs.version_current", { v: v.version }) : v.version }); b.dataset.target = "rel-" + v.version; b.setAttribute("aria-current", String(v === c.versions[0])); ltoc.append(b);
      }
    } catch (e) { lbody.textContent = e.message; }
  }
  D.addPage("changelog", "f.docs.changelog", log, async () => { showUpdate(); await loadLog(); }, "none");                                                       // reached through the version number in the top bar
  I.apply(log);
  I.onChange(() => {
    I.apply(manual); I.apply(log);
    data = null; loaded = false; lbody.replaceChildren(); ltoc.replaceChildren();
    if (shown(manual)) loadManual().then(ok => { if (ok) render(); });
    if (shown(log)) { showUpdate(); loadLog(); }
  });
})();
