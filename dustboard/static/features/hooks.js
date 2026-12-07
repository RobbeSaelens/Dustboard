/* Webhook: a private URL for Shortcuts, NFC tags, Home Assistant or a wall button. */
(() => {
  const D = window.Dustboard, { api } = D;
  const $ = id => document.getElementById(id);
  const box = document.createElement("div");
  box.innerHTML = `
    <p style="margin:0 0 12px;color:var(--color-text-2);font-size:14px">A private address that starts a command from another app. It is a POST request, so a pasted link can never start the robot by accident.</p>
    <p id="hkOff" style="margin:0 0 12px;color:var(--color-text-2);font-size:14px"></p>
    <div id="hkOn" hidden>
      <div class="sx-field"><label for="hkUrl">Address (add the action at the end)</label><input id="hkUrl" type="text" readonly></div>
      <p style="margin:0 0 12px;color:var(--color-text-2);font-size:13px">Actions: start, pause, resume, stop, dock, find, or preset/Name. Example: <code id="hkEx"></code></p>
      <div class="sx-row"><button class="sx-btn" type="button" id="hkCopy">Copy address</button><button class="sx-btn" type="button" id="hkNew">New token</button><button class="sx-btn danger" type="button" id="hkOffBtn">Turn off</button></div>
    </div>
    <div class="sx-row"><button class="sx-btn" type="button" id="hkEnable">Turn on</button></div>
    <p class="sx-msg" id="hkMsg" role="alert"></p>`;
  const say = (t, ok) => { $("hkMsg").textContent = t || ""; $("hkMsg").className = "sx-msg" + (ok ? " ok" : ""); };
  function show(token) {
    const on = !!token;
    $("hkOn").hidden = !on; $("hkEnable").hidden = on;
    $("hkOff").textContent = on ? (/^(localhost|127\.)/.test(location.hostname) ? "Dustboard only answers on this computer right now, so other devices cannot reach this address. Turn on network access under Access first." : "") : "Off. Turn it on to get an address.";
    $("hkOff").hidden = !$("hkOff").textContent;
    if (on) { const base = `${location.origin}/hook/${token}/`; $("hkUrl").value = base; $("hkEx").textContent = `curl -X POST ${base}dock`; }
  }
  async function open() { say(""); try { const s = await api("hooks"); show(s.enabled ? (await api("hooks/reveal", {})).token : ""); } catch (e) { say(e.message); } }
  D.addSettingsSection("Webhook", box, open);
  $("hkEnable").addEventListener("click", async () => { try { show((await api("hooks/regenerate", {})).token); say("Turned on.", true); } catch (e) { say(e.message); } });
  $("hkNew").addEventListener("click", async () => { if (!confirm("Make a new token? The old address stops working.")) return; try { show((await api("hooks/regenerate", {})).token); say("New token. Update the apps that use it.", true); } catch (e) { say(e.message); } });
  $("hkOffBtn").addEventListener("click", async () => { try { await api("hooks/disable", {}); show(""); say("Turned off.", true); } catch (e) { say(e.message); } });
  $("hkCopy").addEventListener("click", async () => { try { await navigator.clipboard.writeText($("hkUrl").value); say("Copied.", true); } catch (_) { $("hkUrl").select(); say("Press Ctrl or Cmd + C."); } });
})();
