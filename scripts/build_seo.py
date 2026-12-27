#!/usr/bin/env python3
"""Generate the static SEO pages, sitemap, robots.txt and crawlable index blocks.

Reads data/models.json (written by scripts/update_models.py) and writes:

    models/<slug>.html                     - one page per unique free model
    providers/<slug>.html                  - one page per provider
    free-ai-models-with-<capability>.html  - one page per capability
    sitemap.xml                            - all canonical URLs with lastmod
    robots.txt                             - allows crawling + points to the sitemap

It also refreshes the pre-rendered HTML between the ``SEO:*:START/END``
markers in index.html and models.html so crawlers see real content and
internal links before any JavaScript runs.

Usage:
    python3 scripts/build_seo.py
    python3 scripts/build_seo.py --data-dir data
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = PROJECT_ROOT / "data"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from update_models import assign_slugs, atomic_write, models_js_text  # noqa: E402

SITE_URL = "https://freeaimodels.dpdns.org"
SITE_NAME = "Free AI Models"
HOME_URL = SITE_URL + "/"

CAPS = [
    (
        "reasoning",
        "Reasoning",
        "Works through multi-step problems before giving an answer.",
        "Free AI models with reasoning support work through multi-step problems before giving an answer. They are useful for math, logic, planning, debugging and other tasks that need more than a quick reflex response.",
    ),
    (
        "tool_calling",
        "Tool calling",
        "Can invoke functions, APIs and external tools.",
        "Free AI models with tool calling support can invoke functions, APIs and external tools. They are useful for building agents, connecting models to databases and automating workflows.",
    ),
    (
        "vision",
        "Vision",
        "Can read images, screenshots, charts and diagrams.",
        "Free AI models with vision support can read images, screenshots, charts and diagrams. They are useful for OCR, visual question answering, UI review and image understanding.",
    ),
    (
        "thinking",
        "Thinking",
        "Supports extended thinking or chain-of-thought modes.",
        "Free AI models with thinking support expose extended thinking or chain-of-thought modes. They are useful for complex tasks where a deeper step-by-step answer helps.",
    ),
]
CAP_KEYS = [c[0] for c in CAPS]
CAP_LABEL = {c[0]: c[1] for c in CAPS}
CAP_DESC = {c[0]: c[2] for c in CAPS}
CAP_INTRO = {c[0]: c[3] for c in CAPS}

BRAND_SVG = (
    '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2.5l2.4 7.1 '
    '7.1 2.4-7.1 2.4L12 21.5l-2.4-7.1L2.5 12l7.1-2.4L12 2.5z" '
    'fill="currentColor"/></svg>'
)

# Same icons as assets/js/app.js, used in the pre-rendered showcase cards.
ICON_SVGS = {
    "reasoning": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3a6 6 0 0 0-4 10.5V16h8v-2.5A6 6 0 0 0 12 3Z"/><path d="M9 19h6"/><path d="M10 22h4"/></svg>',
    "tool_calling": '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M7 9l3 3-3 3"/><path d="M13 15h4"/></svg>',
    "vision": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/></svg>',
    "thinking": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3Z"/><path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8L19 15Z"/></svg>',
}

EXTERNAL_SVG = (
    '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 4h6v6"/>'
    '<path d="M20 4l-9 9"/><path d="M19 14v4.5A1.5 1.5 0 0 1 17.5 20h-12'
    'A1.5 1.5 0 0 1 4 18.5v-12A1.5 1.5 0 0 1 5.5 5H10"/></svg>'
)

COPY_SVG = (
    '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="9" width="11" '
    'height="11" rx="2.5"/><path d="M5 15V6.5A2.5 2.5 0 0 1 7.5 4H15"/></svg>'
)


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def provider_hue(name: str) -> int:
    """Same hash as assets/js/app.js so static and dynamic cards match."""
    value = 0
    for ch in name:
        value = (value * 31 + ord(ch)) & 0xFFFFFFFF
    return value % 360


def cap_count(model: dict) -> int:
    return sum(1 for key in CAP_KEYS if model.get(key))


def format_date(iso: str) -> str:
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return dt.strftime("%-d %B %Y")
    except (ValueError, TypeError):
        return "unknown date"


def iso_date(iso: str) -> str:
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d")
    except (ValueError, TypeError):
        return "2026-01-01"


def jsonld(data: dict) -> str:
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace(
        "</", "<\\/"
    )
    return f'<script type="application/ld+json">{body}</script>'


def head_meta(
    *,
    title: str,
    description: str,
    canonical: str,
    prefix: str,
    structured: list[dict] | None = None,
) -> str:
    parts = [
        f"  <title>{esc(title)}</title>",
        f'  <meta name="description" content="{esc(description)}" />',
        '  <meta name="theme-color" content="#05070d" />',
        f'  <link rel="canonical" href="{esc(canonical)}" />',
        f'  <meta property="og:site_name" content="{esc(SITE_NAME)}" />',
        f'  <meta property="og:title" content="{esc(title)}" />',
        f'  <meta property="og:description" content="{esc(description)}" />',
        '  <meta property="og:type" content="website" />',
        f'  <meta property="og:url" content="{esc(canonical)}" />',
        '  <meta name="twitter:card" content="summary" />',
        f'  <meta name="twitter:title" content="{esc(title)}" />',
        f'  <meta name="twitter:description" content="{esc(description)}" />',
        f'  <link rel="icon" href="{prefix}favicon.svg" type="image/svg+xml" />',
        f'  <link rel="stylesheet" href="{prefix}assets/css/styles.css" />',
    ]
    for item in structured or []:
        parts.append("  " + jsonld(item))
    return "\n".join(parts)


def page_shell(*, title: str, description: str, canonical: str, prefix: str,
               structured: list[dict] | None, main: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
{head_meta(title=title, description=description, canonical=canonical, prefix=prefix, structured=structured)}
</head>
<body>
  <a class="skip-link" href="#main">Skip to content</a>

  <div class="bg-aurora" aria-hidden="true">
    <span class="blob blob-a"></span>
    <span class="blob blob-b"></span>
    <span class="blob blob-c"></span>
  </div>
  <div class="bg-grid" aria-hidden="true"></div>

  <header class="site-header">
    <div class="container header-inner">
      <a class="brand" href="{prefix}index.html" aria-label="{esc(SITE_NAME)} home">
        <span class="brand-mark" aria-hidden="true">{BRAND_SVG}</span>
        <span class="brand-text">Free AI <span class="gradient-text">Models</span></span>
      </a>
      <nav class="nav-links" aria-label="Primary">
        <a href="{prefix}index.html">Home</a>
        <a href="{prefix}models.html">Models</a>
        <a href="{prefix}about.html">About</a>
        <a href="{prefix}index.html#faq">FAQ</a>
      </nav>
    </div>
  </header>

  <main id="main">
{main}
  </main>

  <footer class="site-footer">
    <div class="container footer-inner">
      <div class="footer-brand">
        <a class="brand small" href="{prefix}index.html" aria-label="{esc(SITE_NAME)} home">
          <span class="brand-mark" aria-hidden="true">{BRAND_SVG}</span>
          <span class="brand-text">Free AI <span class="gradient-text">Models</span></span>
        </a>
        <p class="footer-note">An independent directory of free AI models. Not affiliated with any model provider.</p>
      </div>
      <nav class="footer-links" aria-label="Footer">
        <a href="{prefix}index.html">Home</a>
        <a href="{prefix}models.html">Models</a>
        <a href="{prefix}about.html">About</a>
        <a href="{prefix}changelog.html">Changelog</a>
        <a href="{prefix}index.html#faq">FAQ</a>
        <a href="{prefix}privacy.html">Privacy</a>
      </nav>
    </div>
    <div class="container footer-bottom">
      <span>© <span id="year">2026</span> {esc(SITE_NAME)}</span>
      <span>Data is provided as-is; availability changes frequently.</span>
    </div>
  </footer>

  <div class="toast" id="toast" role="status" aria-live="polite"></div>
  <script>
    (function () {{
      var y = document.getElementById("year");
      if (y) y.textContent = String(new Date().getFullYear());
      document.querySelectorAll("[data-copy]").forEach(function (btn) {{
        btn.addEventListener("click", function () {{
          var text = btn.getAttribute("data-copy") || "";
          var done = function () {{
            var label = btn.querySelector("span");
            if (label) {{
              var old = label.textContent;
              label.textContent = "Copied!";
              btn.classList.add("is-copied");
              setTimeout(function () {{
                label.textContent = old;
                btn.classList.remove("is-copied");
              }}, 1500);
            }}
          }};
          if (navigator.clipboard && window.isSecureContext) {{
            navigator.clipboard.writeText(text).then(done).catch(function () {{}});
          }}
        }});
      }});
    }})();
  </script>
</body>
</html>
"""


