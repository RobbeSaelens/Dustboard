"""Capture screenshots (and frames for a demo GIF) from tools/demo_server.py with a headless Chrome. Needs Chrome and aiohttp only.

    .venv/bin/python tools/demo_server.py 8811 &
    .venv/bin/python tools/capture_demo.py OUT_DIR [port]

Writes OUT_DIR/<name>.png (2x, 1440x900) for each step below and OUT_DIR/frames/NN.png (1x) for the GIF.
"""
import asyncio
import base64
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import aiohttp

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
OUT = Path(sys.argv[1])
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 8811
DEBUG = 9333

CLICK_TEXT = (
    "(label, sel) => { const e = [...document.querySelectorAll(sel)]"
    ".find(x => x.textContent.trim().toLowerCase().startsWith(label.toLowerCase())); if (e) e.click(); return !!e; }"
)

# name, js to run, seconds to wait afterwards, keep as GIF frame
def click(label, sel="button"):
    return f"({CLICK_TEXT})({json.dumps(label)}, {json.dumps(sel)})"

STEPS = [
    ("dashboard", "true", 2.5, True),
    ("rooms", f"{click('Kitchen')} && {click('Living room')} && {click('Bedroom')}", 1.2, True),
    ("history", click("History"), 1.5, True),
    ("map", f"{click('Dashboard')} && {click('Map')}", 2.0, True),
    ("schedule", click("Schedule"), 1.8, True),
    ("stats", click("Stats"), 2.0, True),
    ("settings", click("Settings"), 1.5, True),
]


async def main():
    (OUT / "frames").mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--remote-debugging-port={DEBUG}",
                             f"--user-data-dir={tempfile.mkdtemp()}", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        async with aiohttp.ClientSession() as http:
            for _ in range(50):
                try:
                    pages = await (await http.get(f"http://127.0.0.1:{DEBUG}/json/list")).json()
                    break
                except aiohttp.ClientError:
                    await asyncio.sleep(0.2)
            ws = await http.ws_connect(next(p for p in pages if p["type"] == "page")["webSocketDebuggerUrl"])
            n = 0

            async def call(method, **params):
                nonlocal n
                n += 1
                await ws.send_json({"id": n, "method": method, "params": params})
                async for msg in ws:
                    data = json.loads(msg.data)
                    if data.get("id") == n:
                        return data.get("result", {})

            async def shot(path, scale):
                await call("Emulation.setDeviceMetricsOverride", width=1440, height=900, deviceScaleFactor=scale, mobile=False)
                await asyncio.sleep(0.3)
                res = await call("Page.captureScreenshot", format="png")
                path.write_bytes(base64.b64decode(res["data"]))

            await call("Page.enable")
            await call("Emulation.setDeviceMetricsOverride", width=1440, height=900, deviceScaleFactor=2, mobile=False)
            await call("Page.navigate", url=f"http://127.0.0.1:{PORT}/")
            await asyncio.sleep(3)
            frame = 0
            for name, js, wait, gif in STEPS:
                res = await call("Runtime.evaluate", expression=js, returnByValue=True)
                if not res.get("result", {}).get("value"):
                    print("step did not find its element:", name)
                await asyncio.sleep(wait)
                await shot(OUT / f"{name}.png", 2)
                if gif:
                    await shot(OUT / "frames" / f"{frame:02d}.png", 1)
                    frame += 1
    finally:
        proc.terminate()


asyncio.run(main())
