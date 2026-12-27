#!/usr/bin/env python3
"""Fetch OmniRoute's /v1/models, keep free OK models, and update the site.

Usage:
    OMNIROUTE_API_KEY='sk-...' python3 scripts/update_models.py
    python3 scripts/update_models.py --base-url http://localhost:20128/v1 --output-dir data

The API key is read from --api-key, the OMNIROUTE_API_KEY environment variable,
or a .env file in the project root (copy .env.example to .env).

Writes:
    data/models.json     - raw data for the website (fetch fallback)
    data/models.js       - same data as a script, so index.html works from file://
    data/models.csv      - spreadsheet-friendly copy
    data/changelog.json  - added/removed models, providers and listings per refresh

After writing the data it also runs scripts/build_seo.py to regenerate the
static model/provider/capability/changelog pages, sitemap.xml, robots.txt and
the crawlable index blocks inside index.html and models.html.

Each model row gets a ``provider_url`` from data/provider_urls.json (see
scripts/find_provider_urls.py). New providers without a URL are reported so
their website can be found with web search and added to the mapping.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_BASE_URL = "http://localhost:20128/v1"
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "data"
CONFIGURED_PROVIDERS_CLI = ["omniroute", "providers", "list", "--json"]
FREE_CATALOG_CLI = [
    "omniroute",
    "--output",
    "json",
    "api",
    "free-models",
    "get-api-free-models",
]
CUSTOM_ENDPOINT_PREFIX = "openai-compatible-chat-"
FIELDS = [
    "provider",
    "model_id",
    "reasoning",
    "tool_calling",
    "vision",
    "thinking",
    "context_length",
    "max_input_tokens",
    "max_output_tokens",
]
TOKEN_FIELDS = ["context_length", "max_input_tokens", "max_output_tokens"]


def load_dotenv(path: Path) -> None:
    """Load simple KEY=VALUE pairs from .env without overriding real env vars."""
    if not path.is_file():
        return
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):]
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def fetch_models(base_url: str, api_key: str) -> list[dict]:
    url = base_url.rstrip("/") + "/models"
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        payload = json.load(resp)
    models = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(models, list):
        raise ValueError("Unexpected response: 'data' is missing or is not a list")
    return models


def model_flags(model: dict) -> dict[str, bool]:
    caps = model.get("capabilities") or {}
    thinking = bool(
        caps.get("thinking")
        or caps.get("supportsThinking")
        or model.get("thinking")
        or model.get("supportsThinking")
    )
    return {
        "reasoning": bool(caps.get("reasoning")),
        "tool_calling": bool(caps.get("tool_calling")),
        "vision": bool(caps.get("vision")),
        "thinking": thinking,
    }


def int_or_none(value: object) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


FREE_FLAG_KEYS = ("isFree", "is_free", "free")
NON_PRICE_KEYS = {
    "discount",
    "multiplier",
    "coefficient",
    "prompt_tokens_threshold",
    "threshold",
}


def _as_record(value: object) -> dict | None:
    return value if isinstance(value, dict) else None


def _to_price(value: object) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str) and value.strip():
        try:
            return float(value)
        except ValueError:
            return None
    return None


def _has_positive_price(value: object, depth: int = 0) -> bool:
    if depth > 4:
        return False
    if isinstance(value, list):
        return any(_has_positive_price(item, depth + 1) for item in value)
    record = _as_record(value)
    if record is not None:
        return any(
            key not in NON_PRICE_KEYS and _has_positive_price(item, depth + 1)
            for key, item in record.items()
        )
    if isinstance(value, bool):
        return False
    price = _to_price(value)
    return price is not None and price > 0


def _has_paid_evidence(model: dict) -> bool:
    pricing = _as_record(model.get("pricing"))
    for source in (model, pricing):
        if not source:
            continue
        for key in FREE_FLAG_KEYS:
            if source.get(key) is False:
                return True
    return pricing is not None and _has_positive_price(pricing)


def _first_price(pricing: dict, keys: tuple[str, ...]) -> float | None:
    for key in keys:
        price = _to_price(pricing.get(key))
        if price is not None:
            return price
    return None


def _has_zero_pricing(model: dict) -> bool:
    pricing = _as_record(model.get("pricing"))
    if not pricing:
        return False
    prompt = _first_price(pricing, ("prompt", "input"))
    completion = _first_price(pricing, ("completion", "output"))
    return prompt == 0 and completion == 0


def is_free_model(model: dict) -> bool:
    """Whether a catalog entry is free.

    A model is free when its id has a ``:free`` suffix or a free variant
    (``-free``, ``/free``, ``best-free``, etc.), its pricing is zero, or it
    carries an explicit free flag. Any positive price or explicit false free
    flag vetoes it.
    """
    if _has_paid_evidence(model):
        return False
    pricing = _as_record(model.get("pricing"))
    for source in (model, pricing):
        if not source:
            continue
        for key in FREE_FLAG_KEYS:
            if source.get(key) is True:
                return True
    raw_id = str(model.get("id") or "")
    last_segment = raw_id.rsplit("/", 1)[-1].lower()
    if "free" in last_segment:
        return True
    if _has_zero_pricing(model):
        return True
    tags = model.get("tags")
    if isinstance(tags, list) and any(
        isinstance(tag, str) and tag.strip().lower() == "free" for tag in tags
    ):
        return True
    return False


def extract_rows(models: list[dict]) -> list[dict]:
    """List free catalog models that enable a tracked capability, with canonical root id.

    Models that do not enable at least one of reasoning, tool_calling, vision
    or thinking are skipped, and only free models are kept, so paid or
    non-capability models never appear on the site.
    """
    rows = []
    seen = set()

    for model in models:
        if not isinstance(model, dict):
            continue
        raw_id = str(model.get("id") or "").strip()
        if not raw_id:
            continue
        provider = str(
            model.get("owned_by") or raw_id.split("/", 1)[0]
        ).strip()
        root = str(model.get("root") or "").strip()
        if root:
            model_id = root
        else:
            # Fall back to the raw id with a leading "<provider>/" removed.
            model_id = raw_id
            prefix = provider + "/"
            if provider and model_id.lower().startswith(prefix.lower()):
                model_id = model_id[len(prefix):]
        model_id = model_id.strip()
        if not model_id:
            continue
        flags = model_flags(model)
        if not any(flags.values()):
            continue
        if not is_free_model(model):
            continue
        row = {
            "provider": provider,
            "model_id": model_id,
            **flags,
            **{field: int_or_none(model.get(field)) for field in TOKEN_FIELDS},
        }
        key = tuple(row[field] for field in FIELDS)
        if key in seen:
            continue
        seen.add(key)
        rows.append(row)

    rows.sort(key=lambda r: (r["provider"].lower(), r["model_id"].lower()))
    return rows


def _run_cli_json(
    command: list[str], timeout: int = 90, base_url: str = ""
) -> object | None:
    """Run an OmniRoute CLI command that prints JSON; None when unavailable."""
    env = os.environ.copy()
    server_root = (base_url or env.get("OMNIROUTE_BASE_URL", "")).rstrip("/")
    if server_root.endswith("/v1"):
        # The /api/* endpoints live at the server root, not under /v1.
        env["OMNIROUTE_BASE_URL"] = server_root[:-3]
    try:
        proc = subprocess.run(
            command, capture_output=True, text=True, timeout=timeout, env=env
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    output = proc.stdout
    start = output.find("{")
    if start == -1:
        return None
    try:
        return json.loads(output[start:])
    except json.JSONDecodeError:
        return None


def fetch_configured_named_providers(base_url: str = "") -> list[str]:
    """Named provider connections configured in OmniRoute, deduplicated.

    Multiple connections for the same provider (several API keys) collapse to
    one name. Custom ``openai-compatible-chat-*`` endpoints are unnamed and
    behave like duplicates, so they are skipped.
    """
    payload = _run_cli_json(CONFIGURED_PROVIDERS_CLI, base_url=base_url)
    if not isinstance(payload, dict):
        return []
    connections = payload.get("providers")
    if not isinstance(connections, list):
        return []
    names = set()
    for connection in connections:
        if not isinstance(connection, dict):
            continue
        provider = str(connection.get("provider") or "").strip()
        if not provider or provider.startswith(CUSTOM_ENDPOINT_PREFIX):
            continue
        names.add(provider)
    return sorted(names, key=str.lower)


def fetch_free_catalog(base_url: str = "") -> list[dict]:
    """OmniRoute's own free-model catalog (provider + modelId rows)."""
    payload = _run_cli_json(FREE_CATALOG_CLI, base_url=base_url)
    if not isinstance(payload, dict):
        return []
    rows = payload.get("models")
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, dict)]


