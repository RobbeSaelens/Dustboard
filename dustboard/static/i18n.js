/* Interface translations. Served as /i18n.js: the server replaces the placeholder below with every table found in
 * static/i18n/*.json, so the strings are there before any page script runs (no fetch, no flash).
 *
 *   t("key", {name: "x"})          text with {name} placeholders; params are inserted as plain text
 *   t("rooms", {n: 3})             plural: looks for rooms_one / rooms_two / rooms_few / ... / rooms_other (Intl.PluralRules)
 *   tHtml("key", {name: "x"})      like t() but the table text may hold <b> and <code>; params are HTML-escaped
 *   data-i18n="key"                element text      data-i18n-html="key"      element markup (tables are trusted)
 *   data-i18n-title / -aria-label / -placeholder / -alt = "key"      the same attribute
 *   I18n.onChange(fn)              fn(lang, initial): after a switch, and once (initial = true) after the first apply() on load
 *
 * The English table is the fallback for a missing key, so a half-finished language never shows a blank. Add a language by
 * dropping static/i18n/<code>.json next to en.json: it needs a "_name" key (the language in its own words).
 * The choice ("auto" or a code) lives in this browser's localStorage; "auto" follows the browser's language list. */
(() => {
  const TABLES = /*TABLES*/{};
  const KEY = "dustboardLang";
  const listeners = [];
  const store = {
    get() { try { return localStorage.getItem(KEY) || "auto"; } catch (_) { return "auto"; } },
    set(v) { try { v === "auto" ? localStorage.removeItem(KEY) : localStorage.setItem(KEY, v); } catch (_) { /* private mode: the choice just will not stick */ } },
  };
  const languages = Object.keys(TABLES).sort((a, b) => (a === "en" ? -1 : b === "en" ? 1 : a.localeCompare(b))).map(code => ({ code, name: TABLES[code]._name || code }));
  const byLower = {}; Object.keys(TABLES).forEach(code => { byLower[code.toLowerCase()] = code; });
  const canon = tag => { const l = String(tag || "").toLowerCase().replace(/_/g, "-"); return byLower[l] || byLower[l.split("-")[0]] || null; };
  const known = code => Object.prototype.hasOwnProperty.call(TABLES, code);   // exact table name

  function detect() {
    for (const tag of (navigator.languages && navigator.languages.length ? navigator.languages : [navigator.language || "en"])) {
      const code = canon(tag);                       // "pt-BR" finds pt-BR.json, else pt.json
      if (code) return code;
    }
    return "en";
  }
  let pref = store.get();
  if (pref !== "auto" && !known(pref)) pref = "auto";
  let lang = pref === "auto" ? detect() : pref;
  let rules = null;
  const makeRules = () => { try { rules = new Intl.PluralRules(lang); } catch (_) { rules = new Intl.PluralRules("en"); } };
  makeRules();

  const escHtml = v => String(v).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  function raw(key, n) {
    const cur = TABLES[lang] || {}, en = TABLES.en || {};
    if (n !== undefined) {
      const form = key + "_" + rules.select(n);
      for (const tbl of [cur, en]) { if (tbl[form] !== undefined) return tbl[form]; if (tbl[key + "_other"] !== undefined) return tbl[key + "_other"]; }
    }
    return cur[key] !== undefined ? cur[key] : en[key] !== undefined ? en[key] : key;
  }
  const fill = (text, params, enc) => text.replace(/\{(\w+)\}/g, (m, k) => (params && params[k] !== undefined ? enc(params[k]) : m));
  const t = (key, params) => fill(raw(key, params && params.n), params, String);
  const tHtml = (key, params) => fill(raw(key, params && params.n), params, escHtml);

  const ATTRS = ["title", "aria-label", "placeholder", "alt"];
  function apply(root = document) {
    root.querySelectorAll("[data-i18n]").forEach(el => { el.textContent = t(el.dataset.i18n); });
    root.querySelectorAll("[data-i18n-html]").forEach(el => { el.innerHTML = tHtml(el.dataset.i18nHtml); });
    for (const a of ATTRS) root.querySelectorAll(`[data-i18n-${a}]`).forEach(el => el.setAttribute(a, t(el.getAttribute(`data-i18n-${a}`))));
    if (root === document) {
      document.documentElement.lang = lang;
      const ti = TABLES[lang] && TABLES[lang]["page.title." + (document.body && document.body.dataset.page || "")];
      if (ti) document.title = ti;
    }
  }

  function set(next) {
    pref = next === "auto" || !known(next) ? "auto" : next;
    store.set(pref);
    lang = pref === "auto" ? detect() : pref;
    makeRules(); apply();
    listeners.slice().forEach(fn => { try { fn(lang); } catch (_) { /* one broken listener must not stop the others */ } });
    document.querySelectorAll("select[data-i18n-picker]").forEach(fillPicker);
  }
  // <select data-i18n-picker>: "Automatic" plus one option per language file. Changing it switches at once, no reload.
  function fillPicker(sel) {
    sel.replaceChildren();
    sel.add(new Option(t("lang.auto", { name: (TABLES[detect()] || {})._name || detect() }), "auto", false, pref === "auto"));
    languages.forEach(l => sel.add(new Option(l.name, l.code, false, pref === l.code)));
    sel.value = pref;
  }
  function mountPicker(sel) {
    fillPicker(sel);
    if (!sel.dataset.i18nBound) { sel.dataset.i18nBound = "1"; sel.addEventListener("change", () => set(sel.value)); }
  }

  // Words (month and weekday names) always come from the interface language, so a routine named "Mon Tue 09:00" is the same
  // whatever the browser is. Formats follow the browser's own region: 12 or 24 hours always, and date order and decimal
  // sign when the browser speaks the interface language too (nl-BE with Dutch, en-GB with English).
  const navLang = () => String(navigator.language || "");
  const sameLanguage = () => navLang().toLowerCase().split("-")[0] === lang.toLowerCase().split("-")[0];
  const loc = () => (navLang() && sameLanguage() ? navLang() : lang);
  const hourCycle = () => { try { return new Intl.DateTimeFormat(navLang() || lang, { hour: "numeric" }).resolvedOptions().hour12 ? "h12" : "h23"; } catch (_) { return undefined; } };
  const fmt = (opts, d) => new Intl.DateTimeFormat(loc(), opts).format(d);
  window.I18n = {
    t, tHtml, apply, set, has: key => (TABLES.en && TABLES.en[key] !== undefined) || (TABLES[lang] && TABLES[lang][key] !== undefined) || false, en: key => (TABLES.en && TABLES.en[key] !== undefined ? TABLES.en[key] : key), mountPicker, languages,
    get lang() { return lang; },
    get pref() { return pref; },
    onChange(fn) { listeners.push(fn); },
    time: d => fmt({ hour: "2-digit", minute: "2-digit", hourCycle: hourCycle() }, d),
    date: (d, opts) => fmt(opts || { day: "numeric", month: "short" }, d),
    weekday: (n, style = "short") => fmt({ weekday: style }, new Date(2023, 0, 1 + n)),   // 0 = Sunday
    number: (n, opts) => new Intl.NumberFormat(loc(), opts).format(n),
  };
  // apply() rewrites every data-i18n element, including ones a script already filled in (the notification button, the
  // connection label...), so the page's own redraw handlers run once after it, as after a language change.
  document.addEventListener("DOMContentLoaded", () => {
    apply();
    document.querySelectorAll("select[data-i18n-picker]").forEach(mountPicker);
    listeners.slice().forEach(fn => { try { fn(lang, true); } catch (_) { /* keep going */ } });   // true: not a change, a first redraw
  });
})();
