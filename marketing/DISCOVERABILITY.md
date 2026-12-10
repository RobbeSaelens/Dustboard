# Discoverability research (Phase 6)

Researched 2026-12-10. Everything below is a draft for the owner: **nothing was submitted, posted or registered.** "Unverified" marks what could not be read from here (Reddit blocks automated access, including through the browser tool, so every subreddit rule below must be read by you in the sidebar before posting).

## 1. Where Dustboard stands

- First release v0.4.0 on 2026-12-08, repository created 2026-12-07. Today it is days old, with 0 stars.
- Verified working on one robot (SKU Y351040). See [docs/COMPATIBILITY.md](../docs/COMPATIBILITY.md).
- The Raspberry Pi path has not been run on real hardware.

Most curated lists below have age or maturity rules that Dustboard cannot meet yet. The honest plan is to build evidence first (a Pi report, compatibility reports, a few weeks of releases) and submit later, not to push now.

## 2. What makes it different (checked)

| Project | What it is | Relation to Dustboard |
|---|---|---|
| [Home Assistant core "iRobot Roomba"](https://www.home-assistant.io/integrations/roomba/) | Local integration. Docs list s9+, 980, 960, 890, Combo Essential, Braava jet m6 as tested and say some models (j7) do not give their password locally. | Not for cloud-only Prime / V4 robots, and it is an integration, not a dashboard. |
| [Roomba+ (`ha_roomba_plus`, HACS)](https://community.home-assistant.io/t/custom-integration-roomba-plus/1011112) | HACS integration by the maintainer of roombapy-prime. A community post says 4.0.0 supports V4 / Prime through the iRobot cloud (maturity not verified). | Home Assistant entities, not a standalone web dashboard. Complementary: Dustboard's MQTT bridge is a different path. |
| [roombapy-prime](https://github.com/johnnyh1975/roombapy-prime) | Python client for Prime / V4 cloud robots. Dustboard depends on it. Its maintainer collects field reports (for example SKUs Y351020 and W155020 passed its validator). | A library, not an app. A source of compatibility evidence and the most natural friendly contact. |
| [dorita980](https://www.npmjs.com/package/dorita980) / rest980 | Node library and REST wrapper, mainly local protocol. | Libraries again; no dashboard found. |
| [Valetudo](https://github.com/Hypfer/Valetudo) | Web dashboard for other brands (Roborock, Xiaomi). | Shows demand for this kind of dashboard; different robots. |

A few web searches on 2026-12-10 found no other self-hosted dashboard for iRobot Prime / V4 robots. That is a positioning claim worth repeating only as "I could not find another", never "the only one".

One-line positioning that is true today: *A self-hosted web dashboard for iRobot Prime / V4 Roombas that go through iRobot's cloud: live map, room cleaning, schedules, statistics and an optional Home Assistant (MQTT) bridge.*

## 3. Search phrases (no volume data)

No keyword tool was available, so these are unmeasured phrases to use naturally in headings and descriptions, not targets:

- roomba dashboard / roomba web dashboard / self-hosted roomba
- roomba live map / roomba room cleaning from computer
- roomba v4 / roomba prime / irobot cloud-only robot dashboard
- roomba home assistant mqtt / roomba mqtt bridge
- open source roomba app / alternative to the iRobot app
- roomba raspberry pi

Already covered by the README title line, PyPI summary, topics (13 now) and the Quick start. Do not stuff them anywhere else.

## 4. Directories and lists

| Place | Submit via | Requirements (source) | Qualifies today? | Account |
|---|---|---|---|---|
| [awesome-selfhosted](https://github.com/awesome-selfhosted/awesome-selfhosted-data/blob/master/CONTRIBUTING.md) | Pull request to `awesome-selfhosted-data` (a `software/*.yml` file) | First release more than 4 months old, actively maintained, working install docs, not listed elsewhere. | **No. Earliest 2027-04-08** (4 months after v0.4.0). | GitHub |
| [awesome-home-assistant](https://github.com/frenck/awesome-home-assistant/blob/main/.github/CONTRIBUTING.md) | One PR per link | Repo at least 6 months old, pushed in the last 18 months, README at root, OSI licence; "widely recommended", not self-promotion (CI flags author = repo owner). Soft warning under 10 stars. HACS-installable for integrations. | **No. Earliest 2027-06-07**, and it is not a HACS integration, so it probably belongs in a minor section. Low priority. | GitHub |
| [awesome-python](https://github.com/vinta/awesome-python/blob/master/CONTRIBUTING.md) | PR | Tools Python developers use in their Python work, stable (not beta), up to 5 per use case. | **No.** Dustboard is an end-user app, not a developer tool. Skip. | GitHub |
| [AlternativeTo](https://alternativeto.net/faq) | Sign in, "Suggest new application", or add as an alternative on the iRobot app's page | Platforms, licence, description, tags; reviewed before it goes live. No open-source-only rule found. | **Yes**, nothing seen blocks it. Do it when a compatibility report or two exist. | Yes |
| [selfh.st](https://selfh.st/) | Newsletter and app directory | **Unverified:** the submit page could not be read. | Unknown. Look at the site yourself first. | Unknown |
| Home Assistant community forum, "Share your Projects" | New topic | **Unverified** (category rules not readable here). Read the forum guidelines first. | Probably, as a technical post about the MQTT bridge. See section 6. | Yes |
| [roombapy-prime issues](https://github.com/johnnyh1975/roombapy-prime) | Friendly note to the maintainer | Their README collects field reports. | Yes, as courtesy: tell the maintainer an app built on it exists, thank them, and ask whether a "projects using it" mention fits. No promotion. | GitHub |
| GitHub topic pages | Done: the 13 topics | | Done | |

Do not use paid directories, fake reviews or star exchanges (also against the plan).

## 5. Show HN

[Show HN rules](https://news.ycombinator.com/showhn.html) (read today): it must be something people can try, non-trivial, made by you and discussed by you, without signups; do not ask friends to upvote; "Foo 1.3.1 is out" is not enough.

Problem: HN readers cannot try Dustboard without an iRobot Prime / V4 robot and account, so "try it" fails for most of them. Two fixes, both need your approval because the first changes the application:

1. **A demo mode** (`dustboard --demo`) built on `tools/demo_server.py`, so anyone can open the dashboard in a minute without a robot. It would also help Reddit posts, AlternativeTo and the README. Suggested before any HN post.
2. Or post only after several owner reports exist and the post says clearly that a robot is required.

Suggested title: *Show HN: Dustboard, a self-hosted dashboard for iRobot Roombas that only work through the cloud*. Do not post before the Raspberry Pi path is verified.

## 6. Reddit (all rules unverified: read each sidebar)

| Subreddit | What I could confirm | Notes |
|---|---|---|
| r/selfhosted | A moderator update (April 2026) added a weekly **New Project Megathread** (each Friday) as the home for projects younger than three months; posters should say if AI was involved and follow the self-promotion rules; the old wiki asks you to declare your affiliation. A guide also mentions flaired weekly slots. | Dustboard is a new project, so the megathread is the likely route. Be open that AI helped write it if it did, and that you are the author. |
| r/homeassistant | Nothing confirmed. | Only post if the MQTT / Home Assistant angle is the point. Expect flair rules. |
| r/roomba | Nothing confirmed; the community has third-party-app and parts posts. | The best audience (owners), but check whether links to your own project are allowed. Prime / V4 owners are the target. |
| r/raspberry_pi | Nothing confirmed. | Only after the Pi install is verified; frame as "a Roomba dashboard on a Pi". |
| r/Python | Nothing confirmed. | Weak fit: end-user app. Better only for a technical write-up (asyncio, cloud MQTT) if one exists. |

General rules to keep: disclose you are the author, one tailored post per place with real screenshots, ask for compatibility reports, never ask for upvotes, never post the same text everywhere, reply to every comment.

## 7. Suggested order and dates

1. **Now:** wait. Verify the Raspberry Pi path. Get at least one other robot report. Optionally build demo mode.
2. **Next 2 to 4 weeks:** friendly note to the roombapy-prime maintainer; AlternativeTo listing; compatibility invitation in your own Discussions.
3. **When a Pi report and one or two other-robot reports exist:** r/selfhosted megathread, then r/roomba (after reading its rules), then a Home Assistant community project post.
4. **Show HN** only with a demo mode or several reports.
5. **2027-04-08 or later:** awesome-selfhosted, if the project is still actively maintained. **2027-06-07 or later:** reconsider awesome-home-assistant.

## 8. What I need from you

- Read the five subreddit sidebars and the Home Assistant forum guidelines (they cannot be read from here), or paste them and I will compare them with the drafts.
- Decide whether to build demo mode.
- Approve each submission before it happens. The awesome-selfhosted repository also asks that submissions are written and sent by a person, so its entry would have to be yours, not mine.