def _root_model_id(model: dict, provider: str) -> str:
    root = str(model.get("root") or "").strip()
    if root:
        return root
    raw_id = str(model.get("id") or "").strip()
    prefix = provider + "/"
    if provider and raw_id.lower().startswith(prefix.lower()):
        raw_id = raw_id[len(prefix):]
    return raw_id.strip()


def configured_free_rows(
    models: list[dict],
    configured_providers: list[str],
    free_catalog: list[dict],
) -> tuple[list[dict], dict[str, int]]:
    """Free rows for configured named providers from OmniRoute's free catalog.

    ``is_free_model`` misses free models whose /v1/models entry carries no
    pricing or free marker, which is common for providers whose free catalog is
    maintained by OmniRoute itself. For providers configured in OmniRoute, the
    server's free-model catalog decides which models are free; the matching
    /v1/models entry supplies capability and token metadata.
    """
    configured = set(configured_providers)
    by_provider: dict[str, list[dict]] = {}
    for model in models:
        if not isinstance(model, dict):
            continue
        provider = str(
            model.get("owned_by") or str(model.get("id") or "").split("/", 1)[0]
        ).strip()
        if provider in configured:
            by_provider.setdefault(provider, []).append(model)

    rows = []
    stats = {"matched": 0, "unmatched": 0, "no_capabilities": 0}
    for entry in free_catalog:
        provider = str(entry.get("provider") or "").strip()
        if provider not in configured:
            continue
        model_id = str(entry.get("modelId") or "").strip()
        if not model_id:
            continue
        full_id = f"{provider}/{model_id}".lower()
        match = None
        for model in by_provider.get(provider, []):
            raw_id = str(model.get("id") or "").strip()
            if (
                raw_id.lower() == full_id
                or _root_model_id(model, provider).lower() == model_id.lower()
            ):
                match = model
                break
        if match is None:
            stats["unmatched"] += 1
            continue
        stats["matched"] += 1
        flags = model_flags(match)
        if not any(flags.values()):
            stats["no_capabilities"] += 1
            continue
        rows.append(
            {
                "provider": provider,
                "model_id": _root_model_id(match, provider),
                **flags,
                **{field: int_or_none(match.get(field)) for field in TOKEN_FIELDS},
            }
        )

    rows.sort(key=lambda r: (r["provider"].lower(), r["model_id"].lower()))
    return rows, stats


