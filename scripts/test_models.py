#!/usr/bin/env python3
"""Test every model listing in data/models.json via OmniRoute + opencode.

For each (provider, model_id) row the script runs:

    omniroute run opencode --model "<provider>/<model_id>" -- run "reply OK"

in an isolated temporary directory. A run is Active only when it exits 0 and
the model's reply contains OK within the 20 second deadline. Anything else
(timeout, non-zero exit, error, no OK) is recorded as Inactive.

Results are appended to data/model_tests.jsonl so the batch is resumable.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA = PROJECT_ROOT / "data" / "models.json"
DEFAULT_RESULTS = PROJECT_ROOT / "data" / "model_tests.jsonl"
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
OK_RE = re.compile(r"\bOK\b")
NOISE_MARKERS = (
    "Loaded env from",
    "is ignored",
    "cannot set",
)


def clean_lines(text: str) -> list[str]:
    text = ANSI_RE.sub("", text)
    lines = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if any(marker in line for marker in NOISE_MARKERS):
            continue
        lines.append(line)
    return lines


def result_for_lines(lines: list[str]) -> tuple[bool, str]:
    for line in lines:
        if line.startswith("> build"):
            continue
        if line.startswith("Error:") or line.startswith("✖"):
            continue
        if OK_RE.search(line):
            return True, line[:300]
    error = " | ".join(lines[-3:])[:300]
    return False, error


def test_one(target: dict, timeout: float) -> dict:
    model_ref = target.get("model_ref") or f"{target['provider']}/{target['model_id']}"
    tmpdir = tempfile.mkdtemp(prefix="omniroute-model-test-")
    env = os.environ.copy()
    # Keep opencode's session DB/logs out of the shared data dir.
    env["XDG_DATA_HOME"] = os.path.join(tmpdir, ".local-share")
    start = time.time()
    status = "inactive"
    error = ""
    response = ""
    returncode = None
    try:
        proc = subprocess.Popen(
            [
                "omniroute",
                "run",
                "opencode",
                "--model",
                model_ref,
                "--",
                "run",
                "reply OK",
            ],
            cwd=tmpdir,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env=env,
            start_new_session=True,
        )
        try:
            output, _ = proc.communicate(timeout=timeout)
            returncode = proc.returncode
            lines = clean_lines(output or "")
            ok, detail = result_for_lines(lines)
            if ok and returncode == 0:
                status = "ok"
                response = detail
            else:
                error = detail or f"exit code {returncode}"
                if returncode == 0 and not detail:
                    error = "no OK response"
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                pass
            try:
                proc.communicate(timeout=2)
            except Exception:
                pass
            returncode = 124
            error = f"timeout > {timeout:g}s"
    except Exception as exc:  # noqa: BLE001
        error = f"runner error: {exc}"
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

    return {
        "provider": target["provider"],
        "model_id": target["model_id"],
        "model_ref": model_ref,
        "status": status,
        "duration_ms": int((time.time() - start) * 1000),
        "returncode": returncode,
        "error": error,
        "response": response,
        "tested_at": datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z"),
    }


def load_done(path: Path) -> dict[tuple[str, str], dict]:
    done: dict[tuple[str, str], dict] = {}
    if not path.is_file():
        return done
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            key = (record.get("provider"), record.get("model_id"))
            if all(key):
                done[key] = record
    return done


def load_catalog_refs() -> tuple[set[str], dict[tuple[str, str], list[str]]]:
    """Map site (provider, root) rows to the canonical /v1/models id."""
    try:
        from update_models import fetch_models, load_dotenv

        load_dotenv(PROJECT_ROOT / ".env")
        base_url = os.environ.get("OMNIROUTE_BASE_URL", "http://localhost:20128/v1")
        api_key = os.environ.get("OMNIROUTE_API_KEY", "")
        if not api_key:
            return set(), {}
        models = fetch_models(base_url, api_key)
    except Exception:  # noqa: BLE001 - fall back to provider/model_id
        return set(), {}

    ids: set[str] = set()
    by_pair: dict[tuple[str, str], list[str]] = {}
    for model in models:
        if not isinstance(model, dict):
            continue
        model_id = str(model.get("id") or "")
        if model_id:
            ids.add(model_id)
        provider = str(model.get("owned_by") or "")
        root = str(model.get("root") or "")
        if provider and root and model_id:
            by_pair.setdefault((provider, root), []).append(model_id)
    return ids, by_pair


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--results", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--provider", action="append", default=[])
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--retest", action="store_true")
    args = parser.parse_args()

    payload = json.loads(args.data.read_text(encoding="utf-8"))
    rows = payload.get("models") or []
    targets = [
        {"provider": row["provider"], "model_id": row["model_id"]}
        for row in rows
        if row.get("provider") and row.get("model_id")
    ]
    if args.provider:
        wanted = {p.lower() for p in args.provider}
        targets = [t for t in targets if t["provider"].lower() in wanted]

    catalog_ids, catalog_by_pair = load_catalog_refs()
    for target in targets:
        ref = f"{target['provider']}/{target['model_id']}"
        if catalog_ids and ref not in catalog_ids:
            candidates = catalog_by_pair.get(
                (target["provider"], target["model_id"])
            )
            if candidates:
                ref = candidates[0]
        target["model_ref"] = ref

    done = {} if args.retest else load_done(args.results)
    pending = [
        t for t in targets if (t["provider"], t["model_id"]) not in done
    ]
    # Spread concurrent runs across providers instead of hammering one provider.
    by_provider: dict[str, list[dict]] = {}
    for target in pending:
        by_provider.setdefault(target["provider"], []).append(target)
    interleaved: list[dict] = []
    queues = list(by_provider.values())
    index = 0
    while queues:
        next_queues = []
        for queue in queues:
            if index < len(queue):
                interleaved.append(queue[index])
            if index + 1 < len(queue):
                next_queues.append(queue)
        queues = next_queues
        index += 1
    pending = interleaved
    if args.limit:
        pending = pending[: args.limit]

    print(
        f"targets={len(targets)} already_done={len(done)} pending={len(pending)} "
        f"workers={args.workers} timeout={args.timeout:g}s",
        flush=True,
    )

    lock = threading.Lock()
    counts = {"ok": 0, "inactive": 0, "done": 0}
    started = time.time()
    args.results.parent.mkdir(parents=True, exist_ok=True)

    def record(result: dict) -> None:
        line = json.dumps(result, ensure_ascii=False)
        with lock:
            with args.results.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
                handle.flush()
            counts[result["status"]] = counts.get(result["status"], 0) + 1
            counts["done"] += 1
            if counts["done"] % 25 == 0 or counts["done"] == len(pending):
                elapsed = time.time() - started
                rate = counts["done"] / elapsed if elapsed else 0
                remaining = len(pending) - counts["done"]
                eta = remaining / rate if rate else 0
                print(
                    f"progress {counts['done']}/{len(pending)} "
                    f"ok={counts['ok']} inactive={counts['inactive']} "
                    f"rate={rate:.2f}/s eta={eta/60:.1f}m "
                    f"last={result['provider']}/{result['model_id']} "
                    f"{result['status']}",
                    flush=True,
                )

    try:
        with concurrent.futures.ThreadPoolExecutor(
            max_workers=max(1, args.workers)
        ) as pool:
            futures = {
                pool.submit(test_one, target, args.timeout): target
                for target in pending
            }
            for future in concurrent.futures.as_completed(futures):
                try:
                    record(future.result())
                except Exception as exc:  # noqa: BLE001
                    target = futures[future]
                    record(
                        {
                            "provider": target["provider"],
                            "model_id": target["model_id"],
                            "model_ref": target.get("model_ref")
                            or f"{target['provider']}/{target['model_id']}",
                            "status": "inactive",
                            "duration_ms": 0,
                            "returncode": None,
                            "error": f"future error: {exc}",
                            "response": "",
                            "tested_at": datetime.now(timezone.utc)
                            .replace(microsecond=0)
                            .isoformat()
                            .replace("+00:00", "Z"),
                        }
                    )
    except KeyboardInterrupt:
        print("interrupted; results so far are saved", flush=True)
        return 130

    elapsed = time.time() - started
    print(
        f"finished in {elapsed/60:.1f}m: ok={counts['ok']} "
        f"inactive={counts['inactive']} total={counts['done']}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
