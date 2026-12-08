"""The status-bar window of `dustboard menubar`. Needs `rumps` (pip install "dustboard[menubar]"), macOS only.

All decisions (titles, which items are on, HTTP, Keychain) live in `menubar.py` and are tested there;
this file only wires them to the menu. Every network call and every Keychain access runs on a worker
thread. The menu is only touched from rumps' own timer (`apply`), on the main thread: workers leave
their result in `latest` or queue a message in `notices`, and `apply` shows it.
"""

from __future__ import annotations

import threading
import webbrowser

from . import menubar as mb


def run(base_url: str) -> None:
    import rumps

    client = mb.DustboardClient(base_url, mb.KeychainStore(base_url))
    latest: dict = {"state": None, "error": None, "stamp": 0}
    notices: list[tuple[str, str]] = []              # (kind, text): "alert" or "note", shown by apply()
    lock = threading.Lock()
    busy = threading.Lock()

    def fetch() -> None:
        if not busy.acquire(blocking=False):         # one request at a time
            return
        try:
            try:
                state, error = client.state(), None
            except mb.AuthRequired:
                state, error = None, "auth"
            except mb.Unreachable as exc:
                state, error = None, str(exc)
            except Exception as exc:                 # never let a worker die and leave the menu stale
                state, error = None, f"Unexpected error: {exc}"
            with lock:
                latest.update(state=state, error=error, stamp=latest["stamp"] + 1)
        finally:
            busy.release()

    def in_background(fn, *args) -> None:
        threading.Thread(target=fn, args=args, daemon=True).start()

    def notify(kind: str, text: str) -> None:
        with lock:
            notices.append((kind, text))

    def send(name_fn, label, confirm=None):
        def handler(_):
            if confirm and not rumps.alert("Dustboard", confirm, ok=label, cancel="Cancel"):
                return
            name = name_fn() if callable(name_fn) else name_fn

            def work():
                try:
                    if not client.command(name):
                        notify("note", f"{label}: the robot did not confirm it. Check Dustboard.")
                except mb.AuthRequired:
                    pass                             # the next refresh shows "Not signed in"
                except mb.Unreachable as exc:
                    notify("note", f"{label} failed: {exc}")
                except Exception as exc:
                    notify("note", f"{label} failed: {exc}")
                fetch()
            in_background(work)
        return handler

    def login_worker(code: str) -> None:
        try:
            client.login(code)
        except mb.LoginRefused as exc:
            notify("alert", f"Sign-in failed: {exc}")
        except mb.Unreachable as exc:
            notify("alert", str(exc))
        except Exception as exc:
            notify("alert", f"Sign-in failed: {exc}")
        fetch()

    def sign_in(_=None) -> None:
        win = rumps.Window("Enter your Dustboard access code. It is only sent to " + base_url + ".", "Dustboard sign-in",
                           ok="Sign in", cancel="Cancel", secure=True, dimensions=(260, 24))
        reply = win.run()
        if not reply.clicked:
            return
        code = reply.text.strip()
        if not code:                                 # an empty try would only use up the 5-a-minute limit
            rumps.alert("Dustboard", "Enter the access code first.")
            return
        in_background(login_worker, code)            # the window stays responsive while this runs

    def sign_out(_) -> None:
        def work():
            if not client.logout():
                notify("alert", "Could not remove the saved sign-in from the Keychain. Delete 'dustboard-menubar' in Keychain Access.")
            fetch()
        in_background(work)

    app = rumps.App("Dustboard", title="—", quit_button=None)
    status = rumps.MenuItem("Waiting for Dustboard…")
    battery = rumps.MenuItem("")
    handlers = {
        "clean": send("start", "Clean", "Start a whole-house clean now?"),
        "pause": send(lambda: mb.pause_command(latest["state"]), "Pause"),
        "dock": send("dock", "Dock"),
        "find": send("find", "Find"),
    }
    items = {key: rumps.MenuItem(key.capitalize(), callback=fn) for key, fn in handlers.items()}
    signin = rumps.MenuItem("Sign in…", callback=sign_in)
    signout = rumps.MenuItem("Sign out", callback=sign_out)
    app.menu = [status, battery, None, *items.values(), None,
                rumps.MenuItem("Open Dustboard", callback=lambda _: webbrowser.open(base_url + "/")),
                signin, signout, None, rumps.MenuItem("Quit", callback=lambda _: rumps.quit_application())]
    shown = {"stamp": -1, "error": None}

    def apply(_) -> None:
        with lock:
            snap, queued = dict(latest), list(notices)
            notices.clear()
        if snap["stamp"] != shown["stamp"]:
            shown["stamp"] = snap["stamp"]
            state, error = snap["state"], snap["error"]
            app.title = mb.title_for(state, error)
            lines = mb.status_lines(state, error) + ["", ""]
            status.title, battery.title = lines[0], lines[1]
            can = mb.available(state)
            for key, item in items.items():
                item.set_callback(handlers[key] if can[key] else None)
            items["pause"].title = "Resume" if mb.pause_command(state) == "resume" else "Pause"
            signed_in = state is not None            # no Keychain access here: this runs on the main thread
            signin.set_callback(sign_in if error == "auth" else None)
            signout.set_callback(sign_out if signed_in else None)
            was, shown["error"] = shown["error"], error
            if error == "auth" and was != "auth":    # first start, or the session ended (new code, 30 days): ask again
                queued.append(("prompt", ""))
        for kind, text in queued:
            if kind == "prompt":
                sign_in()
            elif kind == "alert":
                rumps.alert("Dustboard", text)
            else:
                rumps.notification("Dustboard", "", text)
        in_background(fetch)

    rumps.Timer(apply, 5).start()
    in_background(fetch)
    app.run()