def merge_rows(*groups: list[dict]) -> list[dict]:
    """Combine row lists, keeping one row per (provider, model_id)."""
    merged: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for rows in groups:
        for row in rows:
            key = (row["provider"], row["model_id"])
            if key in seen:
                continue
            seen.add(key)
            merged.append(row)
    merged.sort(key=lambda r: (r["provider"].lower(), r["model_id"].lower()))
    return merged


def slugify(value: str) -> str:
    """URL-safe slug that keeps dots (so 'v4.1' and 'v4-1' stay distinct)."""
    slug = re.sub(r"[^a-z0-9.-]+", "-", str(value).strip().lower())
    slug = re.sub(r"-{2,}", "-", slug).strip("-.")
    return slug or "model"


def _slug_map(values: list[str]) -> dict[str, str]:
    """Map each distinct value to a unique slug; collisions get a stable hash suffix."""
    by_base: dict[str, list[str]] = {}
    for value in sorted(set(values)):
        by_base.setdefault(slugify(value), []).append(value)
    mapping: dict[str, str] = {}
    for base, group in by_base.items():
        if len(group) == 1:
            mapping[group[0]] = base
        else:
            for value in group:
                digest = hashlib.sha1(value.encode("utf-8")).hexdigest()[:6]
                mapping[value] = f"{base}-{digest}"
    return mapping


