# Free AI Models

A glossy, fully static directory of free AI models. Built with plain HTML, CSS and JavaScript — no build step, no server, ready for GitHub Pages, with Google AdSense slots wired in.

![stack](https://img.shields.io/badge/HTML-CSS-JS-8b6cff) ![host](https://img.shields.io/badge/host-GitHub%20Pages-2ee6f6)

## Features

- **Glossy glass UI** — animated aurora background, frosted cards, specular highlights, hover sheen and a responsive layout.
- **Home + Models pages** — the Home page showcases a few standout free models and links to the Models page, which holds the full searchable directory.
- **Live filtering** — search by model/provider, filter by provider, require any combination of Reasoning / Tool calling / Vision / Thinking, and sort by provider, model or capability count.
- **One-click copy** — copies the bare model ID (e.g. `glm-5.3`) to the clipboard.
- **Auto-updating data** — `scripts/update_models.py` fetches the catalog, keeps `:free` models, strips provider prefixes and writes `data/models.json`, `data/models.js` and `data/models.csv`.
- **AdSense-ready** — three responsive ad regions (top, mid, footer), a config flag, `ads.txt` and a privacy policy page. Nothing ad-related loads until you enable it.
- **SEO-friendly content** — static About and FAQ sections plus `privacy.html`.

## Project structure

```
.
├── index.html                  # Home page (hero, showcase, CTA, About, FAQ)
├── models.html                 # Models page (full searchable directory)
├── privacy.html                # privacy policy (AdSense requirement)
├── favicon.svg
├── ads.txt                     # AdSense publisher verification
├── robots.txt
├── .nojekyll                   # serve files as-is on GitHub Pages
├── assets/
│   ├── css/styles.css          # glossy glass theme
│   └── js/
│       ├── config.js           # GitHub URL + AdSense IDs (edit this)
│       └── app.js              # data loading, filters, rendering, ads
├── data/
│   ├── models.json             # generated — raw data
│   ├── models.js               # generated — embedded copy used by the page
│   └── models.csv              # generated — spreadsheet copy
├── scripts/
│   └── update_models.py        # catalog fetcher / site updater
├── .agents/skills/
│   └── refresh-free-models/    # project skill: refresh data + commit/push main
│       ├── SKILL.md
│       └── scripts/push_to_github.py
└── .github/workflows/
    └── update-models.yml       # optional scheduled refresh
```

## 1. Preview locally

The repo ships with sample data, so the site works immediately. Either open `index.html` directly, or serve the folder:

```bash
python3 -m http.server 8000
# Home:   http://localhost:8000/
# Models: http://localhost:8000/models.html
```

Over HTTP the page fetches `data/models.json` (no-store). When opened directly from `file://`, where `fetch()` is blocked by the browser, it uses the script-embedded `data/models.js` copy instead — and it also falls back to `models.js` if the fetch fails.

## 2. Refresh the model list

Add your catalog credentials to `.env` in the project root (create the file if needed — keep any other keys you already have; `.env.example` shows all variables, including the optional GitHub ones used by the skill):

```ini
OMNIROUTE_BASE_URL=http://localhost:20128/v1
OMNIROUTE_API_KEY=your_omniroute_api_key_here
```

Then run:

```bash
python3 scripts/update_models.py
```

The script reads `.env` from the project root automatically. It calls `<OMNIROUTE_BASE_URL>/models`, keeps entries whose ID contains `:free`, turns `cline/z-ai/glm-5.3:free` into `provider=cline`, `model_id=glm-5.3`, and atomically writes:

- `data/models.js` — embedded data loaded by the page (also works from `file://`)
- `data/models.json` — raw JSON fallback
- `data/models.csv` — `provider,model_id,reasoning,tool_calling,vision,thinking`

Options: `--base-url`, `--api-key`, `--output-dir`. The API key is never written to the output files. Reload the page to see the new list.

### Project skill

A project skill at `.agents/skills/refresh-free-models/SKILL.md` wraps this workflow: ask the agent to “refresh the free models data” (or update the JSON/CSV) and it:

1. runs `scripts/update_models.py`,
2. verifies `data/models.json`, `data/models.js` and `data/models.csv`,
3. commits the changes and pushes the `main` branch to GitHub using the credentials in the git-ignored `.env`.

The push helper is `.agents/skills/refresh-free-models/scripts/push_to_github.py`. It initialises the repo on `main` if needed, configures `origin`, refuses to commit if `.env` is not ignored, and passes the token through a temporary `GIT_ASKPASS` helper so the token never appears in `.git/config` or the remote URL. Never commit `.env`. For GitHub Actions, add `OMNIROUTE_BASE_URL` and `OMNIROUTE_API_KEY` as repository secrets instead.

## 3. Deploy to GitHub Pages

```bash
git init
git add .
git commit -m "Initial Free AI Models site"
git branch -M main
git remote add origin https://github.com/<your-username>/<your-repo>.git
git push -u origin main
```

Then in the repository: **Settings → Pages → Build and deployment → Source: Deploy from a branch → Branch: `main`, folder `/ (root)` → Save**.

Your site will be at `https://<your-username>.github.io/<your-repo>/`. All paths are relative, so it also works at a subpath. `.nojekyll` is included so files are served as-is.

## 4. Keep the data fresh

**Option A — local cron (works with a localhost catalog API):**

```cron
*/30 * * * * cd /path/to/free-ai-models && /usr/bin/python3 scripts/update_models.py && git add data && git commit -m "chore: refresh models" && git push
```

**Option B — GitHub Actions:**

`.github/workflows/update-models.yml` runs every 6 hours and on manual dispatch. Add repository secrets under **Settings → Secrets and variables → Actions**:

- `OMNIROUTE_BASE_URL`
- `OMNIROUTE_API_KEY`

GitHub's runners cannot reach `http://localhost:20128`, so the base URL must be publicly reachable for the workflow to succeed. If the secrets are missing, the workflow exits without changing anything.

## 5. Enable Google Ads (AdSense)

1. **Apply** at <https://adsense.google.com> using your published GitHub Pages URL. Approval can take days and requires original content plus a privacy policy — the About/FAQ sections and `privacy.html` are included for that reason.
2. **Create ad units** after approval: AdSense → Ads → By ad unit → Display ads → Responsive. Note your publisher ID (`ca-pub-…`) and the slot IDs.
3. **Edit `assets/js/config.js`**:

   ```js
   adsense: {
     enabled: true,
     client: "ca-pub-1234567890123456",
     slots: {
       top: "1234567890",     // below the hero
       mid: "2345678901",     // between the model grid and About
       footer: "3456789012",  // above the footer
     },
   },
   ```

4. **Edit `ads.txt`**: replace `pub-XXXXXXXXXXXXXXXX` with your publisher ID digits (no `ca-` prefix).
5. **Customize `privacy.html`** with a real contact method, and optionally set `githubUrl` in `config.js` to show GitHub links.
6. Commit and push.

Ads only load when `enabled` is `true` and `client` matches the `ca-pub-` + 16 digits format. While disabled, no AdSense script is injected and no empty ad boxes are rendered. Each ad sits in a glass container labelled “Advertisement”.

Tips:
- Never click your own ads.
- New ad units can show blank space for a few hours while inventory fills.
- If you later add analytics or other third-party scripts, update `privacy.html` accordingly.

## 6. Customize

- **Colors / glass effect:** CSS variables at the top of `assets/css/styles.css`.
- **Title, hero copy, About, FAQ:** `index.html`.
- **GitHub link / AdSense:** `assets/js/config.js`.
- **Site name:** search for “Free AI Models” in `index.html`, `privacy.html` and `README.md`.

## Data format

```json
{
  "generated_at": "2026-12-26T12:00:00Z",
  "source": "Free AI Models",
  "total_fetched": 5,
  "count": 5,
  "providers": ["cline"],
  "models": [
    {
      "provider": "cline",
      "model_id": "glm-5.3",
      "reasoning": true,
      "tool_calling": true,
      "vision": false,
      "thinking": false
    }
  ]
}
```

## Notes

- The public site contains no third-party catalog branding; it presents itself as an independent directory of free AI models.
- “Free” only reflects the `:free` suffix reported by the catalog at the time of the last refresh; check each provider's terms before use.
