// Trails: draws where the robot drove (last clean, or a 30 day heat map) under the room labels, and replays the last clean.
(() => {
  const D = window.Dustboard;
  if (!D) return;
  const NS = "http://www.w3.org/2000/svg";
  const REPLAY_MS = 8000, HEAT_DAYS = 30, TTL = 20000;
  const MODES = [["off", "Off"], ["last", "Last clean"], ["heat", "Heat " + HEAT_DAYS + " d"]];

  const css = document.createElement("style");
  css.textContent = `
    .tr-ctl { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; justify-self: start; pointer-events: auto; }
    .stage:not([data-view="map"]) .tr-ctl { display: none; }
    .tr-ctl .tr-name { font-size: 12px; color: var(--color-muted); }
    .tr-ctl .tr-replay {
      font: inherit; font-size: 13px; min-height: 32px; padding: 0 12px; border-radius: 8px; cursor: pointer;
      color: var(--color-text-2); background: var(--color-chip); border: 1px solid var(--color-line);
      transition: color var(--dur-micro) var(--ease), border-color var(--dur-micro) var(--ease);
    }
    .tr-ctl .tr-replay:hover:not(:disabled) { color: var(--color-text); border-color: var(--color-accent); }
    .tr-ctl .tr-replay:disabled { cursor: not-allowed; color: var(--color-muted); }
    .tr-ctl .tr-note { font-size: 12px; color: var(--color-muted); }
    #trailLayer .tr-line { fill: none; stroke: var(--color-accent); stroke-opacity: 0.8; stroke-width: 2.5; stroke-linecap: round; stroke-linejoin: round; }
    #trailLayer .tr-head { fill: var(--color-accent); }
    #trailLayer .tr-heat { fill: var(--color-accent); }
  `;
  document.head.appendChild(css);

  let mode = "off";
  try { const m = localStorage.getItem("trails.mode"); if (MODES.some(x => x[0] === m)) mode = m; } catch (_) {}
  let ctx = null;          // last { svg, frame, mapId } from onMapRender
  let token = 0;           // bumped on every draw so late fetches and old animations stop
  let raf = 0;
  const cache = new Map(); // path -> { t, p }

  const bar = document.createElement("div");
  bar.className = "tr-ctl";
  bar.innerHTML = '<span class="tr-name" id="trName">Path</span>' +
    '<div class="seg" role="radiogroup" aria-labelledby="trName" id="trSeg">' +
    MODES.map(([id, label]) => `<button type="button" role="radio" aria-checked="false" data-trail="${D.esc(id)}">${D.esc(label)}</button>`).join("") +
    '</div><button type="button" class="tr-replay" id="trReplay">Replay</button><span class="tr-note" id="trNote" role="status"></span>';
  const foot = document.querySelector(".stage-foot");
  if (foot) foot.insertBefore(bar, document.getElementById("viewSeg") ? document.getElementById("viewSeg").nextSibling : foot.firstChild);
  const note = bar.querySelector("#trNote"), replayBtn = bar.querySelector("#trReplay");

  function syncControl() {
    bar.querySelectorAll("button[data-trail]").forEach(b => b.setAttribute("aria-checked", String(b.dataset.trail === mode)));
  }
  syncControl();

  function fetchCached(path) {
    const hit = cache.get(path);
    if (hit && Date.now() - hit.t < TTL) return hit.p;
    const p = D.api(path);
    cache.set(path, { t: Date.now(), p });
    p.catch(() => cache.delete(path));
    return p;
  }

  function stop() { if (raf) cancelAnimationFrame(raf); raf = 0; replayBtn.textContent = "Replay"; }

  function layer() {
    const { svg } = ctx;
    const old = svg.querySelector("#trailLayer"); if (old) old.remove();
    if (!svg.querySelector(".room-shape")) return null;     // "No map yet": nothing to draw on
    const g = document.createElementNS(NS, "g");
    g.setAttribute("id", "trailLayer");
    g.setAttribute("pointer-events", "none");
    // Above the rooms, below the labels (and the dock mark), so clicking a room still reaches it.
    const before = svg.querySelector(".room-label") || svg.querySelector(".dock-mark") || svg.querySelector("#trail");
    before.parentNode.insertBefore(g, before);      // inside the rotatable group when there is one
    return g;
  }

  function setNote(text) { note.textContent = text || ""; }

  async function lastClean(mapId) {
    const list = await fetchCached("trails");
    const pick = (Array.isArray(list) ? list : []).find(t => t.points > 1 && (t.map_id === mapId || t.map_id == null));
    if (!pick) return null;
    const doc = await fetchCached("trails/" + encodeURIComponent(pick.id));
    return doc && Array.isArray(doc.points) && doc.points.length > 1 ? doc : null;
  }

  function drawLast(g, frame, doc, animate) {
    const xy = doc.points.map(p => `${frame.fx(p[0]).toFixed(1)},${frame.fy(p[1]).toFixed(1)}`);
    const line = document.createElementNS(NS, "polyline"), head = document.createElementNS(NS, "circle");
    line.setAttribute("class", "tr-line"); head.setAttribute("class", "tr-head"); head.setAttribute("r", "4");
    g.append(line, head);
    const place = n => {      // show the first n points
      line.setAttribute("points", xy.slice(0, n).join(" "));
      const [hx, hy] = xy[n - 1].split(",");
      head.setAttribute("cx", hx); head.setAttribute("cy", hy);
    };
    if (!animate) { place(xy.length); return; }
    const mine = token, t0 = performance.now();
    replayBtn.textContent = "Stop";
    const step = now => {
      if (mine !== token) return;
      const k = Math.min(1, (now - t0) / REPLAY_MS);
      place(Math.max(2, Math.round(k * xy.length)));
      if (k < 1) raf = requestAnimationFrame(step); else stop();
    };
    raf = requestAnimationFrame(step);
  }

  function drawHeat(g, frame, data) {
    const cell = data.cell, cells = data.cells || [];
    if (!cells.length) { setNote("No recorded cleans yet"); return; }
    const max = Math.max(...cells.map(c => c[2])), w = Math.abs(frame.fx(cell) - frame.fx(0)), h = Math.abs(frame.fy(0) - frame.fy(cell));
    const frag = document.createDocumentFragment();
    for (const [cx, cy, n] of cells) {
      const r = document.createElementNS(NS, "rect");
      r.setAttribute("class", "tr-heat");
      r.setAttribute("x", frame.fx(cx * cell).toFixed(1));
      r.setAttribute("y", frame.fy((cy + 1) * cell).toFixed(1));     // y is flipped: the cell's top edge is its upper y
      r.setAttribute("width", (w + 0.5).toFixed(1)); r.setAttribute("height", (h + 0.5).toFixed(1));
      r.setAttribute("fill-opacity", (0.1 + 0.6 * Math.sqrt(n / max)).toFixed(2));
      frag.appendChild(r);
    }
    g.appendChild(frag);
    setNote(data.trails + (data.trails === 1 ? " clean" : " cleans"));
  }

  async function draw(animate) {
    const mine = ++token;
    stop();
    setNote("");
    if (!ctx || !ctx.frame || !ctx.svg.isConnected) return;
    const { frame, mapId } = ctx;
    const g = layer();
    if (!g || mode === "off") return;
    try {
      if (mode === "last") {
        const doc = await lastClean(mapId);
        if (mine !== token) return;
        if (!doc) { setNote("No recorded clean for this map yet"); return; }
        const reduce = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
        drawLast(g, frame, doc, animate && !reduce);
      } else {
        const q = "trails/heat?days=" + HEAT_DAYS + (mapId ? "&map=" + encodeURIComponent(mapId) : "");
        const data = await fetchCached(q);
        if (mine !== token) return;
        drawHeat(g, frame, data);
      }
    } catch (e) {
      if (mine === token) setNote("Could not load paths");
    }
  }

  bar.querySelector("#trSeg").addEventListener("click", e => {
    const b = e.target.closest("button[data-trail]"); if (!b) return;
    mode = b.dataset.trail;
    try { localStorage.setItem("trails.mode", mode); } catch (_) {}
    syncControl();
    draw(false);
  });
  replayBtn.addEventListener("click", () => {
    if (raf) { draw(false); return; }          // running: stop and show the whole path
    mode = "last"; syncControl();
    draw(true);
  });

  D.onMapRender((svg, frame, mapId) => { ctx = { svg, frame, mapId }; draw(false); });
})();
