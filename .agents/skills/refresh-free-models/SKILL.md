---
name: refresh-free-models
description: Refresh the Free AI Models directory data by fetching the current free models through scripts/update_models.py, then automatically commit and push the updated project to GitHub's main branch. Use whenever the user asks to update, refresh, re-fetch, or sync free AI model data, regenerate data/models.json or data/models.csv, refresh the model list before uploading or pushing the project to GitHub, or run the model updater script.
---

# Refresh Free AI Models data and push to GitHub

Run the project's updater so the site's data files reflect the current free `:free` models, then automatically commit and push `main` to GitHub.

## Credentials

`scripts/update_models.py` reads these from the git-ignored `.env` in the project root (or the process environment):

- `OMNIROUTE_BASE_URL` — default `http://localhost:20128/v1`
- `OMNIROUTE_API_KEY` — the catalog API key

The push helper also reads from `.env`:

- `GITHUB_EMAIL` — commit author email
- `GITHUB_USERNAME` — GitHub username
- `GITHUB_TOKEN` — GitHub personal access token
- `GITHUB_REPO` — repository name (remote is `https://github.com/<username>/<repo>.git`)
- `GITHUB_REMOTE_URL` — optional full remote URL override

Never write API keys or tokens into tracked files, this skill, commit messages, or chat output. Keep `.env` git-ignored and preserve any existing keys in it. The push helper passes the token through a temporary `GIT_ASKPASS` helper, never through the remote URL or `.git/config`.

## Steps

1. Confirm the project root contains `scripts/update_models.py` and `data/`, and that `.env` is listed in `.gitignore`.

2. Run the updater from the project root:

   ```bash
   python3 scripts/update_models.py
   ```

   It calls `<OMNIROUTE_BASE_URL>/models`, keeps model IDs containing `:free`, strips the provider prefix and `:free` suffix, deduplicates, and atomically writes:
   - `data/models.json` — raw JSON data
   - `data/models.js` — embedded copy used when the site is opened from `file://` or when the JSON fetch fails
   - `data/models.csv` — spreadsheet copy

   If the request fails, stop and report the error. Check that OmniRoute is running and that `OMNIROUTE_BASE_URL` / `OMNIROUTE_API_KEY` in `.env` are correct. Use `--base-url` or `--api-key` only as one-off overrides; prefer `.env`.

3. Verify all three files were updated and contain models:

   ```bash
   python3 - <<'PY'
   import json
   from pathlib import Path

   data = json.loads(Path("data/models.json").read_text())
   print("generated_at:", data["generated_at"])
   print("free models:", data["count"], "of", data["total_fetched"], "fetched")
   print("providers:", ", ".join(data.get("providers", [])))
   for name in ("data/models.json", "data/models.js", "data/models.csv"):
       p = Path(name)
       print(name, "exists" if p.exists() else "MISSING", p.stat().st_size if p.exists() else 0, "bytes")
   PY
   ```

   Confirm `generated_at` is current and `count` is greater than zero. If `count` is 0, tell the user and do **not** commit or push.

4. Commit and push to GitHub `main` automatically (the user asked the skill to push after each refresh; do not wait for a separate confirmation):

   ```bash
   python3 .agents/skills/refresh-free-models/scripts/push_to_github.py
   ```

   The helper:
   - initialises git on branch `main` and adds `origin` on the first run if needed;
   - configures `user.name` / `user.email` locally from `.env`;
   - stages all non-ignored project changes (data files, site files, skill) — `.env`, `.venv/`, caches and temp files stay ignored;
   - refuses to proceed if `.env` is not git-ignored or if the token appears in staged changes;
   - commits only when there are staged changes (`chore: refresh free models data`, or `Initial Free AI Models site` for the first commit);
   - pushes `main` to `origin` using credentials from `.env`.

   If the push fails (auth, network, rejected update), report the error clearly and do not hide it. Do not force-push.

5. Report the result to the user:
   - number of free models, providers, and the refresh date (from `generated_at`);
   - the commit hash and confirmation that `main` was pushed to the GitHub repository;
   - if GitHub Pages is enabled for the repository, note that it will serve the updated data after the push is deployed.

## Notes

- Do not edit `data/models.*` by hand; rerun the updater instead.
- The site displays only the refresh date (not the time), and the public pages must not mention OmniRoute or any catalog provider branding.
- Never commit `.env`; it holds the catalog API key and the GitHub token.
- If the user asks to refresh and then deploy, this skill already handles the commit and push to `main`.
