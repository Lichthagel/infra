#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Sync reasoning effort variants for digitalocean/* models in LiteLLM.

Reads LITELLM_SETUP_KEY from the environment or the repository .env and
PATCHes only the model_info reasoning fields that differ from the desired
DigitalOcean catalog metadata.

Run with uv:

    uv run apps/litellm/scripts/sync_digitalocean_reasoning.py --dry-run
    uv run apps/litellm/scripts/sync_digitalocean_reasoning.py
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_BASE_URL = "https://llm.licht.moe"
REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_ENV_FILE = REPO_ROOT / ".env"

# DigitalOcean model catalog `reasoning_efforts` (checked 2026-12-05).
# Models with an empty list intentionally get no reasoning variants.
DESIRED_MODEL_INFO: dict[str, dict[str, Any]] = {
    "digitalocean/glm-5.3-flash": {
        "reasoning_effort_levels": ["low", "medium", "high", "xhigh", "max"],
        "supports_reasoning": True,
    },
    "digitalocean/minimax-m3.1-flash": {
        "reasoning_effort_levels": ["low", "medium", "high", "xhigh", "max"],
        "supports_reasoning": True,
    },
    "digitalocean/deepseek-v4.1-flash-1017": {
        "reasoning_effort_levels": ["low", "high", "xhigh", "max"],
        "supports_reasoning": True,
    },
    "digitalocean/deepseek-v4-pro-0813": {"reasoning_effort_levels": []},
    "digitalocean/inference-router": {"reasoning_effort_levels": []},
    "digitalocean/inference-router:budget": {"reasoning_effort_levels": []},
}


def desired_reasoning_info(model_name: str) -> dict[str, Any] | None:
    desired = DESIRED_MODEL_INFO.get(model_name)
    if desired is None:
        return None
    return {
        key: list(value) if isinstance(value, list) else value
        for key, value in desired.items()
    }


def reasoning_info_changed(
    current: dict[str, Any] | None, desired: dict[str, Any]
) -> bool:
    current = current or {}
    for key, want in desired.items():
        have = current.get(key)
        if key == "reasoning_effort_levels":
            if list(have or []) != list(want or []):
                return True
        elif have != want:
            return True
    return False


@dataclass(frozen=True)
class Update:
    model_name: str
    model_id: str
    desired: dict[str, Any]


def reasoning_updates(entries: list[dict[str, Any]]) -> list[Update]:
    updates: list[Update] = []
    for entry in entries:
        name = entry.get("model_name", "")
        if not name.startswith("digitalocean/"):
            continue
        desired = desired_reasoning_info(name)
        if desired is None:
            print(
                f"warning: no desired reasoning metadata for {name}; skipping",
                file=sys.stderr,
            )
            continue
        info = entry.get("model_info") or {}
        if reasoning_info_changed(info, desired):
            model_id = info.get("id")
            if not model_id:
                raise ValueError(f"{name} has no model_info.id")
            updates.append(Update(name, model_id, desired))
    return updates


def get_setup_key_from_file(path: Path) -> str:
    if not path.exists():
        raise FileNotFoundError(f"env file not found: {path}")
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        if key.strip() == "LITELLM_SETUP_KEY":
            return value.strip().strip('"').strip("'").strip()
    raise ValueError(f"LITELLM_SETUP_KEY not found in {path}")


def load_setup_key(env_file: Path) -> str:
    value = (
        os.environ.get("LITELLM_SETUP_KEY", "")
        .strip()
        .strip('"')
        .strip("'")
        .strip()
    )
    return value or get_setup_key_from_file(env_file)


def format_api_error(status: int, body: str, message: str) -> str:
    parts = [f"LiteLLM API request failed (status {status})"]
    if message:
        parts.append(message)
    if body:
        parts.append(body.strip())
    return "\n".join(parts)


def api_request(
    base_url: str, api_key: str, method: str, path: str, body: Any | None = None
) -> Any:
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {"Authorization": f"Bearer {api_key}"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}{path}",
        data=data,
        method=method,
        headers=headers,
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            payload = response.read().decode("utf-8")
            return json.loads(payload) if payload else {}
    except urllib.error.HTTPError as error:
        body_text = error.read().decode("utf-8", errors="replace")
        raise SystemExit(format_api_error(error.code, body_text, str(error))) from error
    except urllib.error.URLError as error:
        raise SystemExit(f"LiteLLM API request failed: {error.reason}") from error


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url",
        default=os.environ.get("LITELLM_BASE_URL", DEFAULT_BASE_URL),
        help=f"LiteLLM base URL (default: {DEFAULT_BASE_URL})",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=DEFAULT_ENV_FILE,
        help=f"file containing LITELLM_SETUP_KEY (default: {DEFAULT_ENV_FILE})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="show changes without PATCHing",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    api_key = load_setup_key(args.env_file)
    if not api_key:
        raise SystemExit("LITELLM_SETUP_KEY is empty")

    response = api_request(args.base_url, api_key, "GET", "/model/info")
    updates = reasoning_updates(response.get("data", []))
    if not updates:
        print("All digitalocean reasoning variants are already correct.")
        return 0

    for update in updates:
        levels = ", ".join(update.desired["reasoning_effort_levels"]) or "<none>"
        print(f"{update.model_name} -> {levels}")
        if not args.dry_run:
            api_request(
                args.base_url,
                api_key,
                "PATCH",
                f"/model/{update.model_id}/update",
                {"model_info": update.desired},
            )

    if args.dry_run:
        print(f"Dry run: {len(updates)} model(s) would be updated.")
        return 0

    print(f"Updated {len(updates)} model(s). Verifying...")
    response = api_request(args.base_url, api_key, "GET", "/model/info")
    remaining = reasoning_updates(response.get("data", []))
    if remaining:
        names = ", ".join(update.model_name for update in remaining)
        raise SystemExit(f"Verification failed; still out of date: {names}")
    print("Verification passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
