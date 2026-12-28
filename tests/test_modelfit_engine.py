#!/usr/bin/env python3
"""Unit and integration tests for ModelFit (`scripts/modelfit_engine.py`)."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import modelfit_engine as mf  # noqa: E402


class TestModelFitEngine(unittest.TestCase):
    def setUp(self) -> None:
        self.catalog = mf.load_catalog()

    def test_doctor_bundle_integrity(self) -> None:
        report = mf.check_environment()
        self.assertEqual(report["status"], "healthy", msg=json.dumps(report, indent=2))
        self.assertTrue(report["pythonRequirementMet"])

    def test_resolve_antigravity_and_cross_platform_models(self) -> None:
        neon_slug = mf.resolve_model("gemini-4-neon-high", self.catalog)
        self.assertTrue(neon_slug["known"])
        self.assertEqual(neon_slug["familyId"], "gemini-neon")
        self.assertEqual(neon_slug["thinkingLevel"], "high")
        self.assertEqual(neon_slug["displayName"], "Gemini Neon (High)")
        self.assertEqual(neon_slug["baseTier"], 3)

        neon_xhigh = mf.resolve_model("Gemini Neon (XHigh)", self.catalog)
        self.assertEqual(neon_xhigh["thinkingLevel"], "xhigh")
        self.assertGreater(neon_xhigh["capability"], neon_slug["capability"])

        carbon = mf.resolve_model("Gemini Carbon (High)", self.catalog)
        self.assertEqual(carbon["familyId"], "gemini-carbon")
        self.assertEqual(carbon["baseTier"], 2)

        hydrogen = mf.resolve_model("gemini-4-hydrogen-low", self.catalog)
        self.assertEqual(hydrogen["familyId"], "gemini-hydrogen")
        self.assertEqual(hydrogen["baseTier"], 1)
        self.assertTrue(hydrogen["universalInAntigravity"])

        orch = mf.resolve_model("Orchestrator (Neon)", self.catalog)
        self.assertTrue(orch["dynamicRouter"])
        self.assertEqual(orch["displayName"], "Orchestrator (Neon)")

        auto_m = mf.resolve_model("auto", self.catalog)
        self.assertTrue(auto_m["dynamicRouter"])

        flash_lite = mf.resolve_model("gemini-2.5-flash-lite", self.catalog)
        self.assertEqual(flash_lite["familyId"], "gemini-flash-lite")

        flash = mf.resolve_model("gemini-2.5-flash", self.catalog)
        self.assertEqual(flash["familyId"], "gemini-flash")

        unknown = mf.resolve_model("custom-private-finetune-v9", self.catalog)
        self.assertFalse(unknown["known"])

    def test_task_demand_tiers(self) -> None:
        empty_traj = mf.parse_transcript(None)

        t1 = mf.classify_task_demand("Write a git commit message for fixing the README typo", empty_traj)
        self.assertEqual(t1["recommendedTier"], 1)
        self.assertLess(t1["demandScore"], 35)

        t2 = mf.classify_task_demand(
            "Implement a new POST /api/webhooks handler in server.py and write unit tests for signature validation",
            empty_traj,
        )
        self.assertEqual(t2["recommendedTier"], 2)

        t3 = mf.classify_task_demand(
            "Design a distributed lock-free state machine architecture across worker.py, queue.py, and coordinator.py "
            "and debug the intermittent race condition deadlock under high concurrency",
            empty_traj,
        )
        self.assertEqual(t3["recommendedTier"], 3)
        self.assertGreaterEqual(t3["demandScore"], 68)

    def test_transcript_failure_spiral_and_settings_extraction(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp) / "transcript.jsonl"
            steps = [
                {
                    "step_index": 0,
                    "type": "USER_INPUT",
                    "content": (
                        "<USER_REQUEST>\nFix the auth test\n</USER_REQUEST>\n"
                        "<USER_SETTINGS_CHANGE>\n"
                        "The user changed setting `Model Selection` from Gemini Neon (High) to Gemini Hydrogen (Low).\n"
                        "</USER_SETTINGS_CHANGE>"
                    ),
                },
                {
                    "step_index": 1,
                    "type": "PLANNER_RESPONSE",
                    "model": "gemini-4-hydrogen-low",
                    "tool_calls": [{"name": "run_command", "args": {"CommandLine": '"pytest"'}}],
                },
                {
                    "step_index": 2,
                    "type": "GENERIC",
                    "status": "DONE",
                    "exit_code": 1,
                    "content": "Command exited with code 1.\nAssertionError: token mismatch",
                },
                {
                    "step_index": 3,
                    "type": "GENERIC",
                    "status": "DONE",
                    "exit_code": 1,
                    "content": "Command exited with code 1.\nAssertionError: still failing",
                },
                {
                    "step_index": 4,
                    "type": "USER_INPUT",
                    "content": "<USER_REQUEST>\nIt is still broken with the same error\n</USER_REQUEST>",
                },
            ]
            tpath.write_text("\n".join(json.dumps(s) for s in steps) + "\n", encoding="utf-8")

            traj = mf.parse_transcript(str(tpath))
            self.assertEqual(traj["consecutive_errors"], 2)
            self.assertIn("Gemini Neon (High)", traj["observed_models"])
            self.assertIn("Gemini Hydrogen (Low)", traj["observed_models"])

            demand = mf.classify_task_demand(traj["latest_user_prompt"], traj, spiral_escalation=True)
            self.assertTrue(demand["isFailureSpiral"])
            self.assertEqual(demand["recommendedTier"], 3)

            # Verify exit_code == 0 clears the error streak
            steps.append(
                {
                    "step_index": 5,
                    "type": "GENERIC",
                    "status": "DONE",
                    "exit_code": 0,
                    "content": "Command exited with code 0.\nAll tests passed",
                }
            )
            tpath.write_text("\n".join(json.dumps(s) for s in steps) + "\n", encoding="utf-8")
            cleared_traj = mf.parse_transcript(str(tpath))
            self.assertEqual(cleared_traj["consecutive_errors"], 0)
            self.assertEqual(cleared_traj["active_errors"], [])

    def test_dropdown_pool_filtering_never_recommends_unavailable_models(self) -> None:
        # Simulate a Free-tier user who ONLY has Hydrogen Low and Hydrogen High in their dropdown
        cfg = dict(mf.DEFAULT_CONFIG)
        cfg["availableModels"] = ["Gemini Hydrogen (Low)", "Gemini Hydrogen (High)"]

        traj = mf.parse_transcript(None)
        hard_prompt = (
            "Architect a zero-downtime database migration plan with race condition analysis and formal invariants "
            "across auth.py, billing.py, and ledger.py"
        )
        demand = mf.classify_task_demand(hard_prompt, traj)
        self.assertEqual(demand["recommendedTier"], 3)

        # When on Hydrogen (Low), can only recommend Hydrogen (High) — NEVER Neon or Carbon
        active_low = mf.resolve_model("Gemini Hydrogen (Low)", self.catalog)
        pool, source = mf.build_candidate_pool(cfg, self.catalog, [], active_low)
        self.assertEqual(source, "configured")
        rec_from_low = mf.recommend_model(active_low, demand, pool, source, cfg, traj)
        self.assertTrue(rec_from_low["shouldNudge"])
        self.assertEqual(rec_from_low["recommendedModel"], "Gemini Hydrogen (High)")
        self.assertNotIn("Neon", rec_from_low["userMarkdown"])

        # When already on Hydrogen (High) (their max available model), stay completely silent
        active_high = mf.resolve_model("Gemini Hydrogen (High)", self.catalog)
        pool_high, _ = mf.build_candidate_pool(cfg, self.catalog, [], active_high)
        rec_from_high = mf.recommend_model(active_high, demand, pool_high, source, cfg, traj)
        self.assertFalse(rec_from_high["shouldNudge"])

    def test_both_directions_upgrade_and_downgrade(self) -> None:
        cfg = dict(mf.DEFAULT_CONFIG)
        cfg["availableModels"] = [
            "Gemini Hydrogen (Medium)",
            "Gemini Carbon (Medium)",
            "Gemini Neon (High)",
        ]
        traj = mf.parse_transcript(None)

        # 1. Downgrade (Quota-saver): Neon (High) on a trivial commit message task
        active_neon = mf.resolve_model("Gemini Neon (High)", self.catalog)
        pool, source = mf.build_candidate_pool(cfg, self.catalog, [], active_neon)
        easy_demand = mf.classify_task_demand("Write a commit message for fixing a typo in README.md", traj)
        down_rec = mf.recommend_model(active_neon, easy_demand, pool, source, cfg, traj)
        self.assertTrue(down_rec["shouldNudge"])
        self.assertEqual(down_rec["direction"], "downgrade")
        self.assertEqual(down_rec["recommendedModel"], "Gemini Hydrogen (Medium)")

        # 2. Mid-thread cache protection: Turn 5 quick follow-up should NOT nag to downgrade in balanced mode
        deep_thread_traj = dict(traj, turn_count=5)
        no_cache_bust = mf.recommend_model(active_neon, easy_demand, pool, source, cfg, deep_thread_traj)
        self.assertFalse(no_cache_bust["shouldNudge"])

        # 3. Upgrade: Hydrogen (Medium) on a complex concurrency + architecture task
        active_hydro = mf.resolve_model("Gemini Hydrogen (Medium)", self.catalog)
        hard_demand = mf.classify_task_demand(
            "Debug the thread-safe mutex deadlock and race condition in our distributed consensus state machine",
            traj,
        )
        up_rec = mf.recommend_model(active_hydro, hard_demand, pool, source, cfg, traj)
        self.assertTrue(up_rec["shouldNudge"])
        self.assertEqual(up_rec["direction"], "upgrade")
        self.assertEqual(up_rec["recommendedModel"], "Gemini Neon (High)")

    def test_pre_invocation_hook_schema_gates_and_cooldown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            artifact_dir = tmp_path / "artifacts"
            data_dir = tmp_path / "plugin_data"

            with patch.dict(os.environ, {"PLUGIN_DATA": str(data_dir)}):
                # 1. Bypass when invocationNum > 0
                payload_midturn = {
                    "conversationId": "conv-1",
                    "invocationNum": 1,
                    "modelName": "gemini-4-neon-high",
                    "lastUserInput": "Fix a typo in README",
                    "artifactDirectoryPath": str(artifact_dir),
                }
                out_buf = io.StringIO()
                with patch.object(sys, "stdin", io.StringIO(json.dumps(payload_midturn))), patch.object(
                    sys, "stdout", out_buf
                ):
                    mf.run_hook_from_stdin()
                self.assertEqual(json.loads(out_buf.getvalue()), {})

                # 2. Bypass for Orchestrator / Auto
                payload_orch = {
                    "conversationId": "conv-1",
                    "invocationNum": 0,
                    "modelName": "Orchestrator (Neon)",
                    "lastUserInput": "Fix a typo in README",
                    "artifactDirectoryPath": str(artifact_dir),
                }
                out_buf = io.StringIO()
                with patch.object(sys, "stdin", io.StringIO(json.dumps(payload_orch))), patch.object(
                    sys, "stdout", out_buf
                ):
                    mf.run_hook_from_stdin()
                self.assertEqual(json.loads(out_buf.getvalue()), {})

                # 3. Valid zero-token user_markdown output on turn 1 mismatch
                payload_nudge = {
                    "conversationId": "conv-2",
                    "invocationNum": 0,
                    "modelName": "gemini-4-neon-high",
                    "lastUserInput": "<USER_REQUEST>\nFix a typo in README.md\n</USER_REQUEST>",
                    "artifactDirectoryPath": str(artifact_dir),
                }
                out_buf = io.StringIO()
                with patch.object(sys, "stdin", io.StringIO(json.dumps(payload_nudge))), patch.object(
                    sys, "stdout", out_buf
                ):
                    mf.run_hook_from_stdin()

                parsed = json.loads(out_buf.getvalue())
                # Verify strict PreInvocationHookResult keys (no unknown keys allowed by protojson)
                self.assertTrue(set(parsed.keys()).issubset({"injectSteps", "terminationBehavior"}))
                steps = parsed["injectSteps"]
                self.assertEqual(len(steps), 1)
                sys_msg = steps[0]["systemMessage"]
                self.assertEqual(sys_msg["systemMessage"], "")  # Zero tokens sent to LLM
                md = sys_msg["metadata"]["user_markdown"]
                self.assertTrue(md.startswith("🎯 **ModelFit**"), md)
                self.assertNotIn("💡", md)
                self.assertLess(len(md.split()), 30, md)

                # 4. Cooldown suppresses back-to-back nudge on immediate next turn with same model
                out_buf_cooldown = io.StringIO()
                with patch.object(sys, "stdin", io.StringIO(json.dumps(payload_nudge))), patch.object(
                    sys, "stdout", out_buf_cooldown
                ):
                    mf.run_hook_from_stdin()
                self.assertEqual(json.loads(out_buf_cooldown.getvalue()), {})

    def test_single_evaluation_latency_under_5ms(self) -> None:
        traj = mf.parse_transcript(None)
        active = mf.resolve_model("Gemini Neon (High)", self.catalog)
        pool, source = mf.build_candidate_pool(mf.DEFAULT_CONFIG, self.catalog, [], active)

        start = time.perf_counter()
        for _ in range(20):
            d = mf.classify_task_demand("Design a distributed event-driven state machine with race condition checks", traj)
            mf.recommend_model(active, d, pool, source, mf.DEFAULT_CONFIG, traj)
        avg_ms = ((time.perf_counter() - start) / 20.0) * 1000.0
        self.assertLess(avg_ms, 5.0, f"Expected <5ms per evaluation, got {avg_ms:.2f}ms")

    def test_default_antigravity_preset_works_out_of_the_box(self) -> None:
        cfg = dict(mf.DEFAULT_CONFIG)
        self.assertEqual(cfg["planPreset"], "antigravity-default")
        traj = mf.parse_transcript(None)

        active_hydro = mf.resolve_model("Gemini Hydrogen (Low)", self.catalog)
        pool, source = mf.build_candidate_pool(cfg, self.catalog, [], active_hydro)
        self.assertEqual(source, "preset:antigravity-default")
        pool_names = {m["displayName"] for m in pool}
        self.assertIn("Gemini Neon (High)", pool_names)
        self.assertIn("Gemini Carbon (Medium)", pool_names)
        self.assertIn("Orchestrator (Neon)", pool_names)

        hard_demand = mf.classify_task_demand(
            "Architect a distributed state machine and debug the thread-safe mutex deadlock race condition",
            traj,
        )
        rec = mf.recommend_model(active_hydro, hard_demand, pool, source, cfg, traj)
        self.assertTrue(rec["shouldNudge"])
        self.assertEqual(rec["direction"], "upgrade")

    def test_byok_and_custom_user_llms(self) -> None:
        # 1. Built-in open/BYOK families resolve out of the box
        r1 = mf.resolve_model("deepseek-r1", self.catalog)
        self.assertTrue(r1["known"])
        self.assertEqual(r1["baseTier"], 3)

        codestral = mf.resolve_model("Codestral-2501", self.catalog)
        self.assertTrue(codestral["known"])
        self.assertEqual(codestral["baseTier"], 2)

        llama_small = mf.resolve_model("llama-3.2-8b-instruct", self.catalog)
        self.assertTrue(llama_small["known"])
        self.assertEqual(llama_small["baseTier"], 1)

        # 2. Custom / private enterprise BYOK LLMs registered via customModels or Name:Tier
        custom_map = {
            "Acme-Internal-Reasoner": {"tier": 3},
            "Local-Ollama-Fast": {"tier": 1},
        }
        cfg = dict(mf.DEFAULT_CONFIG)
        cfg["availableModels"] = ["Local-Ollama-Fast", "Acme-Internal-Reasoner", "Untagged-Mini-Helper"]
        cfg["customModels"] = custom_map

        traj = mf.parse_transcript(None)
        active_fast = mf.resolve_model("Local-Ollama-Fast", self.catalog, custom_models=custom_map)
        self.assertTrue(active_fast["known"])
        self.assertEqual(active_fast["baseTier"], 1)

        pool, source = mf.build_candidate_pool(cfg, self.catalog, [], active_fast)
        self.assertEqual(source, "configured")
        pool_by_name = {m["displayName"]: m for m in pool}
        self.assertEqual(pool_by_name["Acme-Internal-Reasoner"]["baseTier"], 3)
        self.assertEqual(pool_by_name["Untagged-Mini-Helper"]["baseTier"], 1)

        # Upgrade nudge recommends the user's custom Tier 3 BYOK model
        hard_demand = mf.classify_task_demand(
            "Perform a security audit and concurrency deadlock root-cause analysis across auth.py, token.py, and session.py",
            traj,
        )
        up_rec = mf.recommend_model(active_fast, hard_demand, pool, source, cfg, traj)
        self.assertTrue(up_rec["shouldNudge"])
        self.assertEqual(up_rec["direction"], "upgrade")
        self.assertEqual(up_rec["recommendedModel"], "Acme-Internal-Reasoner")

        # Downgrade nudge from custom Tier 3 BYOK model recommends user's custom Tier 1 model
        active_heavy = mf.resolve_model("Acme-Internal-Reasoner", self.catalog, custom_models=custom_map)
        easy_demand = mf.classify_task_demand("Fix the typo in README.md", traj)
        down_rec = mf.recommend_model(active_heavy, easy_demand, pool, source, cfg, traj)
        self.assertTrue(down_rec["shouldNudge"])
        self.assertEqual(down_rec["direction"], "downgrade")
        self.assertIn(down_rec["recommendedModel"], {"Local-Ollama-Fast", "Untagged-Mini-Helper"})

    def test_quiet_by_default_on_everyday_prompts(self) -> None:
        """Balanced mode must stay silent for normal coding, even on light or frontier models."""
        cfg = dict(mf.DEFAULT_CONFIG)
        traj = mf.parse_transcript(None)
        everyday = [
            "Implement a new POST /api/webhooks handler in server.py and add unit tests",
            "Refactor the user service to use dependency injection",
            "Why is this test failing with a KeyError?",
            "Add pagination to the orders endpoint",
        ]
        for model in ("Gemini Hydrogen (Low)", "Gemini Hydrogen (High)", "Gemini Carbon (Medium)", "Gemini Neon (High)"):
            active = mf.resolve_model(model, self.catalog)
            pool, source = mf.build_candidate_pool(cfg, self.catalog, [], active)
            for prompt in everyday:
                d = mf.classify_task_demand(prompt, traj)
                rec = mf.recommend_model(active, d, pool, source, cfg, traj)
                self.assertFalse(rec["shouldNudge"], f"{model} nudged on everyday prompt: {prompt} -> {rec['userMarkdown']}")

        # Frontier model + short generic prompt WITHOUT an explicit light-task signal stays silent
        neon = mf.resolve_model("Gemini Neon (High)", self.catalog)
        pool, source = mf.build_candidate_pool(cfg, self.catalog, [], neon)
        d = mf.classify_task_demand("hello, can you help?", traj)
        self.assertFalse(mf.recommend_model(neon, d, pool, source, cfg, traj)["shouldNudge"])

    def test_nudge_copy_is_short_and_friendly(self) -> None:
        cfg = dict(mf.DEFAULT_CONFIG)
        traj = mf.parse_transcript(None)
        neon = mf.resolve_model("Gemini Neon (High)", self.catalog)
        pool, source = mf.build_candidate_pool(cfg, self.catalog, [], neon)
        d = mf.classify_task_demand("Write a git commit message for fixing a typo in README.md", traj)
        rec = mf.recommend_model(neon, d, pool, source, cfg, traj)
        self.assertEqual(
            rec["userMarkdown"],
            "🎯 **ModelFit** · Seems like you're drafting a commit message — "
            "**Gemini Hydrogen (Medium)** is lighter and faster for that.",
        )

    def test_conversation_budget_and_snooze_after_ignores(self) -> None:
        # Budget: after one nudge, stay quiet on the same model; allow again if user switched
        entry = {"count": 1, "lastModel": "Gemini Neon (High)", "spiralShown": False}
        self.assertFalse(mf.nudge_allowed_in_conversation(entry, "Gemini Neon (High)", False, 2))
        self.assertTrue(mf.nudge_allowed_in_conversation(entry, "Gemini Hydrogen (Low)", False, 2))
        self.assertTrue(mf.nudge_allowed_in_conversation(entry, "Gemini Neon (High)", True, 2))
        entry_full = {"count": 2, "lastModel": "Gemini Neon (High)", "spiralShown": True}
        self.assertFalse(mf.nudge_allowed_in_conversation(entry_full, "Gemini Hydrogen (Low)", False, 2))

        # Snooze: 3 ignored nudges of the same kind -> snoozed for 7 days; following resets
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            cfg = dict(mf.DEFAULT_CONFIG)
            key = mf.feedback_key("Gemini Neon (High)", "downgrade")
            now = 1_000_000.0
            mf.record_nudge_feedback(key, False, cfg, data_dir, now)
            mf.record_nudge_feedback(key, False, cfg, data_dir, now)
            self.assertFalse(mf.is_snoozed(key, data_dir, now))
            mf.record_nudge_feedback(key, False, cfg, data_dir, now)
            self.assertTrue(mf.is_snoozed(key, data_dir, now + 86400))
            self.assertFalse(mf.is_snoozed(key, data_dir, now + 8 * 86400))

            key2 = mf.feedback_key("Gemini Hydrogen (Low)", "upgrade")
            mf.record_nudge_feedback(key2, False, cfg, data_dir, now)
            mf.record_nudge_feedback(key2, False, cfg, data_dir, now)
            mf.record_nudge_feedback(key2, True, cfg, data_dir, now)
            mf.record_nudge_feedback(key2, False, cfg, data_dir, now)
            self.assertFalse(mf.is_snoozed(key2, data_dir, now))

    def test_cli_add_custom_model_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            with patch.object(mf, "CONFIG_PATH", cfg_path):
                out_buf = io.StringIO()
                with patch.object(sys, "stdout", out_buf):
                    rc = mf.main(["--add-custom-model", "My-Custom-Reasoner:3, Fast-Local-Coder:1"])
                self.assertEqual(rc, 0)
                saved = mf.load_config(cfg_path)
                self.assertEqual(saved["planPreset"], "antigravity-default")
                self.assertEqual(saved["customModels"]["My-Custom-Reasoner"]["tier"], 3)
                self.assertEqual(saved["customModels"]["Fast-Local-Coder"]["tier"], 1)

    def test_general_non_coding_domains_and_domain_best_pick(self) -> None:
        """Verifies Writing, Research/Strategy, Math/Science, and Everyday non-coding prompts."""
        cfg = dict(mf.DEFAULT_CONFIG)
        traj = mf.parse_transcript(None)

        # 1. Frontier model on lightweight non-coding tasks -> gentle step-down nudge
        opus = mf.resolve_model("Claude Opus 5.5 (Medium)", self.catalog)
        self.assertTrue(opus["known"])
        self.assertEqual(opus["familyId"], "claude-opus")
        pool_opus, src_opus = mf.build_candidate_pool(cfg, self.catalog, [], opus)

        for light_prompt in (
            "Write a quick reply thanking Sarah for sending the meeting notes",
            "Convert 75 miles to kilometers",
            "Proofread my spelling and grammar in this short note",
        ):
            d = mf.classify_task_demand(light_prompt, traj)
            self.assertEqual(d["recommendedTier"], 1, light_prompt)
            rec = mf.recommend_model(opus, d, pool_opus, src_opus, cfg, traj)
            self.assertTrue(rec["shouldNudge"], light_prompt)
            self.assertEqual(rec["direction"], "downgrade")
            self.assertIn("Gemini Hydrogen", rec["recommendedModel"])

        # 2. Everyday balanced non-coding prompts -> passive mode stays quiet, bestForPrompt picks Tier 2
        for balanced_prompt in (
            "Write a blog post about remote team communication habits",
            "Compare and contrast Notion and Linear with pros and cons for a 20-person team",
            "Create a study guide for an introductory macroeconomics exam",
            "Analyze these survey metrics and summarize the key customer trends",
        ):
            d = mf.classify_task_demand(balanced_prompt, traj)
            self.assertEqual(d["recommendedTier"], 2, balanced_prompt)
            for m_name in ("Gemini Hydrogen (Low)", "Gemini Carbon (Medium)", "Gemini Neon (High)"):
                act = mf.resolve_model(m_name, self.catalog)
                p, s = mf.build_candidate_pool(cfg, self.catalog, [], act)
                rec = mf.recommend_model(act, d, p, s, cfg, traj)
                self.assertFalse(rec["shouldNudge"], f"{m_name} should stay silent on: {balanced_prompt}")
                self.assertIn("Gemini Carbon", rec["bestForPrompt"])

        # 3. Lightweight model on deep non-coding reasoning -> step-up nudge
        hydro = mf.resolve_model("Gemini Hydrogen (Low)", self.catalog)
        pool_hydro, src_hydro = mf.build_candidate_pool(cfg, self.catalog, [], hydro)
        for deep_prompt, expected_domain in (
            (
                "Prove by induction that the sum of the first n odd integers equals n^2 and show every formal step",
                "math_science",
            ),
            (
                "Review this indemnification contract clause for liability exposure and regulatory compliance risk",
                "writing",
            ),
            (
                "Build a decision framework evaluating strategic trade-offs and unit economics for entering the EU market",
                "research",
            ),
        ):
            d = mf.classify_task_demand(deep_prompt, traj)
            self.assertEqual(d["recommendedTier"], 3, deep_prompt)
            self.assertEqual(d["domain"], expected_domain, deep_prompt)
            rec = mf.recommend_model(hydro, d, pool_hydro, src_hydro, cfg, traj)
            self.assertTrue(rec["shouldNudge"], deep_prompt)
            self.assertEqual(rec["direction"], "upgrade")

        # 4. Domain-specialty tie-breaking when multiple Tier 3 vendors exist in the user's dropdown
        multi_cfg = dict(mf.DEFAULT_CONFIG)
        multi_cfg["availableModels"] = [
            "Gemini Hydrogen (Medium)",
            "Gemini Neon (Medium)",
            "Claude Opus (Medium)",
        ]
        pool_multi, src_multi = mf.build_candidate_pool(multi_cfg, self.catalog, [], hydro)

        legal_demand = mf.classify_task_demand(
            "Review this contract clause for indemnification liability exposure and regulatory compliance risks",
            traj,
        )
        legal_rec = mf.recommend_model(hydro, legal_demand, pool_multi, src_multi, multi_cfg, traj)
        self.assertEqual(legal_rec["recommendedModel"], "Claude Opus (Medium)")

        math_demand = mf.classify_task_demand(
            "Prove by induction that every tree with n vertices has n-1 edges using formal logic",
            traj,
        )
        math_rec = mf.recommend_model(hydro, math_demand, pool_multi, src_multi, multi_cfg, traj)
        self.assertEqual(math_rec["recommendedModel"], "Gemini Neon (Medium)")


if __name__ == "__main__":
    unittest.main()
