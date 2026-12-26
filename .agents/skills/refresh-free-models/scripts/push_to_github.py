#!/usr/bin/env python3
"""Commit the project and push the main branch to GitHub.

Used by the refresh-free-models skill after scripts/update_models.py refreshes
data/models.json, data/models.js and data/models.csv.

Credentials are read from the git-ignored .env in the project root (or the
process environment):

    GITHUB_EMAIL      - git commit author email
    GITHUB_USERNAME   - GitHub username
    GITHUB_TOKEN      - GitHub personal access token (never written to git config)
    GITHUB_REPO       - repository name (default remote: https://github.com/<user>/<repo>.git)
    GITHUB_REMOTE_URL - optional full remote URL override

The token is only passed to git through a temporary GIT_ASKPASS helper and is
never stored in .git/config, the remote URL, commit history, or printed.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def find_project_root() -> Path:
    here = Path(__file__).resolve()
    for candidate in (here.parent, *here.parents):
        if (candidate / "scripts" / "update_models.py").is_file():
            return candidate
    raise SystemExit("error: could not locate project root (scripts/update_models.py).")


def read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):]
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def setting(name: str, file_values: dict[str, str], default: str = "") -> str:
    return os.environ.get(name) or file_values.get(name) or default


def run_git(root: Path, args: list[str], *, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args],
        cwd=str(root),
        env=env,
        text=True,
        capture_output=True,
    )


def git_ok(root: Path, args: list[str], *, env: dict[str, str] | None = None) -> str:
    proc = run_git(root, args, env=env)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise SystemExit(f"error: git {' '.join(args)} failed:\n{detail}")
    return proc.stdout.strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--message",
        default="",
        help="commit message (default: auto based on whether this is the first commit)",
    )
    args = parser.parse_args()

    root = find_project_root()
    file_values = read_env(root / ".env")

    email = setting("GITHUB_EMAIL", file_values)
    username = setting("GITHUB_USERNAME", file_values)
    token = setting("GITHUB_TOKEN", file_values)
    repo = setting("GITHUB_REPO", file_values)
    remote_override = setting("GITHUB_REMOTE_URL", file_values)

    if not token:
        raise SystemExit(
            "error: GITHUB_TOKEN is missing. Add it to the git-ignored .env "
            "or set it in the environment."
        )
    if not username:
        raise SystemExit(
            "error: GITHUB_USERNAME is missing. Add it to the git-ignored .env."
        )
    if not repo and not remote_override:
        raise SystemExit(
            "error: GITHUB_REPO is missing. Add it to the git-ignored .env."
        )

    # 1. Initialise the repository on main if this is the first run.
    if not (root / ".git").exists():
        git_ok(root, ["init", "-b", "main"])

    # 2. Refuse to publish anything if .env (which holds the secrets) is not ignored.
    ignore_proc = run_git(root, ["check-ignore", "-q", ".env"])
    if ignore_proc.returncode != 0:
        raise SystemExit(
            "error: refusing to push because .env is not git-ignored. "
            "Add '.env' to .gitignore first."
        )

    # 3. Ensure we are on main and have a commit identity.
    branch = run_git(root, ["branch", "--show-current"]).stdout.strip()
    if branch != "main":
        git_ok(root, ["branch", "-M", "main"])
    if email:
        git_ok(root, ["config", "user.email", email])
    if username:
        git_ok(root, ["config", "user.name", username])

    # 4. Ensure origin points at the target repository.
    origin_proc = run_git(root, ["remote", "get-url", "origin"])
    if origin_proc.returncode != 0:
        remote_url = remote_override or f"https://github.com/{username}/{repo}.git"
        git_ok(root, ["remote", "add", "origin", remote_url])
    else:
        remote_url = origin_proc.stdout.strip()

    # 5. Stage everything that is not ignored (data files, site files, skill).
    git_ok(root, ["add", "-A"])

    # 6. Safety checks: never commit .env and never commit the token value.
    tracked = run_git(root, ["ls-files"]).stdout.splitlines()
    if ".env" in tracked:
        git_ok(root, ["rm", "--cached", "--quiet", ".env"])
        raise SystemExit(
            "error: .env was staged; it has been unstaged. Remove it from git history before pushing."
        )

    staged_diff = run_git(root, ["diff", "--cached"]).stdout
    if token and token in staged_diff:
        raise SystemExit(
            "error: the GitHub token appears in staged changes. Refusing to commit or push."
        )

    has_staged = run_git(root, ["diff", "--cached", "--quiet"]).returncode != 0
    has_head = run_git(root, ["rev-parse", "--verify", "HEAD"]).returncode == 0

    commit_message = ""
    if has_staged:
        if args.message:
            commit_message = args.message
        elif not has_head:
            commit_message = "Initial Free AI Models site"
        else:
            commit_message = "chore: refresh free models data"
        git_ok(root, ["commit", "-m", commit_message])
        commit_short = git_ok(root, ["rev-parse", "--short", "HEAD"])
    else:
        commit_short = git_ok(root, ["rev-parse", "--short", "HEAD"]) if has_head else ""

    # 7. Push main using a temporary askpass helper so the token stays out of git config.
    with tempfile.TemporaryDirectory(prefix="fmi-git-") as tmp_dir:
        askpass = Path(tmp_dir) / "askpass.sh"
        askpass.write_text(
            "#!/bin/sh\n"
            'case "$1" in\n'
            '  *Username*) printf \'%s\\n\' "$GIT_AUTH_USERNAME" ;;\n'
            '  *Password*) printf \'%s\\n\' "$GIT_AUTH_TOKEN" ;;\n'
            '  *) printf \'\\n\' ;;\n'
            "esac\n",
            encoding="utf-8",
        )
        askpass.chmod(0o700)

        push_env = os.environ.copy()
        push_env.update(
            {
                "GIT_ASKPASS": str(askpass),
                "GIT_TERMINAL_PROMPT": "0",
                "GIT_AUTH_USERNAME": username,
                "GIT_AUTH_TOKEN": token,
            }
        )
        push_proc = run_git(
            root,
            ["-c", "credential.helper=", "push", "-u", "origin", "main"],
            env=push_env,
        )

    if push_proc.returncode != 0:
        detail = (push_proc.stderr or push_proc.stdout).strip()
        if token:
            detail = detail.replace(token, "***")
        raise SystemExit(f"error: git push failed:\n{detail}")

    if has_staged:
        print(f"Committed: {commit_short} — {commit_message}")
    else:
        print("No file changes to commit.")
    print(f"Pushed main to {remote_url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
