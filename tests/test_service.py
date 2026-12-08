import plistlib
import subprocess
import sys

import pytest

from dustboard import service


class Recorder:
    def __init__(self, code=0):
        self.calls, self.code = [], code

    def __call__(self, args):
        self.calls.append(args)
        return subprocess.CompletedProcess(args, self.code, "", "boom" if self.code else "")


def test_launchd_file_keeps_it_running_and_logs(tmp_path):
    data = plistlib.loads(service.render_launchd(["/py thon", "-m", "dustboard"], {"DUSTBOARD_HOST": "0.0.0.0"}, tmp_path / "d.log"))
    assert data["ProgramArguments"] == ["/py thon", "-m", "dustboard"]
    assert data["RunAtLoad"] is True and data["KeepAlive"] is True
    assert data["EnvironmentVariables"] == {"DUSTBOARD_HOST": "0.0.0.0"}
    assert data["StandardOutPath"] == str(tmp_path / "d.log")


def test_launchd_file_without_env_has_no_env_block(tmp_path):
    assert "EnvironmentVariables" not in plistlib.loads(service.render_launchd(["x"], {}, tmp_path / "l"))


def test_systemd_unit_quotes_paths_with_spaces():
    unit = service.render_systemd(["/my dir/python", "-m", "dustboard"], {"DUSTBOARD_HOST": "0.0.0.0"})
    assert 'ExecStart="/my dir/python" -m dustboard' in unit
    assert "Environment=DUSTBOARD_HOST=0.0.0.0" in unit
    assert "Restart=always" in unit and "WantedBy=default.target" in unit


def test_lan_flag_and_home_become_environment(monkeypatch):
    monkeypatch.setenv("DUSTBOARD_HOME", "/data/x")
    assert service.environment(True) == {"DUSTBOARD_HOME": "/data/x", "DUSTBOARD_HOST": "0.0.0.0"}
    monkeypatch.delenv("DUSTBOARD_HOME")
    assert service.environment(False) == {}


def test_command_uses_the_running_python():
    assert service.command() == [sys.executable, "-m", "dustboard"]


@pytest.fixture
def fake_home(tmp_path, monkeypatch):
    monkeypatch.setattr(service.Path, "home", staticmethod(lambda: tmp_path))
    monkeypatch.setenv("DUSTBOARD_HOME", str(tmp_path / "cfg"))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    return tmp_path


def test_linux_install_status_uninstall(fake_home, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    run = Recorder()
    out = service.install(False, run=run)
    path = service.systemd_path()
    assert path.is_file() and "enable-linger" in out
    assert ["systemctl", "--user", "enable", "--now", "dustboard.service"] in run.calls
    assert "running" in service.status(run=run)
    assert "Removed" in service.uninstall(run=run) and not path.exists()
    assert "Not installed" in service.status(run=run)
    assert "Nothing to remove" in service.uninstall(run=run)


def test_macos_install_writes_agent(fake_home, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    run = Recorder()
    service.install(True, run=run)
    data = plistlib.loads(service.launchd_path().read_bytes())
    assert data["EnvironmentVariables"]["DUSTBOARD_HOST"] == "0.0.0.0"
    assert any(c[:2] == ["launchctl", "bootstrap"] for c in run.calls)


def test_a_failed_start_is_reported(fake_home, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    with pytest.raises(SystemExit) as exc:
        service.install(False, run=Recorder(code=5))
    assert "boom" in str(exc.value)


def test_other_systems_are_refused(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    with pytest.raises(SystemExit):
        service.install()
