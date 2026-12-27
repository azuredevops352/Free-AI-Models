# Free AI Models

A fully static directory of free AI models, available at [freeaimodels.dpdns.org](https://freeaimodels.dpdns.org/). Built with plain HTML, CSS and JavaScript — no build step, no server, ready for GitHub Pages, with Google AdSense slots wired in.

![stack](https://img.shields.io/badge/HTML-CSS-JS-8b6cff) ![host](https://img.shields.io/badge/host-GitHub%20Pages-2ee6f6)

## Features

- **Glass UI** — animated aurora background, frosted cards, specular highlights, hover sheen and a responsive layout.
- **Home + Models pages** — the Home page showcases a few standout free models and links to the Models page, which holds the full searchable directory.
- **Live filtering** — search by model/provider, filter by provider, require any combination of Reasoning / Tool calling / Vision / Thinking, and sort by provider, model or capability count.
- **Multiple views** — browse the directory as cards or as a compact table with provider, model, capabilities, free limits, context window, max output tokens and website.
- **Model icons** — each model is shown with a curated vendor icon, and each provider with its website favicon.
- **One-click copy** — copies the bare model ID (e.g. `glm-5.3`) to the clipboard.
- **Model, provider and capability pages** — dedicated pages for every free model, every provider and the four capabilities (reasoning, tool calling, vision, thinking).
- **AdSense-ready** — three responsive ad regions (top, mid, footer), a config flag, `ads.txt` and a privacy policy page. Nothing ad-related loads until you enable it.
- **SEO foundation** — static model/provider/capability pages, pre-rendered index blocks, canonical URLs, Open Graph/Twitter tags, JSON-LD structured data, `sitemap.xml` and a `robots.txt` that points to it.

## Project structure

```
.
├── index.html                  # Home page (hero, showcase, CTA, About, FAQ)
├── models.html                 # Models page (full searchable directory + A–Z index)
├── about.html                  # About + contact page
├── changelog.html              # added/removed models per refresh
├── privacy.html                # privacy policy (AdSense requirement)
├── favicon.svg
├── ads.txt                     # AdSense publisher verification
├── robots.txt                  # allows crawling + sitemap URL
├── sitemap.xml                 # all canonical URLs
├── free-ai-models-with-*.html  # capability hub pages (4)
├── models/                     # one detail page per free model
├── providers/                  # one hub page per provider
├── .nojekyll                   # serve files as-is on GitHub Pages
├── assets/
│   ├── css/styles.css          # glass theme
│   ├── js/
│   │   ├── config.js           # GitHub URL + AdSense IDs (edit this)
│   │   └── app.js              # data loading, filters, rendering, ads
│   ├── icons/                  # curated model/vendor icons
│   └── provider-icons/         # provider favicons
├── data/
│   ├── models.json             # raw data (includes slug, provider_url)
│   ├── models.js               # embedded copy used by the page
│   ├── models.csv              # spreadsheet copy
│   ├── provider_urls.json      # provider → website URL mapping
│   ├── providers.json          # curated provider metadata (base URL, signup, limits)
│   ├── model_icons.json        # model icon matching rules
│   ├── provider_icons.json     # provider favicon mapping
│   └── changelog.json          # per-refresh added/removed models & providers
└── .github/workflows/
    └── static.yml              # GitHub Pages deploy workflow
```

## 1. Preview locally

The repo ships with data, so the site works immediately. Either open `index.html` directly, or serve the folder with any static web server:

```bash
npx serve .
# Home:   http://localhost:3000/
# Models: http://localhost:3000/models.html
```

Over HTTP the page fetches `data/models.json` (no-store). When opened directly from `file://`, where `fetch()` is blocked by the browser, it uses the script-embedded `data/models.js` copy instead — and it also falls back to `models.js` if the fetch fails.

## 2. Deploy to GitHub Pages

The repository contains only the files needed to serve the site. Pages is enabled with **Source: GitHub Actions**, and `.github/workflows/static.yml` deploys the static site on every push to `main`.

To attach a custom domain, use **Settings → Pages → Custom domain** after verifying the domain.

Custom domain: `freeaimodels.dpdns.org` (attached to Pages; DNS CNAME `freeaimodels` → `azuredevops352.github.io`). The default URL `https://azuredevops352.github.io/Free-AI-Models/` also continues to work. All paths are relative, so it also works at a subpath. `.nojekyll` is included so files are served as-is.

## 3. Enable Google Ads (AdSense)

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

## 4. Customize

- **Colors / glass effect:** CSS variables at the top of `assets/css/styles.css`.
- **Title, hero copy, About, FAQ:** `index.html`.
- **GitHub link / AdSense:** `assets/js/config.js`.
- **Site name:** search for “Free AI Models” in `index.html`, `privacy.html` and `README.md`.

## 5. Ranking in Google (SEO)

The site ships with the on-page SEO foundation already built:

- **Crawlable pages** — a model detail page for every free model (`models/<slug>.html`), a provider hub for every provider (`providers/<slug>.html`) and 4 capability pages (`free-ai-models-with-*.html`), each with a unique title, meta description, H1, canonical URL and breadcrumb.
- **Pre-rendered index content** — `models.html` includes a static A–Z index of every model and provider links; `index.html` includes static featured cards. Crawlers see the content and internal links without executing JavaScript.
- **Structured data (JSON-LD)** — `WebSite` + `SearchAction` + `Organization` + `FAQPage` on the home page, `CollectionPage` + `BreadcrumbList` + `ItemList` on directory pages, `WebPage` + `BreadcrumbList` on model pages.
- **Sitemap and robots** — `sitemap.xml` lists every canonical URL with `lastmod`; `robots.txt` points to it.
- **Canonical URLs** — every page points at `https://freeaimodels.dpdns.org/...`, consolidating the `github.io` copy and query-string variants.

### Google Search Console (do this once)

1. Go to <https://search.google.com/search-console> → **Add property** → **Domain** → `freeaimodels.dpdns.org`.
2. Verify with the DNS TXT record Google gives you (add it at your DNS provider). If you prefer HTML verification, choose **URL prefix** and upload the verification file to the project root — it will be published with the site.
3. Open **Sitemaps** → submit `https://freeaimodels.dpdns.org/sitemap.xml`.
4. Use **URL Inspection** on the home page, `/models.html`, one model page and one capability page → **Request indexing**. Requesting every URL at once is unnecessary; the sitemap covers the rest.
5. Check **Pages** and **Enhancements** after a few days for indexing or structured-data errors.

### After indexing

- **Bing / others:** verify the site at <https://www.bing.com/webmasters> (you can import from Search Console) and submit the same sitemap.
- **Backlinks and mentions:** a new domain ranks on long-tail queries first (`<model> free API`, `free AI models with vision`, `<provider> free models`). Share the site in relevant communities (Reddit r/LocalLLaMA, Hacker News, Dev.to, X, Product Hunt), open-source model lists, and AI tool directories. Every genuine link speeds up discovery and authority.
- **Track:** Search Console **Performance** → watch queries containing model names; add content to the pages that already get impressions.

## Data format

```json
{
  "generated_at": "2026-12-27T10:18:46Z",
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
      "thinking": false,
      "context_length": null,
      "max_input_tokens": null,
      "max_output_tokens": null,
      "slug": "glm-5.3",
      "provider_slug": "cline"
    }
  ]
}
```

## Notes

- The site contains no third-party catalog branding; it presents itself as an independent directory of AI models.
- The directory lists free AI models available at the time of the last refresh. Free limits and availability can change — check each provider's terms before use.
