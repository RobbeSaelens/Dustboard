import importlib.util
import re
import tomllib
from pathlib import Path

from dustboard import __version__

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("release_notes", ROOT / "tools" / "release_notes.py")
release_notes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release_notes)

LOG = "# Changelog\n\n## 0.2.0 - 2026-01-02\nSummary two.\n\n### Added\n- two\n\n## 0.1.0 - 2026-01-01\nSummary one.\n\n### Added\n- one\n"


def test_notes_are_the_changelog_section_of_that_version():
    notes = release_notes.notes_for("0.2.0", LOG)
    assert notes.startswith("Summary two.") and "## Added" in notes and "- two" in notes
    assert "Summary one" not in notes and "0.1.0" not in notes


def test_a_version_without_an_entry_stops_the_release():
    try:
        release_notes.notes_for("9.9.9", LOG)
    except SystemExit as exc:
        assert "9.9.9" in str(exc)
    else:
        raise AssertionError("expected a stop")


def test_one_version_everywhere():
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    top = re.search(r"^## (\d+\.\d+\.\d+)", (ROOT / "dustboard" / "docs" / "CHANGELOG.md").read_text(), re.M).group(1)
    assert pyproject == __version__ == top, "pyproject, dustboard.__version__ and the newest changelog entry must match"
    assert release_notes.notes_for(__version__, (ROOT / "dustboard" / "docs" / "CHANGELOG.md").read_text()).strip()


def test_the_release_workflow_checks_what_this_test_checks():
    wf = (ROOT / ".github" / "workflows" / "release.yml").read_text()
    for needed in ('tags: ["v*"]', "tools/release_notes.py", "docker/build-push-action", "linux/amd64,linux/arm64", "gh release create", "PUBLISH_PYPI"):
        assert needed in wf
    assert "id-token: write" in wf and wf.count("contents: write") == 1                    # only the release job may write to the repository


def test_readme_links_work_outside_github():
    """PyPI shows the README on its own page, where relative images and links point nowhere."""
    text = (ROOT / "README.md").read_text()
    assert not re.findall(r'src="(?!https://)', text), "use absolute image URLs in README.md"
    assert not re.findall(r"\]\((?!https://|#|mailto:)", text), "use absolute links in README.md"
