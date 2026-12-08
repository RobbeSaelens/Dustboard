/* Webhook: a private URL for Shortcuts, NFC tags, Home Assistant or a wall button. */
(() => {
  const D = window.Dustboard, { api } = D;
  const { t } = window.I18n;
  const $ = id => document.getElementById(id);
  const box = document.createElement("div");
  box.innerHTML = `
    <p data-i18n="f.hooks.intro" style="margin:0 0 12px;color:var(--color-text-2);font-size:14px">A private address that starts a command from another app. It is a POST request, so a pasted link can never start the robot by accident.</p>
    <p id="hkOff" style="margin:0 0 12px;color:var(--color-text-2);font-size:14px"></p>
    <div id="hkOn" hidden>
      <div class="sx-field"><label for="hkUrl" data-i18n="f.hooks.address">Address (add the action at the end)</label><input id="hkUrl" type="text" readonly></div>
      <p style="margin:0 0 12px;color:var(--color-text-2);font-size:13px"><span data-i18n="f.hooks.actions">Actions: start, pause, resume, stop, dock, find, or preset/Name.</span> <span data-i18n="f.hooks.example">Example:</span> <code id="hkEx"></code></p>
      <div class="sx-row"><button class="sx-btn" type="button" id="hkCopy" data-i18n="f.hooks.copy">Copy address</button><button class="sx-btn" type="button" id="hkNew" data-i18n="f.hooks.new_token">New token</button><button class="sx-btn danger" type="button" id="hkOffBtn" data-i18n="f.hooks.turn_off">Turn off</button></div>
    </div>
    <div class="sx-row"><button class="sx-btn" type="button" id="hkEnable" data-i18n="f.hooks.turn_on">Turn on</button></div>
    <p class="sx-msg" id="hkMsg" role="alert"></p>`;
  const say = (text, ok) => { $("hkMsg").textContent = text || ""; $("hkMsg").className = "sx-msg" + (ok ? " ok" : ""); };
  let cur = "";
  function show(token) {
    cur = token;
    const on = !!token;
    $("hkOn").hidden = !on; $("hkEnable").hidden = on;
    $("hkOff").textContent = on ? (/^(localhost|127\.)/.test(location.hostname) ? t("f.hooks.local_only") : "") : t("f.hooks.off");
    $("hkOff").hidden = !$("hkOff").textContent;
    if (on) { const base = `${location.origin}/hook/${token}/`; $("hkUrl").value = base; $("hkEx").textContent = `curl -X POST ${base}dock`; }
  }
  window.I18n.onChange(() => { window.I18n.apply(box); show(cur); });
  window.I18n.apply(box);
  async function open() { say(""); try { const s = await api("hooks"); show(s.enabled ? (await api("hooks/reveal", {})).token : ""); } catch (e) { say(e.message); } }
  D.addSettingsSection("f.hooks.title", box, open);
  $("hkEnable").addEventListener("click", async () => { try { show((await api("hooks/regenerate", {})).token); say(t("f.hooks.turned_on"), true); } catch (e) { say(e.message); } });
  $("hkNew").addEventListener("click", async () => { if (!confirm(t("f.hooks.confirm_new"))) return; try { show((await api("hooks/regenerate", {})).token); say(t("f.hooks.new_done"), true); } catch (e) { say(e.message); } });
  $("hkOffBtn").addEventListener("click", async () => { try { await api("hooks/disable", {}); show(""); say(t("f.hooks.turned_off"), true); } catch (e) { say(e.message); } });
  $("hkCopy").addEventListener("click", async () => { try { await navigator.clipboard.writeText($("hkUrl").value); say(t("f.hooks.copied"), true); } catch (_) { $("hkUrl").select(); say(t("f.hooks.copy_hint")); } });
})();
