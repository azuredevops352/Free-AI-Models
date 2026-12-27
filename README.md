# Free AI Models

An independent directory of free AI models — browse them all at **[freeaimodels.dpdns.org](https://freeaimodels.dpdns.org/)**.

The website currently tracks **45 free model endpoints across 11 providers**, all supporting reasoning and tool calling. The full, always-up-to-date list — with free limits, context windows, max output tokens and provider setup details — lives on the site.

## Why visit the site

- **Search and filter** — find models by name or provider, filter by provider, and require any combination of Reasoning / Tool calling / Vision / Thinking.
- **Cards and table views** — browse visually or switch to a compact table with capabilities, context window, max output tokens and provider website.
- **Dedicated pages** — a detail page for every model, provider and capability, with API base URLs, signup links, free limits and setup notes.
- **One-click copy** — grab a model's ID to use in your API client.

Visit **[freeaimodels.dpdns.org](https://freeaimodels.dpdns.org/)** to explore the current lineup.

## Preview locally

The repo ships with data, so the site works immediately. Either open `index.html` directly, or serve the folder with any static web server:

```bash
npx serve .
# Home:   http://localhost:3000/
# Models: http://localhost:3000/models.html
```

Over HTTP the page fetches `data/models.json` (no-store). When opened directly from `file://`, where `fetch()` is blocked by the browser, it uses the script-embedded `data/models.js` copy instead — and it also falls back to `models.js` if the fetch fails.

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

Capability fields (`reasoning`, `tool_calling`, `vision`, `thinking`) are booleans; `context_length`, `max_input_tokens` and `max_output_tokens` are token counts or `null` when not known.

## Notes

- The site contains no third-party catalog branding; it presents itself as an independent directory of AI models.
- Model availability and free limits change — check each provider's terms before use.
