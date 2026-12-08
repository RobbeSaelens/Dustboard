# Security

Dustboard is a small self-hosted app that holds a robot account password and can start a vacuum, so security reports are welcome.

**Report a problem privately** with GitHub's [private vulnerability report](https://github.com/RobbeSaelens/Dustboard/security/advisories/new). Please do not open a public issue for it. Include the version, how you installed it, and the steps to trigger it. You will get an answer within about a week.

Supported: the newest release only. Fixes ship as a new patch version with a changelog note.

What Dustboard already does (details in the README, Security section): access code stored as a scrypt hash, signed HttpOnly session cookie, rate limits on sign-in and the webhook, origin check on writes, one-time setup code on a fresh install, iRobot password kept in the system keychain or a private file and never in the settings file.

Out of scope: iRobot's cloud itself, and anyone who already has control of the computer Dustboard runs on.

What data Dustboard stores and who receives it: [PRIVACY.md](PRIVACY.md).
