from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import sync_digitalocean_reasoning as sync


class DesiredTests(unittest.TestCase):
    def test_glm_levels(self) -> None:
        info = sync.desired_reasoning_info("digitalocean/glm-5.3-flash")
        assert info is not None
        self.assertEqual(
            info["reasoning_effort_levels"],
            ["low", "medium", "high", "xhigh", "max"],
        )
        self.assertTrue(info["supports_reasoning"])

    def test_minimax_levels(self) -> None:
        info = sync.desired_reasoning_info("digitalocean/minimax-m3.1-flash")
        assert info is not None
        self.assertEqual(
            info["reasoning_effort_levels"],
            ["low", "medium", "high", "xhigh", "max"],
        )

    def test_deepseek_levels(self) -> None:
        info = sync.desired_reasoning_info("digitalocean/deepseek-v4.1-flash-1017")
        assert info is not None
        self.assertEqual(
            info["reasoning_effort_levels"],
            ["low", "high", "xhigh", "max"],
        )
        self.assertTrue(info["supports_reasoning"])

    def test_pro_has_no_levels(self) -> None:
        info = sync.desired_reasoning_info("digitalocean/deepseek-v4-pro-0813")
        assert info is not None
        self.assertEqual(info["reasoning_effort_levels"], [])

    def test_unknown_model_returns_none(self) -> None:
        self.assertIsNone(sync.desired_reasoning_info("digitalocean/unknown-model"))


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
        updates = sync.reasoning_updates(entries)
        self.assertEqual(len(updates), 1)
        self.assertEqual(updates[0].model_id, "uuid-1")

    def test_unknown_do_model_is_skipped(self) -> None:
        entries = [{"model_name": "digitalocean/new-model", "model_info": {"id": "uuid-9"}}]
        with contextlib.redirect_stderr(io.StringIO()):
            updates = sync.reasoning_updates(entries)
        self.assertEqual(updates, [])


class KeyTests(unittest.TestCase):
    def test_key_parsing_trims_quotes_space_and_crlf(self) -> None:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", newline="", delete=False
        ) as handle:
            handle.write('LITELLM_SETUP_KEY = "  sk-test  "\r\n')
            path = Path(handle.name)
        try:
            self.assertEqual(sync.get_setup_key_from_file(path), "sk-test")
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
                sync.get_setup_key_from_file(path)
        finally:
            path.unlink()


class ErrorTests(unittest.TestCase):
    def test_error_includes_status_and_body(self) -> None:
        message = sync.format_api_error(401, '{"detail":"bad key"}', "Unauthorized")
        self.assertIn("401", message)
        self.assertIn("bad key", message)


if __name__ == "__main__":
    unittest.main()
