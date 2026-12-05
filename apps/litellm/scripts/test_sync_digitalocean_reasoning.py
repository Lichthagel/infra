from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import sync_digitalocean_reasoning as sync

CATALOG = [
    {
        "id": "glm-5.3-flash",
        "lifecycle_status": "active",
        "reasoning_efforts": ["low", "medium", "high", "xhigh", "max"],
        "capabilities": ["reasoning", "vision"],
    },
    {
        "id": "minimax-m3.1-flash",
        "lifecycle_status": "active",
        "reasoning_efforts": ["low", "medium", "high", "xhigh", "max"],
        "capabilities": ["reasoning"],
    },
    {
        "id": "deepseek-v4.1-flash-1017",
        "lifecycle_status": "active",
        "reasoning_efforts": ["low", "high", "xhigh", "max"],
        "capabilities": ["reasoning"],
    },
    {
        "id": "deepseek-v4-pro-0813",
        "lifecycle_status": "active",
        "reasoning_efforts": [],
        "capabilities": ["responses"],
    },
    {
        "id": "old-model",
        "lifecycle_status": "end_of_life",
        "reasoning_efforts": ["low"],
        "capabilities": ["reasoning"],
    },
]


def make_state() -> dict[str, dict[str, object]]:
    return sync.build_catalog_state(CATALOG)


class CatalogDesiredInfoTests(unittest.TestCase):
    def test_active_model_with_efforts(self) -> None:
        info = sync.catalog_desired_info(CATALOG[0])
        assert info is not None
        self.assertEqual(
            info["reasoning_effort_levels"],
            ["low", "medium", "high", "xhigh", "max"],
        )
        self.assertTrue(info["supports_reasoning"])

    def test_active_model_without_efforts_has_no_variants(self) -> None:
        info = sync.catalog_desired_info(CATALOG[3])
        self.assertEqual(info, {"reasoning_effort_levels": []})

    def test_non_active_model_is_ignored(self) -> None:
        self.assertIsNone(sync.catalog_desired_info(CATALOG[4]))

    def test_entry_without_id_is_ignored(self) -> None:
        self.assertIsNone(
            sync.catalog_desired_info(
                {"lifecycle_status": "active", "reasoning_efforts": ["low"]}
            )
        )


class CatalogStateTests(unittest.TestCase):
    def test_models_are_prefixed_with_provider(self) -> None:
        state = make_state()
        self.assertIn("digitalocean/glm-5.3-flash", state)

    def test_manual_overrides_are_included(self) -> None:
        state = make_state()
        self.assertEqual(
            state["digitalocean/inference-router"],
            {"reasoning_effort_levels": []},
        )
        self.assertEqual(
            state["digitalocean/inference-router:budget"],
            {"reasoning_effort_levels": []},
        )

    def test_non_active_models_are_not_in_state(self) -> None:
        self.assertNotIn("digitalocean/old-model", make_state())

    def test_state_does_not_alias_manual_entries(self) -> None:
        state = make_state()
        state["digitalocean/inference-router"]["reasoning_effort_levels"].append(
            "high"
        )
        self.assertEqual(
            sync.MANUAL_MODEL_INFO["digitalocean/inference-router"][
                "reasoning_effort_levels"
            ],
            [],
        )


class DesiredTests(unittest.TestCase):
    def test_glm_levels(self) -> None:
        info = sync.desired_reasoning_info("digitalocean/glm-5.3-flash", make_state())
        assert info is not None
        self.assertEqual(
            info["reasoning_effort_levels"],
            ["low", "medium", "high", "xhigh", "max"],
        )
        self.assertTrue(info["supports_reasoning"])

    def test_minimax_levels(self) -> None:
        info = sync.desired_reasoning_info(
            "digitalocean/minimax-m3.1-flash", make_state()
        )
        assert info is not None
        self.assertEqual(
            info["reasoning_effort_levels"],
            ["low", "medium", "high", "xhigh", "max"],
        )
        self.assertTrue(info["supports_reasoning"])

    def test_deepseek_levels(self) -> None:
        info = sync.desired_reasoning_info(
            "digitalocean/deepseek-v4.1-flash-1017", make_state()
        )
        assert info is not None
        self.assertEqual(
            info["reasoning_effort_levels"],
            ["low", "high", "xhigh", "max"],
        )
        self.assertTrue(info["supports_reasoning"])

    def test_pro_has_no_levels(self) -> None:
        info = sync.desired_reasoning_info(
            "digitalocean/deepseek-v4-pro-0813", make_state()
        )
        assert info is not None
        self.assertEqual(info["reasoning_effort_levels"], [])

    def test_manual_router_has_no_levels(self) -> None:
        info = sync.desired_reasoning_info(
            "digitalocean/inference-router", make_state()
        )
        assert info is not None
        self.assertEqual(info["reasoning_effort_levels"], [])

    def test_unknown_model_returns_none(self) -> None:
        self.assertIsNone(
            sync.desired_reasoning_info("digitalocean/unknown-model", make_state())
        )


