/* Settings: the robot's own Do Not Disturb hours. Hidden when iRobot's cloud does not answer. */
(() => {
  const D = window.Dustboard, { api } = D;
  const $ = id => document.getElementById(id);
  const box = document.createElement("div");
  box.innerHTML = `<p style="margin:0 0 12px;color:var(--color-text-2);font-size:14px">The robot stays quiet and does not start cleans from schedules between these times. This is stored at iRobot, so the iRobot app sees it too.</p>
    <p id="dndNow" style="margin:0 0 12px;font-size:14px"></p>
    <div class="sx-row"><input id="dndFrom" type="text" inputmode="numeric" placeholder="22:00" style="width:96px" aria-label="Quiet from"><span style="color:var(--color-text-2)">to</span><input id="dndTo" type="text" inputmode="numeric" placeholder="07:00" style="width:96px" aria-label="Quiet until"><button class="sx-btn" type="button" id="dndSave">Save</button></div>
    <p class="sx-msg" id="dndMsg" role="alert"></p>`;
  const sec = document.createElement("div"); sec.append(box);
  const say = (t, ok) => { $("dndMsg").textContent = t || ""; $("dndMsg").className = "sx-msg" + (ok ? " ok" : ""); };
  function show(d) {
    $("dndNow").textContent = d.daily ? `Now: ${d.daily.start} to ${d.daily.end} every day.` : "No daily quiet hours are set.";
    if (d.daily) { $("dndFrom").value = d.daily.start; $("dndTo").value = d.daily.end; }
  }
  D.addSettingsSection("Robot quiet hours", sec, async () => {
    say("");
    try { show(await api("dnd")); sec.hidden = false; } catch (e) { $("dndNow").textContent = e.message; }
  });
  $("dndSave").addEventListener("click", async () => {
    if (!confirm("Change the robot's quiet hours at iRobot?")) return;
    try { show(await api("dnd", { start: $("dndFrom").value.trim(), end: $("dndTo").value.trim() }, "PUT")); say("Saved.", true); } catch (e) { say(e.message); }
  });
})();