def breadcrumb_html(prefix: str, items: list[tuple[str, str | None]]) -> str:
    parts = []
    for label, href in items:
        if href:
            parts.append(f'<li><a href="{esc(href)}">{esc(label)}</a></li>')
        else:
            parts.append(f'<li><span aria-current="page">{esc(label)}</span></li>')
    return (
        '      <nav aria-label="Breadcrumb" class="breadcrumb-nav">\n'
        '        <ol class="breadcrumb">' + "".join(parts) + "</ol>\n"
        "      </nav>"
    )


def breadcrumb_ld(items: list[tuple[str, str]]) -> dict:
    return {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": name, "item": url}
            for i, (name, url) in enumerate(items)
        ],
    }


def cap_chips(model: dict) -> str:
    chips = []
    for key in CAP_KEYS:
        on = bool(model.get(key))
        chips.append(
            f'<span class="cap-chip {"is-on" if on else "is-off"}" data-cap="{key}" '
            f'title="{esc(CAP_LABEL[key])} {"supported" if on else "not supported"}">'
            f'<span>{esc(CAP_LABEL[key])}</span></span>'
        )
    return "".join(chips)


def model_link_list(
    rows: list[dict], *, prefix: str = "", model_icons: dict | None = None
) -> str:
    """List of unique models with provider counts and capability chips."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        groups[row["model_id"]].append(row)
    items = []
    for model_id in sorted(groups, key=str.lower):
        group = groups[model_id]
        slug = group[0]["slug"]
        merged = {key: any(bool(r.get(key)) for r in group) for key in CAP_KEYS}
        providers = ", ".join(sorted({r["provider"] for r in group}, key=str.lower))
        items.append(
            f'<li><a href="{prefix}models/{esc(slug)}.html">'
            f'{model_icon_html(model_id, model_icons, prefix)}'
            f'<span>{esc(model_id)}</span></a>'
            f'<span class="meta">{esc(providers)}</span></li>'
        )
    return '<ul class="seo-list">' + "".join(items) + "</ul>"


# ---------------------------------------------------------------------------
# Curated provider metadata (data/providers.json)
# ---------------------------------------------------------------------------

PROVIDER_DEFAULTS = {
    "display_name": "",
    "website": "",
    "base_url": "",
    "signup_url": "",
    "docs_url": "",
    "api_key_required": "unknown",
    "account_required": "unknown",
    "card_required": "unknown",
    "openai_compatible": "unknown",
    "free_limits": "Unknown",
    "rate_limit": "unknown",
    "daily_limit": "unknown",
    "last_checked": "",
    "notes": "",
}


def load_providers(data_dir: Path) -> dict:
    path = data_dir / "providers.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    providers = data.get("providers") if isinstance(data, dict) else {}
    return providers if isinstance(providers, dict) else {}


def load_model_icons(data_dir: Path) -> dict:
    path = data_dir / "model_icons.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def model_icon_path(model_id: str, model_icons: dict | None) -> str:
    config = model_icons if isinstance(model_icons, dict) else {}
    rules = config.get("rules") or []
    needle = str(model_id or "").lower()
    for rule in rules:
        if not isinstance(rule, dict):
            continue
        match = str(rule.get("match") or "").lower()
        if match and match in needle:
            return str(rule.get("icon") or config.get("default") or "")
    return str(config.get("default") or "")


def model_icon_html(
    model_id: str, model_icons: dict | None, prefix: str = ""
) -> str:
    src = model_icon_path(model_id, model_icons)
    if not src:
        return ""
    if prefix and not src.startswith(("http://", "https://", "/", "../")):
        src = prefix + src
    return (
        f'<img class="model-icon" src="{esc(src)}" alt="" '
        f'width="18" height="18" loading="lazy">'
    )


def load_provider_icons(data_dir: Path) -> dict:
    path = data_dir / "provider_icons.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if isinstance(data, dict):
        icons = data.get("icons")
        return icons if isinstance(icons, dict) else data
    return {}


def provider_avatar_html(
    provider: str, initial: str, provider_icons: dict | None
) -> str:
    icons = provider_icons if isinstance(provider_icons, dict) else {}
    src = str(icons.get(provider) or "")
    if src:
        return (
            f'<span class="provider-avatar has-icon" aria-hidden="true">'
            f'<img src="{esc(src)}" alt="" width="24" height="24" loading="lazy">'
            f"</span>"
        )
    return f'<span class="provider-avatar" aria-hidden="true">{esc(initial)}</span>'


def index_avatar_html(provider: str, provider_icons: dict | None) -> str:
    icons = provider_icons if isinstance(provider_icons, dict) else {}
    src = str(icons.get(provider) or "")
    if src:
        return (
            f'<span class="index-avatar has-icon" aria-hidden="true">'
            f'<img src="{esc(src)}" alt="" width="18" height="18" loading="lazy">'
            f"</span>"
        )
    initial = provider.strip()[:1].upper() or "?"
    return f'<span class="index-avatar" aria-hidden="true">{esc(initial)}</span>'


def provider_icon_html(
    provider: str, provider_icons: dict | None, prefix: str = ""
) -> str:
    icons = provider_icons if isinstance(provider_icons, dict) else {}
    src = str(icons.get(provider) or "")
    if not src:
        return ""
    if prefix and not src.startswith(("http://", "https://", "/", "../")):
        src = prefix + src
    return (
        f'<span class="provider-logo-box" aria-hidden="true">'
        f'<img class="provider-logo" src="{esc(src)}" alt="" '
        f'width="16" height="16" loading="lazy"></span>'
    )


def provider_table_link(
    provider: str,
    provider_slug: str,
    provider_icons: dict | None,
    prefix: str = "../",
) -> str:
    icon = provider_icon_html(provider, provider_icons, prefix)
    if not icon:
        initial = provider.strip()[:1].upper() or "?"
        icon = (
            f'<span class="provider-logo-box provider-logo-fallback" '
            f'aria-hidden="true">{esc(initial)}</span>'
        )
    return (
        f'<a class="provider-with-logo" href="{prefix}providers/'
        f'{esc(provider_slug)}.html">{icon}<span>{esc(provider)}</span></a>'
    )


def provider_info(providers_meta: dict, provider: str) -> dict:
    info = dict(PROVIDER_DEFAULTS)
    raw = providers_meta.get(provider)
    if isinstance(raw, dict):
        info.update({k: v for k, v in raw.items() if v is not None})
    if not info.get("display_name"):
        info["display_name"] = provider
    return info


def meta_status(value: object) -> str:
    status = str(value or "unknown").strip().lower()
    if status == "yes":
        return '<span class="yes">Yes</span>'
    if status == "no":
        return '<span class="no">No</span>'
    if status == "partial":
        return '<span class="no">Partial</span>'
    return '<span class="no">Unknown</span>'


def meta_text(value: object) -> str:
    text = str(value or "").strip()
    if not text or text.lower() == "unknown":
        return '<span class="no">Unknown</span>'
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", esc(text))


def meta_link(url: object, label: str | None = None) -> str:
    url_text = str(url or "").strip()
    if not url_text:
        return '<span class="no">Not listed</span>'
    return (
        f'<a href="{esc(url_text)}" target="_blank" rel="noopener noreferrer">'
        f"{esc(label or url_text)}</a>"
    )


def provider_details_table(info: dict) -> str:
    last_checked = str(info.get("last_checked") or "").strip()
    checked_html = (
        f'<time datetime="{esc(last_checked)}">{esc(format_date(last_checked))}</time>'
        if last_checked
        else '<span class="no">Unknown</span>'
    )
    base_url = str(info.get("base_url") or "").strip()
    rows = [
        ("Provider", esc(info.get("display_name") or "")),
        (
            "API base URL",
            f"<code>{esc(base_url)}</code>"
            if base_url
            else '<span class="no">Not listed</span>',
        ),
        ("Sign up / API keys", meta_link(info.get("signup_url"))),
        ("Documentation", meta_link(info.get("docs_url"))),
        ("API key required", meta_status(info.get("api_key_required"))),
        ("Account required", meta_status(info.get("account_required"))),
        ("Card required", meta_status(info.get("card_required"))),
        ("OpenAI-compatible", meta_status(info.get("openai_compatible"))),
        ("Free limits", meta_text(info.get("free_limits"))),
        ("Rate limit", meta_text(info.get("rate_limit"))),
        ("Daily limit", meta_text(info.get("daily_limit"))),
        ("Last checked", checked_html),
    ]
    if str(info.get("notes") or "").strip():
        rows.append(("Notes", meta_text(info.get("notes"))))
    body = "".join(
        f'<tr><th scope="row">{esc(label)}</th><td>{value}</td></tr>'
        for label, value in rows
    )
    return (
        '<div class="table-scroll">'
        '<table class="cap-table provider-meta-table">'
        f"<tbody>{body}</tbody></table></div>"
    )


def curl_snippet(model_id: str, base_url: str) -> str:
    base = str(base_url or "").strip().rstrip("/")
    url = (
        f"{base}/chat/completions"
        if base
        else "$OPENAI_BASE_URL/chat/completions"
    )
    return (
        f'curl "{esc(url)}" \\\n'
        f'  -H "Authorization: Bearer YOUR_API_KEY" \\\n'
        f'  -H "Content-Type: application/json" \\\n'
        f"  -d '{{\n"
        f'    "model": "{esc(model_id)}",\n'
        f'    "messages": [{{"role": "user", "content": "Hello!"}}]\n'
        f"  }}'"
    )


def provider_setup_table(
    group: list[dict],
    providers_meta: dict,
    *,
    prefix: str = "../",
    provider_icons: dict | None = None,
) -> str:
    rows = []
    for row in sorted(
        group, key=lambda r: (r["provider"].lower(), r["model_id"].lower())
    ):
        provider = row["provider"]
        info = provider_info(providers_meta, provider)
        pslug = row["provider_slug"]
        base_url = str(info.get("base_url") or "").strip()
        base_cell = (
            f"<code>{esc(base_url)}</code>"
            if base_url
            else '<span class="no">Unknown</span>'
        )
        signup = str(info.get("signup_url") or "").strip()
        signup_cell = (
            meta_link(signup, "Get API key")
            if signup
            else '<span class="no">Not listed</span>'
        )
        limits = []
        rate = str(info.get("rate_limit") or "").strip()
        daily = str(info.get("daily_limit") or "").strip()
        if rate and rate.lower() != "unknown":
            limits.append(rate)
        if daily and daily.lower() != "unknown":
            limits.append(daily)
        limits_cell = (
            esc(" · ".join(limits)) if limits else '<span class="no">Unknown</span>'
        )
        rows.append(
            f'<tr><td>{provider_table_link(provider, pslug, provider_icons, prefix)}</td>'
            f"<td>{base_cell}</td><td>{signup_cell}</td>"
            f"<td>{limits_cell}</td></tr>"
        )
    return (
        '<div class="table-scroll">'
        '<table class="cap-table provider-setup-table provider-logo-table">'
        "<thead><tr>"
        '<th scope="col">Provider</th><th scope="col">Base URL</th>'
        '<th scope="col">API key</th><th scope="col">Free limits</th>'
        "</tr></thead>"
        f'<tbody>{"".join(rows)}</tbody></table></div>'
    )


# ---------------------------------------------------------------------------
# Model pages
# ---------------------------------------------------------------------------

def build_model_page(model_id: str, group: list[dict], all_groups: dict[str, list[dict]],
                     generated_at: str, date_text: str, iso: str,
                     providers_meta: dict | None = None,
                     group_masks: dict[str, int] | None = None,
                     ids_by_mask: dict[int, list[str]] | None = None,
                     model_icons: dict | None = None,
                     provider_icons: dict | None = None) -> str:
    providers_meta = providers_meta or {}
    slug = group[0]["slug"]
    canonical = f"{SITE_URL}/models/{slug}.html"
    providers = sorted({r["provider"] for r in group}, key=str.lower)
    union = {key: any(bool(r.get(key)) for r in group) for key in CAP_KEYS}
    supported = [CAP_LABEL[k] for k in CAP_KEYS if union[k]]
    missing = [CAP_LABEL[k] for k in CAP_KEYS if not union[k]]
    n_prov = len(providers)

    if supported and missing:
        cap_sentence = (
            f"It supports {', '.join(supported)} on at least one provider and "
            f"does not list {', '.join(missing)}."
        )
    elif supported:
        cap_sentence = (
            "It supports all four tracked capabilities on at least one provider: "
            + ", ".join(supported)
            + "."
        )
    else:
        cap_sentence = "It does not list any of the four tracked capabilities."

    title = f"{model_id} Free AI Model — Capabilities, Providers & API Usage"
    description = (
        f"{model_id} is a free AI model on {n_prov} provider"
        f"{'s' if n_prov != 1 else ''} ({', '.join(providers[:4])}"
        f"{'…' if len(providers) > 4 else ''}). {cap_sentence}"
    )
    if len(description) > 160:
        description = description[:157].rsplit(" ", 1)[0] + "…"

    provider_rows = []
    for row in sorted(group, key=lambda r: (r["provider"].lower(), r["model_id"].lower())):
        pslug = row["provider_slug"]
        cells = "".join(
            f'<td>{"Yes" if row.get(key) else "No"}</td>' for key in CAP_KEYS
        )
        provider_url = str(row.get("provider_url") or "").strip()
        if provider_url:
            url_cell = (
                f'<td><a class="provider-url" href="{esc(provider_url)}" '
                f'target="_blank" rel="noopener noreferrer" '
                f'title="{esc(provider_url)}" '
                f'aria-label="Visit {esc(row["provider"])} website (opens in a new tab)">'
                f'{EXTERNAL_SVG}<span>Visit {esc(row["provider"])}</span></a></td>'
            )
        else:
            url_cell = '<td><span class="no">—</span></td>'
        provider_rows.append(
            f'<tr><td>'
            f'{provider_table_link(row["provider"], pslug, provider_icons, "../")}'
            f'</td>{cells}{url_cell}</tr>'
        )
    cap_rows = "".join(
        f'<tr><td>{esc(CAP_LABEL[key])}</td>'
        f'<td><span class="{"yes" if union[key] else "no"}">'
        f'{"Supported on at least one provider" if union[key] else "Not listed"}</span></td>'
        f"<td>{esc(CAP_DESC[key])}</td></tr>"
        for key in CAP_KEYS
    )

    # Similar models: most overlapping capabilities first, then closest capability count.
    if group_masks is not None and ids_by_mask is not None:
        own_mask = group_masks.get(model_id, 0)
        own_count = bin(own_mask).count("1")
        ordered_masks = sorted(
            ids_by_mask.items(),
            key=lambda item: (
                -bin(item[0] & own_mask).count("1"),
                abs(bin(item[0]).count("1") - own_count),
            ),
        )
        similar: list[str] = []
        for _mask, ids in ordered_masks:
            for other in ids:
                if other == model_id:
                    continue
                similar.append(other)
                if len(similar) >= 6:
                    break
            if len(similar) >= 6:
                break
    else:
        def overlap(other: dict) -> tuple:
            other_union = {k: any(bool(r.get(k)) for r in other) for k in CAP_KEYS}
            shared = sum(1 for k in CAP_KEYS if union[k] and other_union[k])
            return (shared, -abs(sum(union.values()) - sum(other_union.values())))

        similar = sorted(
            (m for m in all_groups if m != model_id),
            key=lambda m: (*(-v for v in overlap(all_groups[m])), m.lower()),
        )[:6]
    similar_html = "".join(
        f'<li><a href="{esc(all_groups[m][0]["slug"])}.html">'
        f'{model_icon_html(m, model_icons, "../")}<span>{esc(m)}</span></a>'
        f'<span class="meta">{len({r["provider"] for r in all_groups[m]})} provider'
        f'{"s" if len({r["provider"] for r in all_groups[m]}) != 1 else ""}</span></li>'
        for m in similar
    )

    if n_prov == 1:
        provider_sentence = (
            f"At the time of the last refresh ({date_text}), {model_id} is listed as a "
            f"free model on {providers[0]}. "
        )
    else:
        provider_sentence = (
            f"At the time of the last refresh ({date_text}), {model_id} is listed as a "
            f"free model on {n_prov} providers: {', '.join(providers)}. "
        )

    # Sidebar action copies the bare model ID; each provider row links to its
    # own website so a multi-provider model never points at only one provider.
    copy_action = (
        f'<button class="copy-btn" type="button" data-copy="{esc(model_id)}" '
        f'aria-label="Copy model ID {esc(model_id)}">'
        f"{COPY_SVG}<span>Copy model ID</span></button>"
    )

    # Build one cURL example for every provider with a documented base URL.
    example_snippets = []
    seen_providers = set()
    for row in sorted(
        group, key=lambda r: (r["provider"].lower(), r["model_id"].lower())
    ):
        provider = row["provider"]
        if provider in seen_providers:
            continue
        seen_providers.add(provider)
        info = provider_info(providers_meta, provider)
        base_url = str(info.get("base_url") or "").strip()
        if not base_url:
            continue
        example_snippets.append(
            (
                provider,
                f"cURL example using {esc(model_id)} via {esc(provider)}",
                curl_snippet(model_id, base_url),
            )
        )
    if not example_snippets:
        example_snippets.append(
            (
                "",
                f"cURL example using {esc(model_id)}",
                curl_snippet(model_id, ""),
            )
        )
    snippet_blocks = "\n".join(
        f"""      <div class="glass panel snippet-panel">
        <div class="snippet-head">
          <span class="snippet-dot" aria-hidden="true"></span>
          {head}
        </div>
        <pre><code>{snippet}</code></pre>
      </div>"""
        for _provider, head, snippet in example_snippets
    )
    setup_table = provider_setup_table(
        group, providers_meta, prefix="../", provider_icons=provider_icons
    )

    main = f"""    <section class="page-head container">
{breadcrumb_html("", [("Home", "../index.html"), ("Free AI models", "../models.html"), (model_id, None)])}
      <div class="eyebrow glass-pill">
        <span class="pulse-dot" aria-hidden="true"></span>
        Free AI model · updated {esc(date_text)}
      </div>
      <h1>{esc(model_id)} <span class="gradient-text">free AI model</span></h1>
      <p class="hero-sub">
        {esc(model_id)} is listed as a free model on {n_prov} provider{'s' if n_prov != 1 else ''}.
        {esc(cap_sentence)}
      </p>
      <div class="hero-actions">
        <a class="btn primary cta-btn" href="#use">How to use {esc(model_id)} <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14"/><path d="M13 6l6 6-6 6"/></svg></a>
        <a class="btn ghost" href="../models.html">All free models</a>
      </div>
    </section>

    <section class="container info-section" id="use" aria-labelledby="about-title">
      <div class="detail-grid">
        <div class="glass panel prose">
          <h2 id="about-title">What is {esc(model_id)}?</h2>
          <p>
            {esc(provider_sentence)}{esc(cap_sentence)} The model ID is
            <code>{esc(model_id)}</code>, which you can pass to any OpenAI-compatible
            client or gateway that offers it.
          </p>

          <h2>Capabilities</h2>
          <table class="cap-table">
            <thead>
              <tr><th scope="col">Capability</th><th scope="col">Support (any provider)</th><th scope="col">What it means</th></tr>
            </thead>
            <tbody>{cap_rows}</tbody>
          </table>
          <p>
            Capabilities above are reported on at least one provider. See the provider
            table below for each provider's flags.
          </p>

          <h2>Providers offering {esc(model_id)} for free</h2>
          <p>
            Capability flags can differ between providers. The table below shows each
            provider's flags as reported at the last refresh, with a website link for
            every provider.
          </p>
          <div class="table-scroll">
            <table class="cap-table provider-logo-table">
              <thead>
                <tr>
                  <th scope="col">Provider</th>
                  <th scope="col">Reasoning</th>
                  <th scope="col">Tool calling</th>
                  <th scope="col">Vision</th>
                  <th scope="col">Thinking</th>
                  <th scope="col">Website</th>
                </tr>
              </thead>
              <tbody>{''.join(provider_rows)}</tbody>
            </table>
          </div>

          <h2>How to use {esc(model_id)} with an OpenAI-compatible API</h2>
          <p>
            Set <code>OPENAI_BASE_URL</code> to one of the base URLs below, set
            <code>OPENAI_API_KEY</code> to a key from the matching provider, then send a
            chat completion request with <code>"model": "{esc(model_id)}"</code>.
          </p>
          {setup_table}
        </div>

        <aside class="detail-side">
          <div class="glass panel">
            <h2>Model details</h2>
            <dl class="detail-list">
              <dt>Model ID</dt><dd><code>{esc(model_id)}</code></dd>
              <dt>Providers</dt><dd>{n_prov}</dd>
              <dt>Capabilities</dt><dd>{esc(', '.join(supported) if supported else 'None listed')}</dd>
              <dt>Data refreshed</dt><dd><time datetime="{esc(iso)}">{esc(date_text)}</time></dd>
            </dl>
            {copy_action}
          </div>

          <div class="glass panel">
            <h2>Similar free models</h2>
            <ul class="seo-list">{similar_html}</ul>
          </div>

          <div class="glass panel">
            <h2>Browse</h2>
            <ul class="seo-list">
              <li><a href="../models.html">All free AI models</a><span class="meta">directory</span></li>
              {''.join(f'<li><a href="../free-ai-models-with-{key.replace("_", "-")}.html">Free models with {esc(CAP_LABEL[key].lower())}</a><span class="meta">capability</span></li>' for key in CAP_KEYS)}
            </ul>
          </div>
        </aside>
      </div>

      {snippet_blocks}

      {trust_warning_block()}

      <p class="section-sub detail-note">
        Free availability is based on the <code>:free</code> model list at the last refresh
        ({esc(date_text)}) and can change at any time. Check each provider's terms before use.
      </p>
    </section>"""

    structured = [
        {
            "@context": "https://schema.org",
            "@graph": [
                {
                    "@type": "WebPage",
                    "@id": canonical + "#webpage",
                    "url": canonical,
                    "name": title,
                    "description": description,
                    "dateModified": generated_at,
                    "isPartOf": {"@id": HOME_URL + "#website"},
                    "about": {"@type": "Thing", "name": model_id},
                },
                breadcrumb_ld(
                    [
                        ("Home", HOME_URL),
                        ("Free AI models", SITE_URL + "/models.html"),
                        (model_id, canonical),
                    ]
                ),
            ],
        }
    ]

    return page_shell(
        title=title,
        description=description,
        canonical=canonical,
        prefix="../",
        structured=structured,
        main=main,
    )


# ---------------------------------------------------------------------------
# Provider pages
# ---------------------------------------------------------------------------

def build_provider_page(provider: str, rows: list[dict], generated_at: str,
                        date_text: str, iso: str,
                        providers_meta: dict | None = None,
                        model_icons: dict | None = None) -> str:
    providers_meta = providers_meta or {}
    info = provider_info(providers_meta, provider)
    pslug = rows[0]["provider_slug"]
    canonical = f"{SITE_URL}/providers/{pslug}.html"
    unique_ids = sorted({r["model_id"] for r in rows}, key=str.lower)
    n_models = len(unique_ids)
    cap_counts = {key: sum(1 for r in rows if r.get(key)) for key in CAP_KEYS}
    base_url = str(info.get("base_url") or "").strip()
    signup_url = str(info.get("signup_url") or "").strip()
    sample_model = unique_ids[0] if unique_ids else ""
    snippet = curl_snippet(sample_model, base_url)
    if base_url:
        signup_sentence = (
            f" and use an API key from {meta_link(signup_url, 'the signup page')}"
            if signup_url
            else " and use your API key"
        )
        setup_paragraph = (
            f"Point an OpenAI-compatible client at <code>{esc(base_url)}</code>"
            f"{signup_sentence}. Model IDs are shown without the <code>:free</code> "
            "suffix; pass the bare model ID to the client."
        )
    else:
        setup_paragraph = (
            f"No public OpenAI-compatible base URL was found for {esc(provider)}. "
            "Model IDs are shown without the <code>:free</code> suffix; pass the bare "
            "model ID to a client configured for this provider."
        )

    title = f"Free AI Models on {provider} — {n_models} Free Models Listed"
    description = (
        f"Browse {n_models} free AI model{'s' if n_models != 1 else ''} listed on {provider}. "
        f"Filter by reasoning, tool calling, vision and thinking support. Updated {date_text}."
    )
    if len(description) > 160:
        description = description[:157].rsplit(" ", 1)[0] + "…"

    main = f"""    <section class="page-head container">
{breadcrumb_html("", [("Home", "../index.html"), ("Free AI models", "../models.html"), (provider, None)])}
      <div class="eyebrow glass-pill">
        <span class="pulse-dot" aria-hidden="true"></span>
        Provider hub · updated {esc(date_text)}
      </div>
      <h1>Free AI models on <span class="gradient-text">{esc(provider)}</span></h1>
      <p class="hero-sub">
        {n_models} free model{'s' if n_models != 1 else ''} listed under {esc(provider)}
        in the directory, with reasoning, tool calling, vision and thinking flags.
      </p>
      <div class="hero-actions">
        <a class="btn primary cta-btn" href="../models.html">Search all free models <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14"/><path d="M13 6l6 6-6 6"/></svg></a>
        <a class="btn ghost" href="#provider-models">Jump to models</a>
      </div>
    </section>

    <section class="container info-section" id="provider-models" aria-labelledby="provider-models-title">
      <div class="section-head">
        <div>
          <span class="section-kicker">Directory</span>
          <h2 id="provider-models-title">All {esc(provider)} free models</h2>
          <p class="section-sub">
            {n_models} unique model{'s' if n_models != 1 else ''} ·
            {cap_counts['reasoning']} reasoning ·
            {cap_counts['tool_calling']} tool calling ·
            {cap_counts['vision']} vision ·
            {cap_counts['thinking']} thinking
          </p>
        </div>
      </div>
      <div class="glass panel">
        {model_link_list(rows, prefix="../", model_icons=model_icons)}
      </div>
      <div class="glass panel">
        <h2 class="detail-h2">Provider details</h2>
        {provider_details_table(info)}
      </div>
      <div class="glass panel prose detail-prose">
        <h2>How to use {esc(provider)} free models</h2>
        <p>
          Each model above links to its detail page with its model ID, capability flags and
          a ready-to-copy cURL example. {setup_paragraph}
        </p>
        <p>
          Free availability is based on the <code>:free</code> list at the last refresh
          ({esc(date_text)}) and can change at any time. Check {esc(provider)}'s terms before use.
        </p>
      </div>
      <div class="glass panel snippet-panel">
        <div class="snippet-head">
          <span class="snippet-dot" aria-hidden="true"></span>
          cURL example using {esc(provider)}{f' and {esc(sample_model)}' if sample_model else ''}
        </div>
        <pre><code>{snippet}</code></pre>
      </div>
      {trust_warning_block()}
      <p class="section-sub detail-note">
        <a href="../models.html">Browse all free AI models</a> ·
        {''.join(f'<a href="../free-ai-models-with-{key.replace("_", "-")}.html">Free models with {esc(CAP_LABEL[key].lower())}</a>' + (' · ' if i < len(CAP_KEYS) - 1 else '') for i, key in enumerate(CAP_KEYS))}
      </p>
    </section>"""

    slug_by_id = {r["model_id"]: r["slug"] for r in rows}
    structured = [
        {
            "@context": "https://schema.org",
            "@graph": [
                {
                    "@type": "CollectionPage",
                    "@id": canonical + "#webpage",
                    "url": canonical,
                    "name": title,
                    "description": description,
                    "dateModified": generated_at,
                    "isPartOf": {"@id": HOME_URL + "#website"},
                    "mainEntity": {
                        "@type": "ItemList",
                        "numberOfItems": n_models,
                        "itemListElement": [
                            {
                                "@type": "ListItem",
                                "position": i + 1,
                                "name": mid,
                                "url": f"{SITE_URL}/models/{slug_by_id[mid]}.html",
                            }
                            for i, mid in enumerate(unique_ids)
                        ],
                    },
                },
                breadcrumb_ld(
                    [
                        ("Home", HOME_URL),
                        ("Free AI models", SITE_URL + "/models.html"),
                        (provider, canonical),
                    ]
                ),
            ],
        }
    ]

    return page_shell(
        title=title,
        description=description,
        canonical=canonical,
        prefix="../",
        structured=structured,
        main=main,
    )


# ---------------------------------------------------------------------------
# Capability pages
# ---------------------------------------------------------------------------

def build_capability_page(key: str, rows: list[dict], generated_at: str,
                          date_text: str, iso: str,
                          model_icons: dict | None = None) -> str:
    label = CAP_LABEL[key]
    slug = f"free-ai-models-with-{key.replace('_', '-')}"
    canonical = f"{SITE_URL}/{slug}.html"
    groups: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        if row.get(key):
            groups[row["model_id"]].append(row)
    n_models = len(groups)

    title = f"Free AI Models with {label} Support — {n_models} Models"
    description = (
        f"Browse {n_models} free AI model{'s' if n_models != 1 else ''} with {label.lower()} "
        f"support. Compare capabilities, providers and copy model IDs. Updated {date_text}."
    )
    if len(description) > 160:
        description = description[:157].rsplit(" ", 1)[0] + "…"

    model_items = []
    for model_id in sorted(groups, key=str.lower):
        group = groups[model_id]
        model_slug = group[0]["slug"]
        providers = sorted({r["provider"] for r in group}, key=str.lower)
        other_caps = [
            CAP_LABEL[k]
            for k in CAP_KEYS
            if k != key and any(bool(r.get(k)) for r in group)
        ]
        meta = f"{len(providers)} provider{'s' if len(providers) != 1 else ''}"
        if other_caps:
            meta += " · " + ", ".join(other_caps)
        model_items.append(
            f'<li><a href="models/{esc(model_slug)}.html">'
            f'{model_icon_html(model_id, model_icons)}'
            f'<span>{esc(model_id)}</span></a>'
            f'<span class="meta">{esc(meta)}</span></li>'
        )
    model_list = '<ul class="seo-list">' + "".join(model_items) + "</ul>"

    other_links = "".join(
        f'<li><a href="free-ai-models-with-{k.replace("_", "-")}.html">Free models with {esc(CAP_LABEL[k].lower())}</a><span class="meta">{CAP_LABEL[k]}</span></li>'
        for k in CAP_KEYS
        if k != key
    )

    main = f"""    <section class="page-head container">
{breadcrumb_html("", [("Home", "index.html"), ("Free AI models", "models.html"), (label, None)])}
      <div class="eyebrow glass-pill">
        <span class="pulse-dot" aria-hidden="true"></span>
        Capability hub · updated {esc(date_text)}
      </div>
      <h1>Free AI models with <span class="gradient-text">{esc(label)}</span></h1>
      <p class="hero-sub">
        {n_models} free AI model{'s' if n_models != 1 else ''} support {esc(label.lower())}
        at the last refresh. {esc(CAP_DESC[key])}
      </p>
      <div class="hero-actions">
        <a class="btn primary cta-btn" href="models.html">Search all free models <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14"/><path d="M13 6l6 6-6 6"/></svg></a>
        <a class="btn ghost" href="#cap-models">Jump to models</a>
      </div>
    </section>

    <section class="container info-section" id="cap-models" aria-labelledby="cap-models-title">
      <div class="section-head">
        <div>
          <span class="section-kicker">Directory</span>
          <h2 id="cap-models-title">{esc(label)}-capable free models</h2>
          <p class="section-sub">Sorted A–Z. Each link opens the model's detail page.</p>
        </div>
      </div>
      <div class="glass panel">
        {model_list}
      </div>
      <div class="glass panel prose detail-prose">
        <h2>What does {esc(label)} mean?</h2>
        <p>{esc(CAP_INTRO[key])}</p>
        <p>
          Capability flags are read from the model metadata at the last refresh
          ({esc(date_text)}). A model can appear on more than one provider, and flags can
          differ between providers; the detail page shows the per-provider breakdown.
        </p>
      </div>
      <div class="glass panel">
        <h2 class="detail-h2">Other capabilities</h2>
        <ul class="seo-list">{other_links}</ul>
      </div>
      {trust_warning_block()}
      <p class="section-sub detail-note">
        <a href="models.html">Browse all free AI models</a> ·
        <a href="index.html">Free AI Models home</a>
      </p>
    </section>"""

    structured = [
        {
            "@context": "https://schema.org",
            "@graph": [
                {
                    "@type": "CollectionPage",
                    "@id": canonical + "#webpage",
                    "url": canonical,
                    "name": title,
                    "description": description,
                    "dateModified": generated_at,
                    "isPartOf": {"@id": HOME_URL + "#website"},
                    "mainEntity": {
                        "@type": "ItemList",
                        "numberOfItems": n_models,
                        "itemListElement": [
                            {
                                "@type": "ListItem",
                                "position": i + 1,
                                "name": mid,
                                "url": f"{SITE_URL}/models/{groups[mid][0]['slug']}.html",
                            }
                            for i, mid in enumerate(sorted(groups, key=str.lower))
                        ],
                    },
                },
                breadcrumb_ld(
                    [
                        ("Home", HOME_URL),
                        ("Free AI models", SITE_URL + "/models.html"),
                        (f"Free AI models with {label}", canonical),
                    ]
                ),
            ],
        }
    ]

    return page_shell(
        title=title,
        description=description,
        canonical=canonical,
        prefix="",
        structured=structured,
        main=main,
    )


# ---------------------------------------------------------------------------
# Static blocks injected into index.html / models.html
# ---------------------------------------------------------------------------

def showcase_cards(groups: dict[str, list[dict]], model_icons: dict | None = None) -> str:
    merged = []
    for model_id, group in groups.items():
        flags = {key: any(bool(r.get(key)) for r in group) for key in CAP_KEYS}
        provider = sorted({r["provider"] for r in group}, key=str.lower)[0]
        merged.append(
            {
                "provider": provider,
                "model_id": model_id,
                "slug": group[0]["slug"],
                **flags,
            }
        )
    featured = sorted(
        merged,
        key=lambda m: (
            -cap_count(m),
            m["provider"].lower(),
            m["model_id"].lower(),
        ),
    )[:6]

    cards = []
    for index, model in enumerate(featured):
        hue = provider_hue(model["provider"])
        icon = model_icon_html(model["model_id"], model_icons)
        caps = "".join(
            f'<span class="showcase-cap" data-cap="{key}" title="{esc(CAP_LABEL[key])}">{ICON_SVGS[key]}</span>'
            for key in CAP_KEYS
            if model[key]
        )
        cards.append(
            f'<a class="showcase-card glass" href="models/{esc(model["slug"])}.html" '
            f'style="--delay:{min(index, 8) * 50}ms; --hue:{hue}">'
            f'<span class="showcase-info"><span class="showcase-name" '
            f'title="{esc(model["model_id"])}">{icon}'
            f'<span>{esc(model["model_id"])}</span></span>'
            f'<span class="showcase-meta"><span class="free-badge">Free</span></span></span>'
            f'<span class="showcase-caps" aria-hidden="true">{caps}</span>'
            f'<span class="showcase-arrow" aria-hidden="true"><svg viewBox="0 0 24 24">'
            f'<path d="M5 12h14"/><path d="M13 6l6 6-6 6"/></svg></span></a>'
        )
    return "".join(cards)


def ordered_rows(rows: list[dict]) -> list[dict]:
    """Match the directory's default sort in assets/js/app.js."""
    return sorted(
        rows,
        key=lambda r: (
            str(r.get("provider") or "").lower(),
            str(r.get("model_id") or "").lower(),
        ),
    )


