# Launch audit (Phase 1)

Date: 2026-12-10. Version audited: 0.6.5 (GitHub release, PyPI and `main` agree). Every statement below was checked against the repository, the GitHub API or the PyPI JSON; "unverified" marks what could not be checked from here.

## 1. Current state

| Area | State |
|---|---|
| Product | Unofficial, self-hosted dashboard for iRobot Prime / V4 cloud robots: live map and position, room cleaning, schedules, history and statistics, presets, Home Assistant (MQTT bridge), ntfy / Telegram / Discord / push notifications, Dutch and English, PWA, macOS menu-bar helper. |
| Install paths that exist | Docker / Docker Compose (published GHCR image), pipx, pip, project folder, Raspberry Pi script (`install_pi.sh`), login service (launchd / systemd). |
| Python | `>=3.11`; CI runs 3.11 and 3.13; Docker image on 3.15. |
| Quality | 360 tests, ruff clean, CI on every push, tag-triggered release pipeline (verify, build, Docker, GitHub release, PyPI trusted publishing behind a reviewer approval). |
| GitHub | Public, MIT, 9 topics, social preview uploaded, bug and feature templates, PR template, SECURITY.md, PRIVACY.md, CONTRIBUTING.md, Dependabot, branch protection. Community health score 85%: no code of conduct. 0 stars, 0 forks, Discussions off, no external issues yet. |
| Traffic (14 days, GitHub) | 43 views, 23 unique. No referrer data was read. |
| PyPI | 0.6.1 to 0.6.5 published; project links present; licence expression `MIT`; **no classifiers**. |
| Docs | README (306 lines, long), manual (in-app and in the wheel), changelog, Home Assistant, install-as-app, trails, developing, releasing. |

## 2. Compatibility matrix (evidence only)

| Robot | Status | Evidence |
|---|---|---|
| iRobot SKU Y351040 (Prime / V4 family) | **Works**, used daily | The maintainer's own robot; README says it was developed on this one. |
| Other Prime / V4 robots | **Untested** | Code accepts the Prime family (`is_prime_sku` in the cloud library) but no other model has been reported. |
| "Classic" robots (older, local MQTT) | **Not supported** | Setup wizard says so; README and manual state it. |
| Firmware | Unknown | No firmware version is recorded anywhere. The README notes newer firmware turned local control off, hence the cloud route. |

| Platform | Status | Evidence |
|---|---|---|
| macOS (pipx + launchd) | Works | Maintainer's daily setup. |
| Docker on Linux | Built and published by CI; run on a real NAS or Pi: unverified | |
| Raspberry Pi (`install_pi.sh`) | Script and docs exist; **never run on a real Pi** | Pending: the maintainer is about to flash one. |
| Windows | Not supported (no service installer; restart button hidden) | |

## 3. Problems found

| # | Problem | Priority |
|---|---|---|
| 1 | Only one robot model has ever been tested, and nothing invites others to report. No compatibility template, no public table. | Critical |
| 2 | The Raspberry Pi path (the main "always on" answer) is untested on hardware. | Critical |
| 3 | README is 306 lines and mixes product pitch, manual, internals and plans. The first screen explains what it is, but not who it is for or why to install. Install is at line 53. | High |
| 4 | Discussions are off; no Compatibility, Q&A or Show-your-setup place. | High |
| 5 | Issue templates cover bug and feature only; no compatibility report or install problem template. | High |
| 6 | No `CODE_OF_CONDUCT.md`. | Medium |
| 7 | PyPI has no classifiers (Python versions, OS, topic, status), so filters and search miss the project. | Medium |
| 8 | Topics lack `mqtt`, `homeassistant`, `docker`, `robot-vacuum`. All four are true of the product. | Medium |
| 9 | No quick-start, troubleshooting or compatibility page outside the manual; the manual is good but not discoverable from search. | Medium |
| 10 | No demo GIF or video. Screenshots exist (dashboard, map, schedule, stats, phone). | Medium |
| 11 | Roadmap (`docs/PLAN.md`) is internal and unlabelled as public. | Low |
| 12 | No good-first-issue backlog; zero open issues. | Low |

Not problems (checked): README images are absolute `https://` URLs; no personal data in tracked files (`config.json`, `probe.json`, `backups/` in the working folder are git-ignored); the unofficial status and trademark line are stated.

## 4. Quick wins (no code, minutes each)

1. Add topics `mqtt`, `homeassistant`, `docker`, `robot-vacuum` (repo setting).
2. Add PyPI classifiers (Python 3.11 to 3.13, OS, `Topic :: Home Automation`, `Development Status :: 4 - Beta`) in `pyproject.toml`; takes effect with the next release.
3. Add `CODE_OF_CONDUCT.md` (Contributor Covenant 2.1).
4. Add the two missing issue templates (compatibility report, install problem) with a "no passwords, tokens or robot ids" warning.
5. Turn on Discussions with the categories in section 6 (repo setting; needs your approval).
6. Add a "Tested robots" table to the README, honest about the single model.

## 5. Potential blockers

- **Compatibility is the real limit.** With one tested robot, "supports Roomba V4" is only true as "reported working on Y351040". Claims must stay at that level until reports arrive.
- **One cloud connection per iRobot account.** A second Dustboard (or a tester's script) can kick the first; the docs must say so before people try a second install.
- **iRobot can change its cloud at any time** (already stated); this is the biggest long-term risk to users and to promotion.
- **Cloud library dependency** (`roombapy-prime`, one maintainer) was just bumped to 1.0.0 and has not been run against the real robot yet.
- **Trademark / "unofficial"**: keep the disclaimer on every asset; avoid iRobot logos in the social image and video.
- **Reddit / HN self-promotion rules** and a 0-star repo: launch posts land better after the Pi path is verified and a few real reports exist.
- **Windows users** will ask; the answer today is Docker.

## 6. Proposed sequence

1. **Verify the base (you):** flash the Pi, run `install_pi.sh`, confirm the 0.6.5 robot connection. Record results in the compatibility page.
2. **Repo hygiene (me, one PR):** this audit, `CODE_OF_CONDUCT.md`, two issue templates, classifiers, README trimmed to pitch, install and a tested-robots table (long reference stays in the manual).
3. **Docs (me, second PR):** `docs/QUICKSTART.md`, `docs/TROUBLESHOOTING.md`, `docs/COMPATIBILITY.md`, reusing manual text rather than duplicating it.
4. **Settings (needs your OK):** topics, Discussions with categories *Announcements, General, Questions and Help, Feature Requests, Show Your Setup, Roomba Compatibility*.
5. **Assets (me, drafts):** demo GIF and short video from the real app with the demo/sanitised data, in `marketing/assets/` (kept out of the PyPI package).
6. **Beta call (draft, you publish):** compatibility-report invitation for r/roomba and r/selfhosted, no secrets requested.
7. **Launch (drafts only, you publish):** `marketing/LAUNCH_CAMPAIGN.md`, `marketing/DISCOVERABILITY.md`, after steps 1 to 3 are done.
8. **Weekly loop:** a scheduled task writes a report every Monday to `~/dustboard-growth/weekly/`; it never publishes.

## 7. Needs your approval before anything leaves your computer

Pushing branches and opening PRs; repo settings (topics, Discussions); a 0.6.6 release (classifiers, restart button); every Reddit, HN, social, video and directory submission.
