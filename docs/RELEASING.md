# Releasing Dustboard

A release is a git tag. Everything else is automatic.

1. **Pick the version.** New features raise the middle number (0.4.0 to 0.5.0), fixes the last (0.4.0 to 0.4.1).
2. **Write the changelog first.** Add `## x.y.z - YYYY-MM-DD` at the top of `dustboard/docs/CHANGELOG.md` with a short summary and
   the groups (Added, Changed, Fixed, Security). The in-app changelog and the GitHub release notes both come from this file.
3. **Bump the version** in `dustboard/__init__.py` and `pyproject.toml` (a test fails if they differ from each other or from the changelog).
4. **Check locally:** `ruff check . && pytest -q`.
5. **Tag and push:**
   ```
   git tag v0.4.0
   git push origin main v0.4.0
   ```

The release workflow (`.github/workflows/release.yml`) then:
- checks that the tag, the package version and the newest changelog entry agree, and runs lint and tests;
- builds the wheel and checks that the web pages, docs and features are inside it;
- builds and publishes the Docker image for amd64 and arm64 to `ghcr.io/<owner>/dustboard` (tags `x.y.z` and `latest`);
- creates the GitHub release with the wheel and source package attached and the changelog text as its notes;
- publishes to PyPI only if the repository variable `PUBLISH_PYPI` is `true` (add a trusted publisher on pypi.org first).

Running installs notice the new release within four hours (the dot on the version number in the top bar).

## One-time setup on GitHub
- Create the repository `RobbeSaelens/Dustboard` (or change `REPO` in `dustboard/__init__.py`, the project links in `pyproject.toml`,
  and the image name in `docker-compose.yml`).
- Settings, Actions, General: allow workflows to read and write (the release job needs `contents: write`).
- After the first image is published, set its visibility to public under the package's settings so `docker compose pull` works without a login.

## Publishing to PyPI (optional, once)

PyPI (pypi.org) is the public package index. With Dustboard on it, people install with `pipx install dustboard` and update with
`pipx upgrade dustboard`. Everything else (Docker, the GitHub release files, installing from the project folder) works without it.
The release workflow already has a `pypi` job; it stays skipped until you do this:

1. **Check the name is free:** https://pypi.org/project/dustboard/ should show "404 Not Found" (it did on 2026-12-08).
2. **Create a PyPI account** at pypi.org and turn on two-factor sign-in (required).
3. **Add a pending trusted publisher** on PyPI: Your account, Publishing, "Add a new pending publisher", with:
   - PyPI project name: `dustboard`
   - Owner: `RobbeSaelens`
   - Repository name: `Dustboard`
   - Workflow name: `release.yml`
   - Environment name: `pypi`

   Trusted publishing lets GitHub publish without a password or API token.
4. **Create the environment on GitHub:** repository Settings, Environments, New environment, named `pypi`.
5. **Switch the job on:** repository Settings, Secrets and variables, Actions, Variables, new variable `PUBLISH_PYPI` with value `true`.
6. **Release a new version** (a new tag, for example `v0.4.1`). The `pypi` job then uploads the package. Do not re-push an existing tag.
7. **Check it:** `pipx install dustboard` in a clean shell, then `dustboard --version`.

Things to know:
- A version on PyPI cannot be replaced or re-uploaded; you can only publish a newer one, so the first upload should be a clean release.
- The package page shows the README, the licence and the project links from `pyproject.toml`.
- The optional push feature installs with `pipx install "dustboard[push]"`.
- To stop publishing to PyPI later, set `PUBLISH_PYPI` to `false` or delete the variable.


## README on PyPI

PyPI shows `README.md` outside GitHub, so images and links in it must be absolute `https://` URLs (images from `raw.githubusercontent.com`, pages from `github.com/.../blob/main`). A test enforces this.

## Before tagging

Read the manual sections for everything in the new changelog entry and confirm they match the app. `pytest` checks the structure, not whether the sentences are true.