def model_card_html(
    row: dict,
    index: int,
    model_icons: dict | None = None,
    provider_icons: dict | None = None,
) -> str:
    """Same markup as cardHtml() in assets/js/app.js, pre-rendered for no-JS."""
    provider = str(row.get("provider") or "unknown")
    model_id = str(row.get("model_id") or "")
    hue = provider_hue(provider)
    initial = provider.strip()[:1].upper() or "?"
    count = cap_count(row)
    icon = model_icon_html(model_id, model_icons)
    avatar = provider_avatar_html(provider, initial, provider_icons)
    chips = "".join(
        f'<span class="cap-chip {"is-on" if row.get(key) else "is-off"}" '
        f'data-cap="{key}" title="{esc(CAP_LABEL[key])} '
        f'{"supported" if row.get(key) else "not supported"}">'
        f'{ICON_SVGS[key]}<span>{esc(CAP_LABEL[key])}</span></span>'
        for key in CAP_KEYS
    )
    provider_url = str(row.get("provider_url") or "").strip()
    if provider_url:
        action = (
            f'<a class="copy-btn visit-btn" href="{esc(provider_url)}" target="_blank" '
            f'rel="noopener noreferrer" '
            f'aria-label="Visit {esc(provider)} website (opens in a new tab)">'
            f"{EXTERNAL_SVG}<span>Visit Website</span></a>"
        )
    else:
        action = (
            f'<button class="copy-btn" type="button" data-model="{esc(model_id)}" '
            f'aria-label="Copy model ID {esc(model_id)}">'
            f"{COPY_SVG}<span>Copy model ID</span></button>"
        )
    slug = str(row.get("slug") or model_id)
    return (
        f'<article class="model-card glass" '
        f'style="--delay:{min(index, 12) * 45}ms; --hue:{hue}">'
        f'<div class="card-top"><div class="provider">'
        f"{avatar}"
        f'<div class="provider-meta">'
        f'<span class="provider-name" title="{esc(provider)}">{esc(provider)}</span>'
        f'<span class="cap-count">{count}/{len(CAP_KEYS)} capabilities</span>'
        f"</div></div>"
        f'<span class="model-index" aria-hidden="true">#{index + 1:02d}</span></div>'
        f'<h3 class="model-name"><a href="models/{esc(slug)}.html">'
        f"{icon}<span>{esc(model_id)}</span></a></h3>"
        f'<div class="cap-grid">{chips}</div>'
        f"{action}</article>"
    )


