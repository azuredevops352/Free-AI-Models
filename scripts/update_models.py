#!/usr/bin/env python3
"""Fetch OmniRoute's /v1/models, keep free (':free') models, and update the site.

Usage:
    OMNIROUTE_API_KEY='sk-...' python3 scripts/update_models.py
    python3 scripts/update_models.py --base-url http://localhost:20128/v1 --output-dir data

The API key is read from --api-key, the OMNIROUTE_API_KEY environment variable,
or a .env file in the project root (copy .env.example to .env).

Writes:
    data/models.json  - raw data for the website (fetch fallback)
    data/models.js    - same data as a script, so index.html works from file://
    data/models.csv   - spreadsheet-friendly copy
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_BASE_URL = "http://localhost:20128/v1"
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "data"
FIELDS = ["provider", "model_id", "reasoning", "tool_calling", "vision", "thinking"]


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


def extract_free_rows(models: list[dict]) -> list[dict]:
    """Keep models whose id has the ':free' suffix; return bare model names."""
    rows = []
    seen = set()

    for model in models:
        if not isinstance(model, dict):
            continue
        model_id = model.get("id") or ""
        last_segment = model_id.rsplit("/", 1)[-1]
        if ":free" not in last_segment:
            continue

        # "cline/z-ai/glm-5.3:free" -> "glm-5.3"
        # ":free-low" / ":free[1m]" variants also collapse to the bare name.
        bare_name = last_segment.split(":free", 1)[0].strip()
        if not bare_name:
            continue
        provider = model.get("owned_by") or model_id.split("/", 1)[0]
        row = {
            "provider": provider,
            "model_id": bare_name,
            **model_flags(model),
        }
        key = tuple(row[field] for field in FIELDS)
        if key in seen:
            continue
        seen.add(key)
        rows.append(row)

    rows.sort(key=lambda r: (r["provider"].lower(), r["model_id"].lower()))
    return rows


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
    writer = csv.DictWriter(buffer, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def models_js_text(payload: dict) -> str:
    return "window.MODELS_DATA = " + json.dumps(payload, indent=2, ensure_ascii=False) + ";\n"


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

    rows = extract_free_rows(models)
    payload = build_payload(models, rows)

    output_dir = args.output_dir
    json_path = output_dir / "models.json"
    js_path = output_dir / "models.js"
    csv_path = output_dir / "models.csv"
    atomic_write(json_path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    atomic_write(js_path, models_js_text(payload))
    atomic_write(csv_path, csv_text(rows))

    if not rows:
        print(
            f"warning: fetched {len(models)} models but found 0 ':free' models. "
            "Files were updated with an empty list.",
            file=sys.stderr,
        )

    print(
        f"Fetched {len(models)} models; {len(rows)} free ':free' models written to "
        f"{json_path}, {js_path} and {csv_path}"
    )
    for row in rows[:5]:
        print(
            f"  {row['provider']:12} {row['model_id']:36} "
            f"reasoning={row['reasoning']} tool_calling={row['tool_calling']} "
            f"vision={row['vision']} thinking={row['thinking']}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
