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