def model_cards_block(
    rows: list[dict],
    model_icons: dict | None = None,
    provider_icons: dict | None = None,
) -> str:
    return "".join(
        model_card_html(row, index, model_icons, provider_icons)
        for index, row in enumerate(ordered_rows(rows))
    )


def trust_warning_block() -> str:
    return """<div class="glass panel trust-warning" role="note" aria-label="Trust and safety warning">
  <h2>Before you use these models</h2>
  <p>Third-party routers and gateways may log your prompts, apply strict rate limits, or serve a different model than the name suggests. Free access can change or disappear at any time. Do not send passwords, API keys, personal data, or confidential material to these services. Check each provider's terms and privacy policy before use.</p>
  <p>Availability and capability flags come from catalog metadata at the last refresh and have not been independently tested by this site.</p>
</div>"""


def load_changelog(data_dir: Path) -> dict:
    path = data_dir / "changelog.json"
    if not path.is_file():
        return {"entries": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"entries": []}
    if isinstance(data, dict) and isinstance(data.get("entries"), list):
        return data
    return {"entries": []}


def _changelog_items(
    items: list,
    *,
    kind: str,
    model_slugs: dict[str, str],
    provider_slugs: dict[str, str],
) -> str:
    entries = []
    for item in items:
        if kind == "model":
            model_id = str(item)
            slug = model_slugs.get(model_id)
            label = (
                f'<a href="models/{esc(slug)}.html">{esc(model_id)}</a>'
                if slug
                else esc(model_id)
            )
        elif kind == "provider":
            provider = str(item)
            slug = provider_slugs.get(provider)
            label = (
                f'<a href="providers/{esc(slug)}.html">{esc(provider)}</a>'
                if slug
                else esc(provider)
            )
        else:
            provider = str(item.get("provider", "")) if isinstance(item, dict) else ""
            model_id = str(item.get("model_id", "")) if isinstance(item, dict) else ""
            pslug = provider_slugs.get(provider)
            mslug = model_slugs.get(model_id)
            p_html = (
                f'<a href="providers/{esc(pslug)}.html">{esc(provider)}</a>'
                if pslug
                else esc(provider)
            )
            m_html = (
                f'<a href="models/{esc(mslug)}.html">{esc(model_id)}</a>'
                if mslug
                else esc(model_id)
            )
            label = f"{p_html} — {m_html}"
        entries.append(f"<li>{label}</li>")
    return '<ul class="changelog-list">' + "".join(entries) + "</ul>"