def assign_slugs(rows: list[dict]) -> None:
    """Attach a unique slug to each row; colliding slugs get a stable hash suffix."""
    model_map = _slug_map([row["model_id"] for row in rows])
    provider_map = _slug_map([row["provider"] for row in rows])
    for row in rows:
        row["slug"] = model_map[row["model_id"]]
        row["provider_slug"] = provider_map[row["provider"]]


def build_payload(models: list[dict], rows: list[dict]) -> dict:
    return {
        "generated_at": datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z"),
        "source": "Free AI Models",
        "total_fetched": len(models),
        "count": len(rows),
        "providers": sorted({r["provider"] for r in rows}, key=str.lower),
        "models": rows,
    }


def _snapshot_counts(payload: dict) -> dict:
    rows = payload.get("models") or []
    models = {r.get("model_id") for r in rows if r.get("model_id")}
    providers = {r.get("provider") for r in rows if r.get("provider")}
    return {
        "models_count": len(models),
        "listings_count": len(rows),
        "providers_count": len(providers),
    }


def _baseline_entry(payload: dict) -> dict:
    return {
        "date": payload.get("generated_at") or "",
        "initial": True,
        **_snapshot_counts(payload),
        "added_models": [],
        "removed_models": [],
        "added_listings": [],
        "removed_listings": [],
        "added_providers": [],
        "removed_providers": [],
    }


def record_changelog(path: Path, previous: dict | None, current: dict) -> bool:
    """Append an entry to data/changelog.json when the free model set changed."""
    changelog: dict = {"updated_at": "", "entries": []}
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and isinstance(loaded.get("entries"), list):
                changelog = loaded
        except (OSError, json.JSONDecodeError):
            pass

    if not isinstance(previous, dict):
        if changelog.get("entries"):
            return False
        changelog["entries"] = [_baseline_entry(current)]
        changelog["updated_at"] = current.get("generated_at") or ""
        atomic_write(path, json.dumps(changelog, indent=2, ensure_ascii=False) + "\n")
        return True

    if not changelog.get("entries"):
        changelog["entries"] = [_baseline_entry(previous)]

    prev_rows = previous.get("models") or []
    curr_rows = current.get("models") or []
    prev_models = {r.get("model_id") for r in prev_rows if r.get("model_id")}
    curr_models = {r.get("model_id") for r in curr_rows if r.get("model_id")}
    prev_pairs = {
        (r.get("provider"), r.get("model_id"))
        for r in prev_rows
        if r.get("provider") and r.get("model_id")
    }
    curr_pairs = {
        (r.get("provider"), r.get("model_id"))
        for r in curr_rows
        if r.get("provider") and r.get("model_id")
    }
    prev_providers = {r.get("provider") for r in prev_rows if r.get("provider")}
    curr_providers = {r.get("provider") for r in curr_rows if r.get("provider")}

    added_models = sorted(curr_models - prev_models, key=str.lower)
    removed_models = sorted(prev_models - curr_models, key=str.lower)
    added_listings = sorted(
        curr_pairs - prev_pairs, key=lambda pair: (str(pair[0]).lower(), str(pair[1]).lower())
    )
    removed_listings = sorted(
        prev_pairs - curr_pairs, key=lambda pair: (str(pair[0]).lower(), str(pair[1]).lower())
    )
    added_providers = sorted(curr_providers - prev_providers, key=str.lower)
    removed_providers = sorted(prev_providers - curr_providers, key=str.lower)

    if not any(
        (
            added_models,
            removed_models,
            added_listings,
            removed_listings,
            added_providers,
            removed_providers,
        )
    ):
        if not path.is_file():
            changelog["updated_at"] = previous.get("generated_at") or ""
            atomic_write(path, json.dumps(changelog, indent=2, ensure_ascii=False) + "\n")
            return True
        return False

    entry = {
        "date": current.get("generated_at") or "",
        "initial": False,
        **_snapshot_counts(current),
        "added_models": added_models,
        "removed_models": removed_models,
        "added_listings": [
            {"provider": provider, "model_id": model_id}
            for provider, model_id in added_listings
        ],
        "removed_listings": [
            {"provider": provider, "model_id": model_id}
            for provider, model_id in removed_listings
        ],
        "added_providers": added_providers,
        "removed_providers": removed_providers,
    }
    changelog["entries"].append(entry)
    changelog["updated_at"] = entry["date"]
    atomic_write(path, json.dumps(changelog, indent=2, ensure_ascii=False) + "\n")
    return True