class ChangeTests(unittest.TestCase):
    def test_different_levels_changed(self) -> None:
        current = {"reasoning_effort_levels": ["low", "medium"], "supports_reasoning": True}
        desired = {"reasoning_effort_levels": ["low", "high"], "supports_reasoning": True}
        self.assertTrue(sync.reasoning_info_changed(current, desired))

    def test_matching_levels_unchanged(self) -> None:
        current = {"reasoning_effort_levels": ["low", "high"], "supports_reasoning": True}
        desired = {"reasoning_effort_levels": ["low", "high"], "supports_reasoning": True}
        self.assertFalse(sync.reasoning_info_changed(current, desired))

    def test_absent_and_empty_unchanged(self) -> None:
        self.assertFalse(
            sync.reasoning_info_changed({}, {"reasoning_effort_levels": []})
        )

    def test_stale_levels_cleared(self) -> None:
        self.assertTrue(
            sync.reasoning_info_changed(
                {"reasoning_effort_levels": ["low"]},
                {"reasoning_effort_levels": []},
            )
        )

    def test_supports_reasoning_changed(self) -> None:
        current = {"reasoning_effort_levels": ["low"], "supports_reasoning": False}
        desired = {"reasoning_effort_levels": ["low"], "supports_reasoning": True}
        self.assertTrue(sync.reasoning_info_changed(current, desired))


class UpdateTests(unittest.TestCase):
    def test_only_drifted_do_model_needs_update(self) -> None:
        entries = [
            {
                "model_name": "digitalocean/glm-5.3-flash",
                "model_info": {"id": "uuid-1", "reasoning_effort_levels": ["low"]},
            },
            {
                "model_name": "digitalocean/deepseek-v4-pro-0813",
                "model_info": {"id": "uuid-2"},
            },
            {"model_name": "openai/gpt-6-luna", "model_info": {"id": "uuid-3"}},
        ]
        updates = sync.reasoning_updates(entries, make_state())
        self.assertEqual(len(updates), 1)
        self.assertEqual(updates[0].model_id, "uuid-1")

    def test_unknown_do_model_is_skipped(self) -> None:
        entries = [{"model_name": "digitalocean/brand-new", "model_info": {"id": "uuid-9"}}]
        with contextlib.redirect_stderr(io.StringIO()):
            updates = sync.reasoning_updates(entries, make_state())
        self.assertEqual(updates, [])


class FetchTests(unittest.TestCase):
    def test_pagination_collects_all_pages(self) -> None:
        pages = {
            1: {"models": [{"id": "a"}, {"id": "b"}], "meta": {"pages": 2}},
            2: {"models": [{"id": "c"}], "meta": {"pages": 2}},
        }
        requested: list[int] = []

        def fetch_page(page: int) -> dict[str, object]:
            requested.append(page)
            return pages[page]

        models = sync.fetch_catalog_models("token", fetch_page=fetch_page)
        self.assertEqual([model["id"] for model in models], ["a", "b", "c"])
        self.assertEqual(requested, [1, 2])

    def test_stops_without_pagination_metadata(self) -> None:
        models = sync.fetch_catalog_models(
            "token", fetch_page=lambda page: {"models": [{"id": "a"}]}
        )
        self.assertEqual([model["id"] for model in models], ["a"])


class KeyTests(unittest.TestCase):
    def test_key_parsing_trims_quotes_space_and_crlf(self) -> None:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", newline="", delete=False
        ) as handle:
            handle.write('LITELLM_SETUP_KEY = "  sk-test  "\r\n')
            path = Path(handle.name)
        try:
            self.assertEqual(
                sync.get_env_value_from_file(path, "LITELLM_SETUP_KEY"), "sk-test"
            )
        finally:
            path.unlink()

    def test_missing_key_raises(self) -> None:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", newline="", delete=False
        ) as handle:
            handle.write("OTHER=value\n")
            path = Path(handle.name)
        try:
            with self.assertRaises(ValueError):
                sync.get_env_value_from_file(path, "LITELLM_SETUP_KEY")
        finally:
            path.unlink()


class ErrorTests(unittest.TestCase):
    def test_error_includes_service_status_and_body(self) -> None:
        message = sync.format_api_error(
            401, '{"detail":"bad key"}', "Unauthorized", service="LiteLLM API"
        )
        self.assertIn("LiteLLM API", message)
        self.assertIn("401", message)
        self.assertIn("bad key", message)


if __name__ == "__main__":
    unittest.main()