def build_changelog_page(
    payload: dict, changelog: dict, generated_at: str, date_text: str, iso: str
) -> str:
    canonical = f"{SITE_URL}/changelog.html"
    model_slugs = {row["model_id"]: row["slug"] for row in payload.get("models", [])}
    provider_slugs = {
        row["provider"]: row["provider_slug"] for row in payload.get("models", [])
    }
    entries = list(reversed(changelog.get("entries") or []))
    entry_html = []
    for index, entry in enumerate(entries):
        entry_date = str(entry.get("date") or "")
        entry_iso = iso_date(entry_date)
        entry_date_text = format_date(entry_date)
        counts = (
            f'{int(entry.get("models_count") or 0)} models · '
            f'{int(entry.get("listings_count") or 0)} listings · '
            f'{int(entry.get("providers_count") or 0)} providers'
        )
        is_latest = index == 0
        parts = []
        if entry.get("initial"):
            parts.append(
                '<p class="section-sub">Initial snapshot of the free model catalog.</p>'
            )
        else:
            groups = [
                ("Added models", "added_models", "model"),
                ("Removed models", "removed_models", "model"),
                ("Added providers", "added_providers", "provider"),
                ("Removed providers", "removed_providers", "provider"),
                ("Added provider listings", "added_listings", "listing"),
                ("Removed provider listings", "removed_listings", "listing"),
            ]
            for title, key, kind in groups:
                items = entry.get(key) or []
                if not items:
                    continue
                items_html = _changelog_items(
                    items,
                    kind=kind,
                    model_slugs=model_slugs,
                    provider_slugs=provider_slugs,
                )
                parts.append(
                    f'<details class="changelog-group"{" open" if is_latest else ""}>'
                    f"<summary>{esc(title)} ({len(items)})</summary>"
                    f"{items_html}</details>"
                )
        if not parts:
            parts.append(
                '<p class="section-sub">No model or provider changes in this refresh.</p>'
            )
        entry_html.append(
            f'<article class="glass panel changelog-entry">'
            f'<div class="changelog-head">'
            f'<h2><time datetime="{esc(entry_iso)}">{esc(entry_date_text)}</time></h2>'
            f'<span class="result-count">{esc(counts)}</span></div>'
            f'{"".join(parts)}</article>'
        )
    if not entry_html:
        entry_html.append(
            '<div class="glass panel"><p class="section-sub">'
            "No changelog entries yet. Entries appear after a refresh detects added "
            "or removed models.</p></div>"
        )

    main = f"""    <section class="page-head container">
{breadcrumb_html("", [("Home", "index.html"), ("Changelog", None)])}
      <div class="eyebrow glass-pill">
        <span class="pulse-dot" aria-hidden="true"></span>
        Changelog · updated {esc(date_text)}
      </div>
      <h1>Model <span class="gradient-text">changelog</span></h1>
      <p class="hero-sub">
        Models and providers added or removed at each refresh of the free model
        catalog. Newest changes first.
      </p>
      <div class="hero-actions">
        <a class="btn primary cta-btn" href="models.html">Browse free models <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14"/><path d="M13 6l6 6-6 6"/></svg></a>
        <a class="btn ghost" href="about.html">About &amp; contact</a>
      </div>
    </section>

    <section class="container info-section" aria-labelledby="changelog-title">
      <div class="section-head">
        <div>
          <span class="section-kicker">History</span>
          <h2 id="changelog-title">Refresh history</h2>
          <p class="section-sub">Each entry compares the new catalog snapshot with the previous one.</p>
        </div>
      </div>
      {''.join(entry_html)}
    </section>"""

    structured = [
        {
            "@context": "https://schema.org",
            "@graph": [
                {
                    "@type": "WebPage",
                    "@id": canonical + "#webpage",
                    "url": canonical,
                    "name": "Free AI Models Changelog",
                    "description": "Models and providers added or removed at each refresh of the free AI model catalog.",
                    "dateModified": generated_at,
                    "isPartOf": {"@id": HOME_URL + "#website"},
                },
                breadcrumb_ld(
                    [
                        ("Home", HOME_URL),
                        ("Changelog", canonical),
                    ]
                ),
            ],
        }
    ]

    return page_shell(
        title="Free AI Models Changelog — Models Added & Removed",
        description="Track free AI models and providers added or removed at each refresh of the Free AI Models directory.",
        canonical=canonical,
        prefix="",
        structured=structured,
        main=main,
    )


