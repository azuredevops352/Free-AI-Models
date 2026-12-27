#!/usr/bin/env python3
"""Keep provider website URLs in sync with the providers in data/models.json.

URLs are found with the MCP free search tool (by the refresh skill or a human)
and stored in data/provider_urls.json. This script never searches the web or
guesses domains:

  - A provider already in provider_urls.json keeps its URL.
  - A new provider is reported so its website can be found with web search
    and added with --set.
  - Every model row gets a provider_url from the mapping, so new models from
    an already-known provider automatically get that provider's URL.

Usage:
    python3 scripts/find_provider_urls.py
    python3 scripts/find_provider_urls.py --set tokenrouter=https://example.com
    python3 scripts/find_provider_urls.py --json
    python3 scripts/find_provider_urls.py --missing-only

``--set`` also patches data/models.json and data/models.js and rebuilds the
SEO pages, so the new provider URL is used everywhere immediately.

data/provider_urls.json format:

    {
      "updated_at": "2026-12-26T17:00:00Z",
      "providers": {
        "openrouter": "https://openrouter.ai",
        "cline": "https://cline.bot"
      }
    }
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = PROJECT_ROOT / "data"
MAPPING_NAME = "provider_urls.json"


def utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _clean_url(value: object) -> str:
    url = str(value or "").strip()
    if url.startswith(("http://", "https://")):
        return url
    return ""


def _read_json(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def load_mapping(path: Path) -> dict[str, str]:
    """Read provider -> URL from provider_urls.json (accepts legacy nested entries)."""
    providers = _read_json(path).get("providers")
    if not isinstance(providers, dict):
        return {}
    mapping: dict[str, str] = {}
    for name, entry in providers.items():
        if isinstance(entry, dict):
            url = _clean_url(entry.get("url"))
        else:
            url = _clean_url(entry)
        if url:
            mapping[str(name)] = url
    return mapping


def load_no_website(path: Path) -> set[str]:
    """Providers known to have no website (e.g. internal router combos)."""
    values = _read_json(path).get("no_website")
    if not isinstance(values, list):
        return set()
    return {str(value).strip() for value in values if str(value).strip()}


def save_mapping(
    path: Path, mapping: dict[str, str], no_website: set[str] | None = None
) -> None:
    payload: dict = {
        "updated_at": utc_now(),
        "providers": {name: mapping[name] for name in sorted(mapping, key=str.lower)},
    }
    if no_website:
        payload["no_website"] = sorted(no_website, key=str.lower)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def set_provider_url(mapping_path: Path, provider: str, url: str) -> dict[str, str]:
    if not _clean_url(url):
        raise ValueError(f"invalid URL for {provider}: {url!r}")
    mapping = load_mapping(mapping_path)
    no_website = load_no_website(mapping_path)
    provider = provider.strip()
    mapping[provider] = url.strip()
    no_website.discard(provider)
    save_mapping(mapping_path, mapping, no_website)
    return mapping


def mark_no_website(mapping_path: Path, provider: str) -> dict[str, str]:
    mapping = load_mapping(mapping_path)
    no_website = load_no_website(mapping_path)
    provider = provider.strip()
    mapping.pop(provider, None)
    no_website.add(provider)
    save_mapping(mapping_path, mapping, no_website)
    return mapping


def providers_in_data(data_dir: Path) -> list[str]:
    path = data_dir / "models.json"
    if not path.is_file():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    models = payload.get("models") or []
    return sorted(
        {m["provider"] for m in models if isinstance(m, dict) and m.get("provider")},
        key=str.lower,
    )


def missing_providers(
    providers: list[str], mapping: dict[str, str], no_website: set[str] | None = None
) -> list[str]:
    skipped = no_website or set()
    return [
        provider
        for provider in providers
        if not mapping.get(provider) and provider not in skipped
    ]


def apply_provider_urls(
    rows: list[dict], mapping: dict[str, str], no_website: set[str] | None = None
) -> list[str]:
    """Attach provider_url to every model row. Returns providers with no URL."""
    skipped = no_website or set()
    missing = sorted(
        {
            row["provider"]
            for row in rows
            if not mapping.get(row.get("provider", ""))
            and row.get("provider", "") not in skipped
        },
        key=str.lower,
    )
    for row in rows:
        url = mapping.get(row.get("provider", ""), "")
        if url:
            row["provider_url"] = url
        else:
            row.pop("provider_url", None)
    return missing


def patch_data_files(
    data_dir: Path, mapping: dict[str, str], no_website: set[str] | None = None
) -> list[str]:
    """Refresh provider_url in existing data/models.json and data/models.js."""
    json_path = data_dir / "models.json"
    if not json_path.is_file():
        return []
    try:
        payload = json.loads(json_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    rows = payload.get("models")
    if not isinstance(rows, list):
        return []
    missing = apply_provider_urls(rows, mapping, no_website)
    json_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    js_path = data_dir / "models.js"
    if js_path.is_file():
        js_path.write_text(
            "window.MODELS_DATA = "
            + json.dumps(payload, indent=2, ensure_ascii=False)
            + ";\n",
            encoding="utf-8",
        )
    return missing


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help="Directory with models.json and provider_urls.json (default: data)",
    )
    parser.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="PROVIDER=URL",
        help="add or update a provider website URL (repeatable)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="print the provider -> URL mapping as JSON",
    )
    parser.add_argument(
        "--missing-only",
        action="store_true",
        help="print only provider names that still need a URL (one per line)",
    )
    parser.add_argument(
        "--no-website",
        action="append",
        default=[],
        metavar="PROVIDER",
        help="mark a provider as having no website so it is not reported again",
    )
    parser.add_argument(
        "--no-build",
        action="store_true",
        help="with --set/--no-website, skip rebuilding the SEO pages",
    )
    args = parser.parse_args()

    mapping_path = args.data_dir / MAPPING_NAME

    if args.set or args.no_website:
        no_website = load_no_website(mapping_path)
        if args.set:
            for item in args.set:
                if "=" not in item:
                    parser.error("--set expects PROVIDER=URL")
                provider, url = item.split("=", 1)
                try:
                    set_provider_url(mapping_path, provider, url)
                except ValueError as exc:
                    parser.error(str(exc))
            no_website = load_no_website(mapping_path)
        if args.no_website:
            for provider in args.no_website:
                mark_no_website(mapping_path, provider)
            no_website = load_no_website(mapping_path)
        mapping = load_mapping(mapping_path)
        missing = patch_data_files(args.data_dir, mapping, no_website)
        if not args.json and not args.missing_only:
            print(f"Saved {len(mapping)} provider URLs -> {mapping_path}")
            if missing:
                print("Still missing URLs for: " + ", ".join(missing))
        if not args.no_build:
            root = args.data_dir.resolve().parent
            if (root / "models.html").is_file() and (root / "index.html").is_file():
                try:
                    from build_seo import build as build_seo_pages

                    build_seo_pages(data_dir=args.data_dir, root=root)
                    print("Rebuilt model/provider/capability pages with the updated URLs.")
                except Exception as exc:  # noqa: BLE001 - mapping is saved; report failure
                    print(
                        f"warning: SEO pages were not rebuilt: {exc}", file=sys.stderr
                    )
            else:
                print(
                    "note: SEO pages not rebuilt (no website root next to data dir).",
                    file=sys.stderr,
                )

    providers = providers_in_data(args.data_dir)
    mapping = load_mapping(mapping_path)
    no_website = load_no_website(mapping_path)
    missing = missing_providers(providers, mapping, no_website)

    if args.json:
        print(json.dumps(mapping, indent=2, ensure_ascii=False))
        return 0
    if args.missing_only:
        for provider in missing:
            print(provider)
        return 0

    print(
        f"Providers: {len(providers)} · URLs known: {len(providers) - len(missing) - len(no_website & set(providers))}"
        f" · missing: {len(missing)}"
    )
    if missing:
        print("Provider(s) needing a website URL (find with MCP free search, then --set):")
        for provider in missing:
            print(f"  - {provider}")
        print(
            "  add: python3 scripts/find_provider_urls.py --set "
            f"{missing[0]}=https://example.com"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
