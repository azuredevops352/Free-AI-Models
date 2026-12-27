---
name: refresh-free-models
description: Refresh the Free AI Models directory data by fetching the current model catalog, keeping only free models that pass the OmniRoute opencode OK test, then automatically committing and pushing the updated project to GitHub's main branch. Use whenever the user asks to update, refresh, re-fetch, or sync AI model data, regenerate data/models.json or data/models.csv, refresh the model list before uploading or pushing the project to GitHub, or run the model updater/test scripts.
---

# Refresh Free AI Models data and push to GitHub

Run the project's updater so the site's data files reflect the current model catalog, then automatically commit and push `main` to GitHub.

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

1. Confirm the project root contains `scripts/update_models.py`, `scripts/test_models.py`, and `data/`, and that `.env` is listed in `.gitignore`.

2. Refresh the free model list and run the OK test:

   ```bash
   # 2a. Write all free models (without the OK filter) so they can be tested.
   python3 scripts/update_models.py --skip-ok-filter

   # 2b. Test each free model listing (20s timeout, resumable).
   python3 scripts/test_models.py --workers 2

   # 2c. Filter to free models whose test result is OK and rebuild the site.
   python3 scripts/update_models.py
   ```

   `scripts/update_models.py` calls `<OMNIROUTE_BASE_URL>/models`, keeps only **free** models, uses `owned_by` as the provider and the canonical `root` ID as `model_id` (falling back to the raw ID with a leading provider prefix removed), records `context_length`, `max_input_tokens` and `max_output_tokens`, deduplicates identical rows, and atomically writes:
   - `data/models.json` — raw JSON data
   - `data/models.js` — embedded copy used when the site is opened from `file://` or when the JSON fetch fails
   - `data/models.csv` — spreadsheet copy
   - `data/changelog.json` — appended with added/removed models, providers and provider listings when the model set changes

   **Free model detection** (`is_free_model`):
   - model id's last path segment contains `free` — covers `:free`, `:free-low`, `:free[1m]`, `-free`, `/free`, `best-free`, `free-auto`, etc.
   - zero pricing (`prompt`/`input` = 0 and `completion`/`output` = 0)
   - explicit `free: true` / `isFree: true` / `is_free: true`, or a `free` tag
   - any positive price or explicit false free flag vetoes the model
   - models without reasoning/tool_calling/vision/thinking are skipped as before

   By default the updater then keeps only rows whose latest `data/model_tests.jsonl` record has `status: "ok"`. Use `--skip-ok-filter` to keep all free models, or `--results <path>` to use a different results file. If the results file is missing, the updater exits with an error instead of writing an untested list.

   **OK test** (`scripts/test_models.py`):
   - reads `data/models.json`, maps each `(provider, model_id)` row to the canonical `/v1/models` id (e.g. `combo` → `auto/best-free`, `duckduckgo-web` → `ddgw/...`), and runs:
     ```bash
     omniroute run opencode --model "<catalog-id>" -- run "reply OK"
     ```
   - runs in an isolated temp directory with a 20s timeout; OK requires exit code 0 and an `OK` response
   - writes/updates `data/model_tests.jsonl` with `provider`, `model_id`, `model_ref`, `status`, `duration_ms`, `error`, `tested_at`; it is resumable (existing keys are skipped). Use `--retest` or remove the results file for a clean run.
   - **Use `--workers 2`**; higher concurrency (e.g. 16) overloads OmniRoute and produces false timeouts. A full run over ~400 free models takes about 25–30 minutes.

   It then runs `scripts/build_seo.py`, which regenerates `models/*.html`, `providers/*.html`, `free-ai-models-with-*.html`, `changelog.html`, `sitemap.xml`, `robots.txt` and the static index blocks inside `index.html` and `models.html`. If the SEO rebuild fails, the updater prints a warning but still writes the data files.

   The updater also attaches `provider_url` to each model row from `data/provider_urls.json` — providers already in the mapping keep their URL, so new models from them inherit it automatically. If it prints:

   `Provider(s) without a website URL: <name>`

   that means a new provider has no known website yet. Do **not** guess the domain and do **not** use a Python script to search: use the **MCP free search** tool (`mcp__mcp-free-search__search`, or `mcp__mcp-free-search__ask` for a specific lookup) for each new provider name, confirm the official website from the results, then record it before committing:

   ```bash
   python3 scripts/find_provider_urls.py --set <provider>=https://example.com
   ```

   That updates `data/provider_urls.json`, patches `data/models.json` / `data/models.js` (including the `provider_url` on that provider's models) and rebuilds the model/provider/capability pages. Confirm the output says `Rebuilt model/provider/capability pages with the updated URLs.` and that the missing-provider check is clean (`python3 scripts/find_provider_urls.py --missing-only` prints nothing). Report every newly added provider URL to the user in the final result.

   Providers that genuinely have no public website (currently `combo`, an internal router combo) are listed under `no_website` in `data/provider_urls.json` so they are not reported on every refresh. Mark another one with `python3 scripts/find_provider_urls.py --no-website <provider>`; `--set <provider>=<url>` removes it from `no_website` if a site is later found. The script only stores/patches the mapping — the search itself always comes from the MCP free search tool.

   **Provider details (`data/providers.json`).** Every provider should have a curated entry in `data/providers.json`; the generator renders it as the provider-details table, per-provider base URLs/signup links/free limits on model pages, and working cURL “How to use” examples. After refreshing, check which providers are missing metadata:

   ```bash
   python3 - <<'PY'
   import json
   from pathlib import Path
   models = json.loads(Path("data/models.json").read_text())
   meta = json.loads(Path("data/providers.json").read_text())["providers"]
   print("Missing provider metadata:", sorted(set(models.get("providers", [])) - set(meta)))
   PY
   ```

   For every missing provider — and whenever re-checking an existing one — use the **MCP free search** tool (`mcp__mcp-free-search__search`, `mcp__mcp-free-search__ask`, or `mcp__mcp-free-search__exec` with `web.fetch`) to locate the provider's official site, docs, signup/API-keys page, and free-tier limits. Never use a Python scraper or guess a domain, base URL, or limit.

   Add or update the provider's entry in `data/providers.json` using a key that exactly matches the provider name in `data/models.json`. Required fields:

   - `display_name`, `website`, `base_url` (the OpenAI-compatible endpoint, including `/v1` where the provider's docs use it), `signup_url`, `docs_url`
   - `api_key_required`, `account_required`, `card_required`, `openai_compatible` — use `"yes"`, `"no"`, `"partial"`, or `"unknown"`
   - `free_limits`, `rate_limit`, `daily_limit` — exact figures only when stated by the provider's docs; otherwise `"unknown"` and explain in `notes`
   - `last_checked` — today's date in `YYYY-MM-DD`; update it only after re-verifying
   - `notes` and `sources` (the documentation URLs you used)

   Do **not** guess values: use `"unknown"` when a provider does not document something (for example, a provider whose signups have closed or a router with no public base URL). Wrap code-like terms such as `:free` in backticks so they render as `<code>`. Never put API keys, tokens, or account credentials in `data/providers.json`.

   After editing `data/providers.json`, run `python3 scripts/build_seo.py` (the updater does this automatically if you edited before running it) and check the provider page for the new base URL, signup link, limits, last-checked date, and cURL example. `data/providers.json` lives under `data/`, so the push helper publishes it with the site.

   **Provider and model logos.** After adding new providers or models, check for missing icons:

   ```bash
   python3 - <<'PY'
   import json
   from pathlib import Path

   models = json.loads(Path("data/models.json").read_text())
   providers = sorted(models.get("providers", []))
   p_icons = json.loads(Path("data/provider_icons.json").read_text()).get("icons", {}) if Path("data/provider_icons.json").is_file() else {}
   print("Missing provider logos:", sorted(set(providers) - set(p_icons)))

   m_cfg = json.loads(Path("data/model_icons.json").read_text()) if Path("data/model_icons.json").is_file() else {}
   rules = m_cfg.get("rules", [])
   fallback = sorted({
       m["model_id"]
       for m in models["models"]
       if not any(str(r.get("match", "")).lower() in m["model_id"].lower() and r.get("icon") for r in rules)
   })
   print("Models using generic fallback logo:", fallback)
   PY
   ```

   For every missing provider logo:
   - Find the provider's official website in `data/providers.json` (`website`) or `data/provider_urls.json`. Never guess a domain.
   - Download the provider's favicon/logo (prefer the site's own favicon; a favicon service such as Google S2 is acceptable, e.g. `https://www.google.com/s2/favicons?domain=<domain>&sz=64`).
   - Save it under `assets/provider-icons/<provider>.<ext>` (keep the real format: `.png`, `.jpg`, `.svg`, etc.).
   - Add `"<provider>": "assets/provider-icons/<provider>.<ext>"` to `data/provider_icons.json`.
   - If a provider has no website (`combo`), leave it out — the card falls back to the provider initial.

   For every model using the generic fallback:
   - Identify the model's vendor/family from the model ID (e.g. `deepseek`, `nvidia`/`nemotron`, `qwen`, `gemma`/`google`, `gpt-oss`/`openai`, `claude`/`anthropic`, `kimi`/`moonshot`, `minimax`, `mistral`, `glm`/`z-ai`, `grok`/`x-ai`, `cohere`, `llama`/`meta`, `liquid`/`lfm`, `poolside`/`laguna`, etc.).
   - Use an official vendor logo (check OmniRoute's bundled icons first at `/Users/vijay/.npm-global/lib/node_modules/omniroute/dist/public/providers/`, otherwise fetch the vendor's official favicon/logo). Save it under `assets/icons/<family>.<ext>`.
   - Add a rule to `data/model_icons.json`:
     ```json
     { "match": "<lowercase model-id substring>", "icon": "assets/icons/<family>.<ext>" }
     ```
     Keep specific matches before general ones. Leave `assets/icons/generic.svg` as the default fallback for truly unknown families; do not invent a vendor logo.
   - Never commit credentials or tokens; icons are static public assets only.

   After adding or changing logos, run `python3 scripts/build_seo.py` so the pre-rendered Directory cards, homepage showcase and Index list use the new icons. Verify with the snippet above that no provider logos are missing and check the paths in `data/provider_icons.json` / `data/model_icons.json` exist on disk.

   If the request fails, stop and report the error. Check that OmniRoute is running and that `OMNIROUTE_BASE_URL` / `OMNIROUTE_API_KEY` in `.env` are correct. Use `--base-url` or `--api-key` only as one-off overrides; prefer `.env`.

3. Verify the data and test results:

   ```bash
   python3 - <<'PY'
   import json, collections
   from pathlib import Path

   data = json.loads(Path("data/models.json").read_text())
   print("generated_at:", data["generated_at"])
   print("OK free models:", data["count"], "of", data["total_fetched"], "fetched")
   print("providers:", ", ".join(data.get("providers", [])))
   for name in ("data/models.json", "data/models.js", "data/models.csv"):
       p = Path(name)
       print(name, "exists" if p.exists() else "MISSING", p.stat().st_size if p.exists() else 0, "bytes")
   results = Path("data/model_tests.jsonl")
   if results.is_file():
       latest = {}
       for line in results.read_text().splitlines():
           if line.strip():
               r = json.loads(line)
               latest[(r.get("provider"), r.get("model_id"))] = r.get("status")
       print("test results:", collections.Counter(latest.values()))
   PY
   ```

   Confirm `generated_at` is current and `count` is greater than zero. Also confirm `data/providers.json` is valid JSON and covers every current provider (the missing-provider check above should print an empty list unless a new provider still needs research). If `count` is 0, tell the user and do **not** commit or push.

4. Commit and push to GitHub `main` automatically (the user asked the skill to push after each refresh; do not wait for a separate confirmation):

   ```bash
   python3 .agents/skills/refresh-free-models/scripts/push_to_github.py
   ```

   The helper:
   - initialises git on branch `main` and adds `origin` on the first run if needed;
   - configures `user.name` / `user.email` locally from `.env`;
   - publishes only the static website files plus the Pages deploy workflow: `README.md`, `index.html`, `models.html`, `about.html`, `changelog.html`, `privacy.html`, `favicon.svg`, `assets/`, `data/` (including `data/models.*` and `data/model_tests.jsonl`), `models/`, `providers/`, `free-ai-models-with-*.html`, `google*.html`, `BingSiteAuth.xml`, `sitemap.xml`, `ads.txt`, `robots.txt`, `.nojekyll`, `.github/workflows/static.yml`;
   - keeps local-only tooling (`scripts/`, `.agents/`, `.github/workflows/update-models.yml`, `.env.example`, `.gitignore`, `.env`) out of the GitHub repository while leaving it on disk;
   - refuses to proceed if `.env` is not git-ignored or if the token appears in staged changes;
   - commits only when there are staged changes (`chore: refresh free models data`, or `Initial Free AI Models site` for the first commit);
   - pushes `main` to `origin` using credentials from `.env`.

   If the push fails (auth, network, rejected update), report the error clearly and do not hide it. Do not force-push.

5. Report the result to the user:
   - number of free OK models, total free models tested, providers, and the refresh date (from `generated_at`);
   - OK test summary (tested / OK / inactive) and the main inactive reasons;
   - any new providers found (and the website URLs added for them, or that a URL is still missing);
   - any provider metadata added or updated in `data/providers.json` (base URL, signup link, free limits, OpenAI compatibility, last-checked date), and explicitly list any fields left as `"unknown"` because the provider does not document them;
   - the commit hash and confirmation that `main` was pushed to the GitHub repository;
   - if GitHub Pages is enabled for the repository, note that it will serve the updated data after the push is deployed.

## Notes

- The GitHub repository contains the static website files and `data/` (including `data/model_tests.jsonl`); Python scripts and the skill stay local and are not needed to serve the page.
- Do not edit `data/models.*` or the generated `models/`, `providers/`, `free-ai-models-with-*.html`, `sitemap.xml` files by hand; rerun the updater (or `python3 scripts/build_seo.py`) instead.
- `data/providers.json` is the only hand-edited data file for provider facts (base URLs, signup links, limits, compatibility, last-checked dates). Keep it factual and dated; use `"unknown"` rather than guessing.
- The site displays only the refresh date (not the time), and the public pages must not mention OmniRoute or any catalog provider branding.
- Never commit `.env`; it holds the catalog API key and the GitHub token.
- If the user asks to refresh and then deploy, this skill already handles the commit and push to `main`.