def hero_stats_block(rows: list[dict], interactive: bool) -> str:
    unique_models = len({str(r.get("model_id") or "") for r in rows})
    providers = len({str(r.get("provider") or "") for r in rows if r.get("provider")})
    parts = [
        f'<div class="stat-pill"><span class="stat-value">{unique_models}</span>'
        f'<span class="stat-label">Models</span></div>',
        f'<div class="stat-pill"><span class="stat-value">{len(rows)}</span>'
        f'<span class="stat-label">Listings</span></div>',
        f'<div class="stat-pill"><span class="stat-value">{providers}</span>'
        f'<span class="stat-label">Providers</span></div>',
    ]
    for key in CAP_KEYS:
        count = len({str(r.get("model_id") or "") for r in rows if r.get(key)})
        inner = (
            f'<span class="stat-dot" aria-hidden="true"></span>'
            f'<span class="stat-value">{count}</span>'
            f'<span class="stat-label">{esc(CAP_LABEL[key])}</span>'
        )
        if interactive:
            parts.append(
                f'<button class="stat-pill" type="button" data-cap="{key}" '
                f'aria-pressed="false" title="Filter by {esc(CAP_LABEL[key])}">'
                f"{inner}</button>"
            )
        else:
            parts.append(f'<div class="stat-pill" data-cap="{key}">{inner}</div>')
    return "".join(parts)


