"""The status-bar window of `dustboard menubar`. Needs `rumps` (pip install "dustboard[menubar]"), macOS only.

All decisions (titles, which items are on, HTTP, Keychain) live in `menubar.py` and are tested there;
this file only wires them to the menu. Every network call and every Keychain access runs on a worker
thread. The menu is only touched from rumps' own timer (`Helper.apply`), on the main thread: workers
leave their result in `latest` or queue a message in `notices`, and `apply` shows it.

The window never opens a sign-in prompt by itself (a local program squatting on the port could then
harvest the code); it opens only when you choose "Sign in…".
"""

from __future__ import annotations

import json
import threading
import time
import traceback
import webbrowser

from . import menubar as mb

STALE_AFTER = 20.0     # seconds without a finished poll: the menu stops offering actions
POLL_EVERY = 5


def _background(fn, *args) -> None:
    threading.Thread(target=fn, args=args, daemon=True).start()


class Helper:
    def __init__(self, rumps, client: mb.DustboardClient, base_url: str, clock=time.monotonic, spawn=_background, open_url=webbrowser.open):
        self.rumps, self.client, self.base_url = rumps, client, base_url
        self.clock, self.spawn, self.open_url = clock, spawn, open_url
        self.latest: dict = {"state": None, "error": None, "stamp": 0, "at": clock()}
        self.notices: list[tuple[str, str]] = []            # ("alert" | "note", text), shown by apply()
        self.lock = threading.Lock()
        self.busy = threading.Lock()
        self.shown_stamp = -1
        r = rumps
        self.app = r.App("Dustboard", title="—", quit_button=None)
        self.app.serializer = json                          # rumps' default would unpickle notification data
        self.status, self.battery = r.MenuItem("Waiting for Dustboard…"), r.MenuItem("")
        self.handlers = {
            "clean": self.sender("start", "Clean", "Start a whole-house clean now?"),
            "pause": self.sender(lambda: mb.pause_command(self.latest["state"]), "Pause"),
            "dock": self.sender("dock", "Dock"),
            "find": self.sender("find", "Find"),
        }
        self.items = {key: r.MenuItem(key.capitalize(), callback=fn) for key, fn in self.handlers.items()}
        self.signin = r.MenuItem("Sign in…", callback=self.sign_in)
        self.signout = r.MenuItem("Sign out", callback=self.sign_out)
        self.app.menu = [self.status, self.battery, None, *self.items.values(), None,
                         r.MenuItem("Open Dustboard", callback=lambda _: self.open_url(base_url + "/")),
                         self.signin, self.signout, None, r.MenuItem("Quit", callback=lambda _: r.quit_application())]

    # ----- worker side (never touches the menu) -----
    def notify(self, kind: str, text: str) -> None:
        with self.lock:
            self.notices.append((kind, text))

    def fetch(self) -> None:
        if not self.busy.acquire(blocking=False):           # one request at a time
            return
        try:
            try:
                state, error = self.client.state(), None
            except mb.AuthRequired:
                state, error = None, "auth"
            except mb.Unreachable as exc:
                state, error = None, str(exc)
            except Exception:                               # never let a worker die and leave the menu stale
                traceback.print_exc()
                state, error = None, "Unexpected problem in the helper (see its terminal output)"
            with self.lock:
                self.latest.update(state=state, error=error, stamp=self.latest["stamp"] + 1, at=self.clock())
        finally:
            self.busy.release()

    def sender(self, name_fn, label, confirm=None):
        def handler(_):
            if confirm and not self.rumps.alert("Dustboard", confirm, ok=label, cancel="Cancel"):
                return
            name = name_fn() if callable(name_fn) else name_fn
            self.spawn(self._send, name, label)
        return handler

    def _send(self, name: str, label: str) -> None:
        try:
            if not self.client.command(name):
                self.notify("note", f"{label}: the robot did not confirm it. Check Dustboard.")
        except mb.AuthRequired:
            self.notify("note", f"{label}: your Dustboard session ended. Choose “Sign in…” in the menu.")
        except mb.Unreachable as exc:
            self.notify("note", f"{label} failed: {exc}")
        except Exception:
            traceback.print_exc()
            self.notify("note", f"{label} failed (see the helper's terminal output)")
        self.fetch()

    def _login(self, code: str) -> None:
        try:
            self.client.login(code)
        except mb.LoginRefused as exc:
            self.notify("alert", f"Sign-in failed: {exc}")
        except mb.Unreachable as exc:
            self.notify("alert", str(exc))
        except Exception:
            traceback.print_exc()
            self.notify("alert", "Sign-in failed (see the helper's terminal output)")
        self.fetch()

    def _logout(self) -> None:
        if self.client.logout() == "failed":
            self.notify("alert", "Could not remove the saved sign-in from the Keychain. Delete 'dustboard-menubar' in Keychain Access.")
        self.fetch()

    # ----- menu side (main thread) -----
    def sign_in(self, _=None) -> None:
        r = self.rumps
        win = r.Window(f"Enter your Dustboard access code. It is only sent to {self.base_url}.", "Dustboard sign-in",
                       ok="Sign in", cancel="Cancel", secure=True, dimensions=(260, 24))
        reply = win.run()
        if not reply.clicked:
            return
        if not reply.text:                                   # an empty try would only use up the 5-a-minute limit
            r.alert("Dustboard", "Enter the access code first.")
            return
        self.spawn(self._login, reply.text)                  # not stripped: the web page does not strip either

    def sign_out(self, _=None) -> None:
        self.spawn(self._logout)

    def render(self, state, error) -> None:
        self.app.title = mb.title_for(state, error)
        lines = mb.status_lines(state, error) + ["", ""]
        self.status.title, self.battery.title = lines[0], lines[1]
        can = mb.available(state)
        for key, item in self.items.items():
            item.set_callback(self.handlers[key] if can[key] else None)
        self.items["pause"].title = "Resume" if mb.pause_command(state) == "resume" else "Pause"
        self.signin.set_callback(self.sign_in if error == "auth" else None)
        self.signout.set_callback(self.sign_out if self.client.has_session else None)   # memory only: no Keychain on this thread

    def apply(self, _=None) -> None:
        with self.lock:
            snap, queued = dict(self.latest), list(self.notices)
            self.notices.clear()
        try:
            if snap["stamp"] != self.shown_stamp:
                state, error = snap["state"], snap["error"]
                if self.clock() - snap["at"] > STALE_AFTER:  # a hung request must not leave old actions switched on
                    state, error = None, "Dustboard did not answer in time"
                try:
                    self.render(state, error)
                except Exception:
                    traceback.print_exc()
                    self.render(None, "Unexpected answer from Dustboard")
                self.shown_stamp = snap["stamp"]
            elif self.clock() - snap["at"] > STALE_AFTER:
                self.render(None, "Dustboard did not answer in time")
            for kind, text in queued:
                try:
                    if kind == "alert":
                        self.rumps.alert("Dustboard", text)
                    else:
                        self.note(text)
                except Exception:
                    traceback.print_exc()
        finally:
            self.spawn(self.fetch)

    def note(self, text: str) -> None:
        try:
            self.rumps.notification("Dustboard", "", text)   # depends on macOS notification delivery
        except Exception:
            traceback.print_exc()
            self.rumps.alert("Dustboard", text)


def run(base_url: str) -> None:
    import rumps

    helper = Helper(rumps, mb.DustboardClient(base_url, mb.KeychainStore(base_url)), base_url)
    rumps.Timer(helper.apply, POLL_EVERY).start()
    helper.spawn(helper.fetch)
    helper.app.run()
