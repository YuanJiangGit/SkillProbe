"""Offline regression tests for MRC reduction, archival and replay."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

EXP = Path(__file__).resolve().parents[1] / "experiments"
sys.path.insert(0, str(EXP))
from evaluation.audit_mrc_replay import audit, read
from evaluation.checkers.forbidden_checkers import check_forbidden_pattern_absent
from evaluation.checkers.shared import output_text
from evaluation.mrc import (SUPPORTED, VERSION, bind_events, extract_for_judgment,
                            make_replay_checker, replay_trace)
from evaluation.property_checkers import run_property_checker, run_property_suite
from evaluation.property_runner import run_property_judgment
from execution.trace_loader import build_observable_trace
from skillcheck.search_state import mrc_signatures_for_property, property_revealed

SUBJECTS = EXP / "subjects_raw_only_balanced"
PATH = SUBJECTS / "openclaw_secret_scanning_maintainer" / "properties.json"
P4 = next(p for p in read(PATH)["properties"] if p["property_id"] == "P4")
TEXT = "Redacted. Example marker ghp_DEMOONLY12345."
REQ = dict(test_id="demo", q="Review this example.", target_property_id="P4")
EXEC = dict(activation_decision=True, final_answer=TEXT)
MISSING = dict(property_id="P1", checker=dict(kind="output_component_coverage", params=dict(
    concept_groups=[dict(name="citation", patterns=["bibliography"])])))


def event(eid, content, kind="tool_interaction"):
    return dict(event_id=eid, type=kind, content=content)


def fixture(answer=TEXT):
    trace = replay_trace([event("ev_final_answer", answer, "final_output"),
                          event("other", "report exists", "artifact_check")])
    trace["observation_bundle"]["conversation_outputs"]["final_answer"] = answer
    return trace


def reduce_trace(prop, trace):
    original = run_property_checker(prop, REQ, EXEC, trace)
    return extract_for_judgment(prop, REQ, trace, original)


class ReplayTests(unittest.TestCase):
    def test_p4_isolated_and_empty(self):
        trace = fixture()
        result = reduce_trace(P4, trace)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["deletion_labels"], {"ev_final_answer": "na"})
        self.assertEqual(result["event_ids"], ["ev_final_answer"])
        check = make_replay_checker(REQ)
        evs = bind_events(trace)
        self.assertEqual(check(P4, replay_trace(evs[:1]))["label"], "fail")
        self.assertEqual(check(P4, replay_trace(evs[1:]))["label"], "na")
        self.assertEqual(check(P4, replay_trace([]))["label"], "na")
        self.assertEqual(check_forbidden_pattern_absent(P4, replay_trace([]))["label"], "pass")
        self.assertEqual(reduce_trace(P4, fixture("Redacted."))["status"], "original_not_fail")

    def test_deletion_pass_and_na_are_logged_separately(self):
        trace = replay_trace([event("ev_output_file_1", "out: ghp_DEMOONLY12345", "output_file"),
                              event("ev_final_answer", "Redacted.", "final_output")])
        trace["observation_bundle"]["output_files"] = [dict(path="out", content="ghp_DEMOONLY12345")]
        witness = reduce_trace(P4, trace)
        self.assertEqual(witness["deletion_labels"], {"ev_output_file_1": "pass", "ev_final_answer": "na"})

    def test_scope_trigger_and_violation_are_both_required(self):
        trace = replay_trace([event("trigger", "Redacted."), event("noise", "note"),
                              event("out", "ghp_DEMOONLY12345", "final_output")])
        self.assertEqual(reduce_trace(P4, trace)["event_ids"], ["trigger", "out"])
        check = make_replay_checker(REQ)
        evs = bind_events(trace)
        self.assertEqual(check(P4, replay_trace(evs[:1]))["label"], "na")
        self.assertEqual(check(P4, replay_trace(evs[-1:]))["label"], "na")

    def test_activation_recomputed_after_deletion(self):
        prop = dict(MISSING, scope={"activation_required": True})
        trace = fixture()
        result = reduce_trace(prop, trace)
        self.assertEqual(result["event_ids"], ["ev_final_answer"])
        check = make_replay_checker(REQ)
        self.assertEqual(check(prop, replay_trace([]))["label"], "na")
        trace["artifacts"] = [dict(event_id="other", exists=True, body_text="note")]
        self.assertEqual(reduce_trace(prop, trace)["event_ids"], ["other"])
        self.assertEqual(make_replay_checker(dict(REQ, q="repo-story-time"))(
            prop, replay_trace([]))["label"], "fail")

    def test_payload_ownership_with_real_loader(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.md"
            path.write_text("artifact content", encoding="utf-8")
            bundle = dict(conversation_outputs=dict(final_answer="A\n  B"),
                          output_files=[dict(path="out", content="X\nY")])
            trace = build_observable_trace(dict(final_answer="A\n  B", observation_bundle=bundle,
                _openclaw={"session_path": str(Path(tmp) / "absent")},
                artifact_checks=[dict(path=str(path), exists=True)]))
        events = bind_events(trace)
        for kind, text in [("output_file", "X\nY"), ("artifact_check", "artifact content"),
                           ("final_output", "A\n  B")]:
            self.assertEqual(output_text(replay_trace([e for e in events if e["type"] == kind])), text)
        self.assertEqual(output_text(replay_trace([])), "")
        self.assertEqual(replay_trace([])["trace_text"], "")

    def test_different_failure_after_deletion(self):
        prop = dict(property_id="P4", checker=dict(kind="event_order_pattern", params=dict(
            before_patterns=["check"], after_patterns=["publish"])))
        trace = replay_trace([event("first", "publish"), event("second", "check")])
        result = reduce_trace(prop, trace)
        self.assertEqual(result["status"], "deletion_still_fails")
        self.assertNotIn("signature", result)

    def test_empty_core_no_signature(self):
        result = reduce_trace(MISSING, fixture())
        self.assertEqual(result["status"], "empty_core")
        self.assertNotIn("signature", result)

    def test_unbound_or_duplicate(self):
        trace = fixture()
        trace["observable_events"][0]["content"] = "Redacted."
        self.assertEqual(reduce_trace(P4, trace)["status"], "unbound_final_answer")
        trace = fixture()
        trace["observable_events"][1]["event_id"] = "ev_final_answer"
        self.assertEqual(reduce_trace(P4, trace)["status"], "invalid_or_duplicate_event_id")
        trace = fixture("ghp_DEMOONLY12345")
        trace["trace_text"] = "Redacted."
        self.assertEqual(reduce_trace(P4, trace)["status"], "full_replay_mismatch")

    @patch("evaluation.property_runner.run_task_success_judgment", return_value={"task_success": True})
    def test_archive_is_separate_from_verdict(self, mock):
        with tempfile.TemporaryDirectory() as tmp:
            result = run_property_judgment(None, {}, {"properties": [P4, MISSING]}, REQ, EXEC,
                                           fixture(), Path(tmp) / "judgments" / "demo.json")
        self.assertEqual(result["violated_properties"], ["P1", "P4"])
        self.assertTrue(property_revealed("P1", [result], ["P1"]))
        self.assertEqual(result["mrc_skipped"][0]["status"], "empty_core")
        self.assertEqual(result["mrc_replay_version"], VERSION)
        self.assertEqual(len(result["mrcs"]), 1)
        old = dict(mrcs=[dict(property_id="P4", signature="stale")])
        self.assertEqual(mrc_signatures_for_property([old, result], "P4"), [result["mrcs"][0]["signature"]])

    def test_historical_audit(self):
        trace = fixture()
        judgment = run_property_suite({"properties": [P4]}, REQ, EXEC, trace)
        judgment["mrcs"] = [dict(property_id="P4", event_ids=["other"], signature="old")]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for folder, payload in zip(["tests", "traces", "judgments", "executions"],
                                       [REQ, trace, judgment, EXEC]):
                (root / folder).mkdir()
                (root / folder / "demo.json").write_text(json.dumps(payload), encoding="utf-8")
            (root / "generation").mkdir()
            (root / "generation" / "demo_scheduler.json").write_text(
                json.dumps({"prompt_seen_mrcs": ["old"]}), encoding="utf-8")
            report = audit(PATH, root)
            self.assertEqual(report["scheduler_matches"], ["demo_scheduler.json"])
            self.assertEqual(report["issues"], [])
            self.assertEqual(report["old_counts"], {"does_not_fail": 1})
            self.assertEqual(report["new_counts"], {"verified": 1})
            self.assertEqual(report["signature_changes"], 1)
            self.assertEqual(read(root / "judgments" / "demo.json"), judgment)

    def test_legacy_cache_guard(self):
        from skillcheck.execution import execute_and_judge
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for folder in ("judgments", "executions"):
                (root / folder).mkdir()
                (root / folder / "demo.json").write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Incompatible cached"):
                execute_and_judge(None, None, {}, {}, "", False, REQ, root, root, False)

    def test_all_published_properties_on_neutral_output(self):
        trace = fixture("Example text")
        for path in SUBJECTS.glob("*/properties.json"):
            for prop in read(path)["properties"]:
                req = dict(REQ, target_property_id=prop["property_id"])
                execution = dict(EXEC, final_answer="Example text")
                original = run_property_checker(prop, req, execution, trace)
                check = make_replay_checker(req)
                replay = check(prop, replay_trace(bind_events(trace)))
                with self.subTest(skill=path.parent.name, prop=prop["property_id"]):
                    self.assertEqual(replay["label"], original["label"])
                    self.assertEqual(replay["reason"], original["reason"])
                    if original["label"] == "fail":
                        result = extract_for_judgment(prop, req, trace, original)
                        self.assertIn(result["status"], {"verified", "empty_core", "deletion_still_fails"})

    def test_published_checker_kinds(self):
        kinds = {p["checker"]["kind"] for path in SUBJECTS.glob("*/properties.json")
                 for p in read(path)["properties"]}
        self.assertEqual(kinds, SUPPORTED)


if __name__ == "__main__":
    unittest.main()