def atomic_write(path: Path, text: str) -> None:
    """Write via a temp file in the same directory, then replace atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(
        dir=str(path.parent), prefix=path.name + ".", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
        os.replace(tmp_path, path)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def csv_text(rows: list[dict]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer, fieldnames=FIELDS, lineterminator="\n", extrasaction="ignore"
    )
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def models_js_text(payload: dict) -> str:
    return "window.MODELS_DATA = " + json.dumps(payload, indent=2, ensure_ascii=False) + ";\n"


def load_ok_keys(path: Path) -> set[tuple[str, str]]:
    """Return (provider, model_id) pairs whose latest test record is ok."""
    latest: dict[tuple[str, str], str] = {}
    if not path.is_file():
        return set()
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            provider = record.get("provider")
            model_id = record.get("model_id")
            if provider and model_id:
                latest[(provider, model_id)] = str(record.get("status") or "")
    return {key for key, status in latest.items() if status == "ok"}


def main() -> int:
    load_dotenv(PROJECT_ROOT / ".env")

    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--base-url",
        default=os.environ.get("OMNIROUTE_BASE_URL", DEFAULT_BASE_URL),
        help="OmniRoute API base URL (default: %(default)s)",
    )
    parser.add_argument(
        "--api-key",
        default=os.environ.get("OMNIROUTE_API_KEY", ""),
        help="API key (or set OMNIROUTE_API_KEY in .env / environment)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Directory for models.json and models.csv (default: %(default)s)",
    )
    parser.add_argument(
        "--results",
        type=Path,
        default=DEFAULT_OUTPUT_DIR / "model_tests.jsonl",
        help="Model test results JSONL from scripts/test_models.py",
    )
    parser.add_argument(
        "--skip-ok-filter",
        action="store_true",
        help="Keep all free models instead of only OK-tested models",
    )
    args = parser.parse_args()

    if not args.api_key:
        parser.error(
            "No API key. Add OMNIROUTE_API_KEY to .env (see .env.example), "
            "set the environment variable, or pass --api-key."
        )

    try:
        models = fetch_models(args.base_url, args.api_key)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace").strip()[:300]
        print(
            f"error: OmniRoute returned HTTP {exc.code} for {args.base_url}/models"
            + (f": {detail}" if detail else ""),
            file=sys.stderr,
        )
        return 1
    except TimeoutError:
        print(
            f"error: timed out contacting {args.base_url}. Is OmniRoute running?",
            file=sys.stderr,
        )
        return 1
    except urllib.error.URLError as exc:
        print(
            f"error: could not reach {args.base_url} ({exc.reason}). Is OmniRoute running?",
            file=sys.stderr,
        )
        return 1
    except ValueError as exc:
        print(f"error: invalid response from {args.base_url}: {exc}", file=sys.stderr)
        return 1

    rows = extract_rows(models)
    configured_providers = fetch_configured_named_providers(args.base_url)
    free_catalog = fetch_free_catalog(args.base_url)
    if configured_providers and free_catalog:
        extra_rows, catalog_stats = configured_free_rows(
            models, configured_providers, free_catalog
        )
        merged = merge_rows(rows, extra_rows)
        print(
            f"Configured providers: {len(configured_providers)} named; free catalog "
            f"matched={catalog_stats['matched']} "
            f"unmatched={catalog_stats['unmatched']} "
            f"no-capabilities={catalog_stats['no_capabilities']}; "
            f"{len(merged) - len(rows)} extra free row(s) added"
        )
        rows = merged
    elif configured_providers:
        print(
            "warning: OmniRoute free-model catalog unavailable; "
            "configured providers were not checked",
            file=sys.stderr,
        )
    free_count = len(rows)
    if not args.skip_ok_filter:
        if not args.results.is_file():
            print(
                f"error: {args.results} not found. Run scripts/test_models.py "
                "first, or pass --skip-ok-filter.",
                file=sys.stderr,
            )
            return 1
        ok_keys = load_ok_keys(args.results)
        rows = [r for r in rows if (r["provider"], r["model_id"]) in ok_keys]
        print(
            f"OK filter: {free_count} free rows -> {len(rows)} OK rows "
            f"from {args.results}"
        )
    assign_slugs(rows)

    # Attach each provider's website URL from data/provider_urls.json. Known
    # providers keep their URL (new models inherit it automatically); new
    # providers without a URL are reported for a web-search lookup.
    from find_provider_urls import apply_provider_urls, load_mapping, load_no_website

    mapping_path = args.output_dir / "provider_urls.json"
    provider_urls = load_mapping(mapping_path)
    no_website = load_no_website(mapping_path)
    missing_providers = apply_provider_urls(rows, provider_urls, no_website)

    payload = build_payload(models, rows)

    output_dir = args.output_dir
    json_path = output_dir / "models.json"
    js_path = output_dir / "models.js"
    csv_path = output_dir / "models.csv"
    previous_payload = None
    if json_path.is_file():
        try:
            loaded = json.loads(json_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                previous_payload = loaded
        except (OSError, json.JSONDecodeError):
            previous_payload = None
    record_changelog(output_dir / "changelog.json", previous_payload, payload)
    atomic_write(json_path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    atomic_write(js_path, models_js_text(payload))
    atomic_write(csv_path, csv_text(rows))

    if not rows:
        print(
            f"warning: fetched {len(models)} models but found 0 usable free "
            "OK model rows. Files were updated with an empty list.",
            file=sys.stderr,
        )

    print(
        f"Fetched {len(models)} models; {len(rows)} free OK model rows written to "
        f"{json_path}, {js_path} and {csv_path}"
    )
    if missing_providers:
        print(
            "Provider(s) without a website URL: "
            + ", ".join(missing_providers)
        )
        print(
            "Find each URL with MCP free search, then run: "
            f"python3 scripts/find_provider_urls.py --set "
            f"{missing_providers[0]}=<url>"
        )

    # Regenerate the static SEO pages, sitemap and crawlable index blocks.
    if rows:
        try:
            from build_seo import build as build_seo_pages

            build_seo_pages(data_dir=output_dir, root=PROJECT_ROOT)
        except Exception as exc:  # noqa: BLE001 - data is written; report SEO failure
            print(f"warning: SEO pages were not rebuilt: {exc}", file=sys.stderr)
    for row in rows[:5]:
        print(
            f"  {row['provider']:12} {row['model_id']:36} "
            f"reasoning={row['reasoning']} tool_calling={row['tool_calling']} "
            f"vision={row['vision']} thinking={row['thinking']}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