def updated_at_block(payload: dict) -> str:
    rows = payload.get("models") or []
    generated_at = payload.get("generated_at", "")
    if not generated_at:
        unique = len({str(r.get("model_id") or "") for r in rows})
        return f'{unique} unique model{"s" if unique != 1 else ""} indexed'
    total_fetched = payload.get("total_fetched")
    scanned = f" · {total_fetched} catalog entries scanned" if total_fetched else ""
    return (
        f'Data refreshed <time datetime="{esc(generated_at)}">'
        f"{esc(format_date(generated_at))}</time>{esc(scanned)}"
    )


def result_count_block(rows: list[dict]) -> str:
    n = len(rows)
    unique = len({str(r.get("model_id") or "") for r in rows})
    return f'{n} listings · {unique} unique models'


def caps_links_block() -> str:
    links = "".join(
        f'<a class="provider-chip" href="free-ai-models-with-{key.replace("_", "-")}.html">'
        f'Free models with {esc(CAP_LABEL[key].lower())}</a>'
        for key in CAP_KEYS
    )
    return f"""      <div class="glass panel caps-panel">
        <div>
          <span class="section-kicker">Browse by capability</span>
          <h3>Find free models for your use case</h3>
        </div>
        <div class="provider-chips">
          {links}
          <a class="provider-chip" href="models.html">All free models</a>
        </div>
      </div>"""


def all_models_block(
    payload: dict,
    model_icons: dict | None = None,
    provider_icons: dict | None = None,
) -> str:
    rows = payload["models"]
    date_text = format_date(payload.get("generated_at", ""))
    groups: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        groups[row["model_id"]].append(row)

    providers: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        providers[row["provider"]].append(row)

    def merged_caps(model_id: str) -> dict[str, bool]:
        group = groups[model_id]
        return {key: any(bool(r.get(key)) for r in group) for key in CAP_KEYS}

    # Alphabetical groups.
    letters: dict[str, list[str]] = defaultdict(list)
    for model_id in sorted(groups, key=str.lower):
        letters[model_id[:1].upper()].append(model_id)

    alpha_html = []
    for letter in sorted(letters):
        group_id = "letter-" + re.sub(r"[^a-z0-9]", "", letter.lower())
        items = []
        for mid in letters[letter]:
            group = groups[mid]
            slug = group[0]["slug"]
            caps = merged_caps(mid)
            n_prov = len({r["provider"] for r in group})
            cap_icons = "".join(
                f'<span class="index-model-cap" data-cap="{key}" title="{esc(CAP_LABEL[key])}">'
                f"{ICON_SVGS[key]}</span>"
                for key in CAP_KEYS
                if caps[key]
            )
            cap_html = (
                f'<span class="index-model-caps" aria-hidden="true">{cap_icons}</span>'
                if cap_icons
                else ""
            )
            provider_badge = (
                f'<span class="index-model-providers" title="{n_prov} providers">'
                f"{n_prov} prov</span>"
                if n_prov > 1
                else ""
            )
            meta_html = (
                f'<span class="index-model-meta">{cap_html}{provider_badge}</span>'
                if cap_html or provider_badge
                else ""
            )
            icon = model_icon_html(mid, model_icons)
            items.append(
                f'<li><a class="index-model" href="models/{esc(slug)}.html">'
                f'{icon}<span class="index-model-name">{esc(mid)}</span>'
                f"{meta_html}</a></li>"
            )
        alpha_html.append(
            f'<div class="alpha-group" id="{group_id}">'
            f'<div class="alpha-head"><h3 class="alpha-letter">{esc(letter)}</h3>'
            f'<span class="alpha-count">{len(letters[letter])} model'
            f'{"s" if len(letters[letter]) != 1 else ""}</span></div>'
            f'<ul class="alpha-list">{"".join(items)}</ul></div>'
        )

    alpha_nav = "".join(
        f'<a href="#letter-{re.sub(r"[^a-z0-9]", "", letter.lower())}">{esc(letter)}</a>'
        for letter in sorted(letters)
    )

    provider_links = "".join(
        f'<a class="index-provider" href="providers/{esc(providers[p][0]["provider_slug"])}.html" '
        f'style="--hue:{provider_hue(p)}">'
        f'{index_avatar_html(p, provider_icons)}'
        f'<span class="index-provider-name">{esc(p)}</span>'
        f'<span class="index-count">{len({r["model_id"] for r in providers[p]})}</span></a>'
        for p in sorted(providers, key=str.lower)
    )
    cap_links = "".join(
        f'<a class="index-cap" data-cap="{key}" href="free-ai-models-with-{key.replace("_", "-")}.html">'
        f'<span class="index-cap-icon" aria-hidden="true">{ICON_SVGS[key]}</span>'
        f'<span class="index-cap-text"><span class="index-cap-label">{esc(CAP_LABEL[key])}</span>'
        f'<span class="index-cap-count">'
        f'{sum(1 for group in groups.values() if any(r.get(key) for r in group))} models</span>'
        f'</span></a>'
        for key in CAP_KEYS
    )

    n_models = len(groups)
    n_providers = len(providers)

    return f"""    <section id="all-models" class="container info-section index-section" aria-labelledby="all-models-title" hidden>
      <div class="section-head">
        <div>
          <span class="section-kicker">Index</span>
          <h2 id="all-models-title">All free AI models A–Z</h2>
          <p class="section-sub">
            {n_models} unique free AI model{'s' if n_models != 1 else ''} across
            {n_providers} provider{'s' if n_providers != 1 else ''}, refreshed
            {esc(date_text)}. Jump to a provider, a capability or a letter.
          </p>
        </div>
        <div class="index-stats">
          <span class="result-count">{n_models} unique models</span>
          <span class="result-count">{n_providers} providers</span>
        </div>
      </div>

      <div class="index-panels">
        <div class="glass index-panel">
          <div class="index-panel-head">
            <span class="index-panel-badge" aria-hidden="true">
              <svg viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/></svg>
            </span>
            <div>
              <span class="index-panel-kicker">Providers</span>
              <h3>Browse by provider</h3>
            </div>
          </div>
          <div class="index-providers">{provider_links}</div>
        </div>

        <div class="glass index-panel">
          <div class="index-panel-head">
            <span class="index-panel-badge" aria-hidden="true">
              <svg viewBox="0 0 24 24"><path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3Z"/><path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8L19 15Z"/></svg>
            </span>
            <div>
              <span class="index-panel-kicker">Capabilities</span>
              <h3>Browse by capability</h3>
            </div>
          </div>
          <div class="index-caps">{cap_links}</div>
        </div>
      </div>

      <nav class="alpha-nav glass" aria-label="Jump to letter">
        <span class="alpha-nav-label">Jump to</span>
        {alpha_nav}
      </nav>

      <div class="glass index-directory">
        {''.join(alpha_html)}
      </div>
    </section>"""


# ---------------------------------------------------------------------------
# Sitemap / robots
# ---------------------------------------------------------------------------

