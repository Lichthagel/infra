#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Sync reasoning effort variants for digitalocean/* models in LiteLLM.

The desired reasoning metadata is derived from DigitalOcean's live model
catalog (GET /v2/gen-ai/models, needs DIGITALOCEAN_ACCESS_TOKEN): models
with `reasoning_efforts` get exactly those levels and `supports_reasoning`,
everything else gets no variants. LiteLLM models that have no catalog entry
are described by MANUAL_MODEL_INFO; anything still unknown is skipped with a
warning.

Reads LITELLM_SETUP_KEY and DIGITALOCEAN_ACCESS_TOKEN from the environment or
the repository .env and PATCHes only the model_info reasoning fields that
differ.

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
from typing import Any, Callable

DEFAULT_BASE_URL = "https://llm.licht.moe"
REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_ENV_FILE = REPO_ROOT / ".env"

DO_API_BASE_URL = "https://api.digitalocean.com/v2"
DO_TOKEN_ENV_VAR = "DIGITALOCEAN_ACCESS_TOKEN"
LITELLM_KEY_ENV_VAR = "LITELLM_SETUP_KEY"

# Desired reasoning metadata for LiteLLM models that have no DigitalOcean
# catalog entry (the inference router is not a catalog model). Applied on top
# of the catalog mapping; anything neither covered is skipped with a warning.
MANUAL_MODEL_INFO: dict[str, dict[str, Any]] = {
    "digitalocean/inference-router": {"reasoning_effort_levels": []},
    "digitalocean/inference-router:budget": {"reasoning_effort_levels": []},
}


def catalog_desired_info(model: dict[str, Any]) -> dict[str, Any] | None:
    """Derive desired reasoning metadata from one catalog entry.

    Returns None for entries that must not drive model metadata (non-active
    lifecycle or missing id). The advertised reasoning_efforts are the source
    of truth: no efforts means no reasoning variants.
    """
    if model.get("lifecycle_status") != "active":
        return None
    model_id = model.get("id")
    if not model_id:
        return None
    efforts = [str(level) for level in model.get("reasoning_efforts") or []]
    if efforts:
        return {"reasoning_effort_levels": efforts, "supports_reasoning": True}
    return {"reasoning_effort_levels": []}


def build_catalog_state(
    models: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Map LiteLLM model names to their desired reasoning metadata."""
    state: dict[str, dict[str, Any]] = {}
    for model in models:
        info = catalog_desired_info(model)
        if info is None:
            continue
        state[f"digitalocean/{model['id']}"] = info
    for name, info in MANUAL_MODEL_INFO.items():
        state[name] = {
            key: list(value) if isinstance(value, list) else value
            for key, value in info.items()
        }
    return state


def desired_reasoning_info(
    model_name: str, state: dict[str, dict[str, Any]]
) -> dict[str, Any] | None:
    desired = state.get(model_name)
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


def reasoning_updates(
    entries: list[dict[str, Any]], state: dict[str, dict[str, Any]]
) -> list[Update]:
    updates: list[Update] = []
    for entry in entries:
        name = entry.get("model_name", "")
        if not name.startswith("digitalocean/"):
            continue
        desired = desired_reasoning_info(name, state)
        if desired is None:
            print(
                f"warning: no desired reasoning metadata for {name} "
                "(not in the DO catalog); skipping",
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


def get_env_value_from_file(path: Path, name: str) -> str:
    if not path.exists():
        raise FileNotFoundError(f"env file not found: {path}")
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        if key.strip() == name:
            return value.strip().strip('"').strip("'").strip()
    raise ValueError(f"{name} not found in {path}")


def load_env_value(name: str, env_file: Path) -> str:
    value = (
        os.environ.get(name, "").strip().strip('"').strip("'").strip()
    )
    return value or get_env_value_from_file(env_file, name)


def format_api_error(
    status: int, body: str, message: str, service: str = "API"
) -> str:
    parts = [f"{service} request failed (status {status})"]
    if message:
        parts.append(message)
    if body:
        parts.append(body.strip())
    return "\n".join(parts)


def http_json(
    url: str,
    token: str,
    service: str,
    method: str = "GET",
    body: Any | None = None,
) -> Any:
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {"Authorization": f"Bearer {token}"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        url, data=data, method=method, headers=headers
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            payload = response.read().decode("utf-8")
            return json.loads(payload) if payload else {}
    except urllib.error.HTTPError as error:
        body_text = error.read().decode("utf-8", errors="replace")
        raise SystemExit(
            format_api_error(error.code, body_text, str(error), service=service)
        ) from error
    except urllib.error.URLError as error:
        raise SystemExit(f"{service} request failed: {error.reason}") from error


def fetch_catalog_models(
    token: str,
    fetch_page: Callable[[int], dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Fetch every page of the DigitalOcean gen-ai model catalog."""
    if fetch_page is None:

        def fetch_page(page: int) -> dict[str, Any]:
            url = f"{DO_API_BASE_URL}/gen-ai/models?page={page}&per_page=100"
            return http_json(url, token, "DigitalOcean API")

    models: list[dict[str, Any]] = []
    page = 1
    while True:
        data = fetch_page(page)
        batch = data.get("models") or []
        models.extend(batch)
        total_pages = int((data.get("meta") or {}).get("pages") or 1)
        if page >= total_pages or not batch:
            return models
        page += 1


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
        help=f"file containing API keys (default: {DEFAULT_ENV_FILE})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="show changes without PATCHing",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        api_key = load_env_value(LITELLM_KEY_ENV_VAR, args.env_file)
        do_token = load_env_value(DO_TOKEN_ENV_VAR, args.env_file)
    except (FileNotFoundError, ValueError) as error:
        raise SystemExit(str(error)) from error
    if not api_key:
        raise SystemExit(f"{LITELLM_KEY_ENV_VAR} is empty")
    if not do_token:
        raise SystemExit(
            f"{DO_TOKEN_ENV_VAR} is empty; add it to {args.env_file} "
            "or the environment"
        )

    catalog_models = fetch_catalog_models(do_token)
    state = build_catalog_state(catalog_models)

    base_url = args.base_url.rstrip("/")
    response = http_json(f"{base_url}/model/info", api_key, "LiteLLM API")
    updates = reasoning_updates(response.get("data", []), state)
    if not updates:
        print("All digitalocean reasoning variants are already correct.")
        return 0

    for update in updates:
        levels = ", ".join(update.desired["reasoning_effort_levels"]) or "<none>"
        print(f"{update.model_name} -> {levels}")
        if not args.dry_run:
            http_json(
                f"{base_url}/model/{update.model_id}/update",
                api_key,
                "LiteLLM API",
                method="PATCH",
                body={"model_info": update.desired},
            )

    if args.dry_run:
        print(f"Dry run: {len(updates)} model(s) would be updated.")
        return 0

    print(f"Updated {len(updates)} model(s). Verifying...")
    response = http_json(f"{base_url}/model/info", api_key, "LiteLLM API")
    remaining = reasoning_updates(response.get("data", []), state)
    if remaining:
        names = ", ".join(update.model_name for update in remaining)
        raise SystemExit(f"Verification failed; still out of date: {names}")
    print("Verification passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