def build_sitemap(payload: dict, model_slugs: list[str], provider_slugs: list[str]) -> str:
    lastmod = iso_date(payload.get("generated_at", ""))
    entries: list[tuple[str, str, str]] = [
        (HOME_URL, "daily", "1.0"),
        (f"{SITE_URL}/models.html", "daily", "0.9"),
    ]
    for key in CAP_KEYS:
        entries.append(
            (f"{SITE_URL}/free-ai-models-with-{key.replace('_', '-')}.html", "weekly", "0.8")
        )
    for pslug in sorted(provider_slugs):
        entries.append((f"{SITE_URL}/providers/{pslug}.html", "weekly", "0.7"))
    for mslug in sorted(model_slugs):
        entries.append((f"{SITE_URL}/models/{mslug}.html", "weekly", "0.6"))
    entries.append((f"{SITE_URL}/changelog.html", "daily", "0.5"))
    entries.append((f"{SITE_URL}/about.html", "monthly", "0.4"))
    entries.append((f"{SITE_URL}/privacy.html", "yearly", "0.2"))

    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc, freq, priority in entries:
        lines.append("  <url>")
        lines.append(f"    <loc>{esc(loc)}</loc>")
        lines.append(f"    <lastmod>{lastmod}</lastmod>")
        lines.append(f"    <changefreq>{freq}</changefreq>")
        lines.append(f"    <priority>{priority}</priority>")
        lines.append("  </url>")
    lines.append("</urlset>")
    return "\n".join(lines) + "\n"


ROBOTS_TEXT = f"""User-agent: *
Allow: /

Sitemap: {SITE_URL}/sitemap.xml
"""


# ---------------------------------------------------------------------------
# Markers in index.html / models.html
# ---------------------------------------------------------------------------

def replace_markers(text: str, start: str, end: str, content: str, label: str) -> str:
    pattern = re.compile(re.escape(start) + r".*?" + re.escape(end), re.DOTALL)
    if not pattern.search(text):
        raise SystemExit(
            f"error: markers {start} / {end} not found in {label}. "
            "Add them to the HTML file before running build_seo.py."
        )
    replacement = start + "\n" + content + "\n" + end
    return pattern.sub(lambda _: replacement, text, count=1)


# ---------------------------------------------------------------------------
# Main build
# ---------------------------------------------------------------------------

def load_payload(data_dir: Path, root: Path) -> dict:
    path = data_dir / "models.json"
    if not path.is_file():
        raise SystemExit(f"error: {path} not found. Run scripts/update_models.py first.")
    payload = json.loads(path.read_text(encoding="utf-8"))
    rows = payload.get("models")
    if not isinstance(rows, list) or not rows:
        raise SystemExit(f"error: {path} has no models. Refusing to build empty SEO pages.")

    before = [(row.get("slug"), row.get("provider_slug")) for row in rows]
    assign_slugs(rows)
    changed = before != [(row.get("slug"), row.get("provider_slug")) for row in rows]
    if changed:
        atomic_write(path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
        atomic_write(data_dir / "models.js", models_js_text(payload))
    return payload


def build(data_dir: Path | None = None, root: Path | None = None) -> int:
    data_dir = data_dir or DEFAULT_DATA_DIR
    root = root or PROJECT_ROOT
    payload = load_payload(data_dir, root)
    providers_meta = load_providers(data_dir)
    model_icons = load_model_icons(data_dir)
    provider_icons = load_provider_icons(data_dir)
    changelog = load_changelog(data_dir)
    rows = payload["models"]
    generated_at = payload.get("generated_at", "")
    date_text = format_date(generated_at)
    iso = iso_date(generated_at)

    groups: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        groups[row["model_id"]].append(row)

    group_masks: dict[str, int] = {}
    ids_by_mask: dict[int, list[str]] = defaultdict(list)
    for model_id, group in groups.items():
        mask = 0
        for index, key in enumerate(CAP_KEYS):
            if any(bool(r.get(key)) for r in group):
                mask |= 1 << index
        group_masks[model_id] = mask
        ids_by_mask[mask].append(model_id)
    for mask in ids_by_mask:
        ids_by_mask[mask].sort(key=str.lower)

    # Clean generated directories so removed models/providers don't linger.
    models_dir = root / "models"
    providers_dir = root / "providers"
    for directory in (models_dir, providers_dir):
        directory.mkdir(parents=True, exist_ok=True)
        for old in directory.glob("*.html"):
            old.unlink()

    model_slugs = []
    for model_id, group in groups.items():
        slug = group[0]["slug"]
        model_slugs.append(slug)
        page = build_model_page(
            model_id, group, groups, generated_at, date_text, iso,
            providers_meta=providers_meta,
            group_masks=group_masks,
            ids_by_mask=ids_by_mask,
            model_icons=model_icons,
            provider_icons=provider_icons,
        )
        atomic_write(models_dir / f"{slug}.html", page)

    provider_groups: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        provider_groups[row["provider"]].append(row)

    provider_slugs = []
    for provider, group in provider_groups.items():
        pslug = group[0]["provider_slug"]
        provider_slugs.append(pslug)
        page = build_provider_page(
            provider, group, generated_at, date_text, iso,
            providers_meta=providers_meta,
            model_icons=model_icons,
        )
        atomic_write(providers_dir / f"{pslug}.html", page)

    for key in CAP_KEYS:
        page = build_capability_page(
            key, rows, generated_at, date_text, iso,
            model_icons=model_icons,
        )
        slug = f"free-ai-models-with-{key.replace('_', '-')}"
        atomic_write(root / f"{slug}.html", page)

    atomic_write(
        root / "changelog.html",
        build_changelog_page(payload, changelog, generated_at, date_text, iso),
    )

    atomic_write(
        root / "sitemap.xml",
        build_sitemap(payload, model_slugs, provider_slugs),
    )
    atomic_write(root / "robots.txt", ROBOTS_TEXT)

    # Refresh the crawlable blocks inside index.html and models.html.
    index_path = root / "index.html"
    index_text = index_path.read_text(encoding="utf-8")
    index_text = replace_markers(
        index_text,
        "<!-- SEO:SHOWCASE:START -->",
        "<!-- SEO:SHOWCASE:END -->",
        showcase_cards(groups, model_icons),
        "index.html",
    )
    index_text = replace_markers(
        index_text,
        "<!-- SEO:CAPS:START -->",
        "<!-- SEO:CAPS:END -->",
        caps_links_block(),
        "index.html",
    )
    index_text = replace_markers(
        index_text,
        "<!-- SEO:HERO-STATS:START -->",
        "<!-- SEO:HERO-STATS:END -->",
        hero_stats_block(rows, interactive=False),
        "index.html",
    )
    index_text = replace_markers(
        index_text,
        "<!-- SEO:UPDATED-AT:START -->",
        "<!-- SEO:UPDATED-AT:END -->",
        updated_at_block(payload),
        "index.html",
    )
    index_text = replace_markers(
        index_text,
        "<!-- SEO:TRUST-WARNING:START -->",
        "<!-- SEO:TRUST-WARNING:END -->",
        trust_warning_block(),
        "index.html",
    )
    atomic_write(index_path, index_text)

    models_path = root / "models.html"
    models_text = models_path.read_text(encoding="utf-8")
    models_text = replace_markers(
        models_text,
        "<!-- SEO:ALL-MODELS:START -->",
        "<!-- SEO:ALL-MODELS:END -->",
        all_models_block(payload, model_icons, provider_icons),
        "models.html",
    )
    models_text = replace_markers(
        models_text,
        "<!-- SEO:MODELS-GRID:START -->",
        "<!-- SEO:MODELS-GRID:END -->",
        model_cards_block(rows, model_icons, provider_icons),
        "models.html",
    )
    models_text = replace_markers(
        models_text,
        "<!-- SEO:HERO-STATS:START -->",
        "<!-- SEO:HERO-STATS:END -->",
        hero_stats_block(rows, interactive=True),
        "models.html",
    )
    models_text = replace_markers(
        models_text,
        "<!-- SEO:UPDATED-AT:START -->",
        "<!-- SEO:UPDATED-AT:END -->",
        updated_at_block(payload),
        "models.html",
    )
    models_text = replace_markers(
        models_text,
        "<!-- SEO:RESULT-COUNT:START -->",
        "<!-- SEO:RESULT-COUNT:END -->",
        result_count_block(rows),
        "models.html",
    )
    models_text = replace_markers(
        models_text,
        "<!-- SEO:TRUST-WARNING:START -->",
        "<!-- SEO:TRUST-WARNING:END -->",
        trust_warning_block(),
        "models.html",
    )
    atomic_write(models_path, models_text)

    print(
        f"Built SEO pages: {len(model_slugs)} model pages, "
        f"{len(provider_slugs)} provider pages, {len(CAP_KEYS)} capability pages, "
        f"sitemap.xml ({len(model_slugs) + len(provider_slugs) + len(CAP_KEYS) + 5} URLs), "
        "robots.txt and static index blocks."
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help="Directory containing models.json (default: data)",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=PROJECT_ROOT,
        help="Website root directory (default: project root)",
    )
    args = parser.parse_args()
    return build(data_dir=args.data_dir, root=args.root)


if __name__ == "__main__":
    sys.exit(main())
