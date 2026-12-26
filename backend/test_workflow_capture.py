"""
Tests for workflow capture. Run from backend/:  python -m unittest -v test_workflow_capture

All data is made up. Claude is always replaced by a stand-in, so running this
never costs money, even when a key is set.
"""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

import knowledge_store as ks
import main
import workflow_capture as wc

# ── A tiny recorded page: same structure rrweb produces ──────────────────────
CP, ISIN, SFDR, YES, NO, SAVE, PIN, BLANK = 10, 20, 30, 40, 41, 50, 60, 70


def el(id, tag, *children, **attrs):
    attrs = {k.replace("_", "-"): v for k, v in attrs.items()}
    return {"id": id, "type": 2, "tagName": tag, "attributes": attrs, "childNodes": list(children)}


def txt(id, text):
    return {"id": id, "type": 3, "textContent": text}


def field(id, label, control):
    return el(id + 1, "label", el(id + 2, "span", txt(id + 3, label)), control)


def page():
    return {"type": 2, "data": {"node": el(
        1, "section",
        el(2, "h2", txt(3, "Test Record Screen")),
        field(CP, "Counterparty", el(CP, "input", placeholder="e.g. EXAMPLE BANK")),
        field(ISIN, "ISIN", el(ISIN, "input", placeholder="e.g. ZZ999")),
        field(SFDR, "SFDR Classification", el(SFDR, "select", value="Article 8")),
        el(42, "div", el(YES, "button", txt(43, "Yes")), el(NO, "button", txt(44, "No")),
           role="group", aria_label="Regulatory Based"),
        el(SAVE, "button", el(51, "span", txt(52, "Verify & Save Record"))),
        field(PIN, "PIN", el(PIN, "input", type="password")),
        el(BLANK, "div"),
    )}}


def typed(id, text):  # one event per key press, like the real recorder
    return [{"type": 3, "data": {"source": 5, "id": id, "text": text[:n]}} for n in range(1, len(text) + 1)]


def chose(id, text):
    return [{"type": 3, "data": {"source": 5, "id": id, "text": text}}]


def click(id):
    return [{"type": 3, "data": {"source": 2, "type": 2, "id": id}}]


SESSION_A = [page(), *click(CP), *typed(CP, "Nordlicht Testbank"), *typed(ISIN, "XX0000000001"),
             *chose(SFDR, "Article 9"), *click(YES), *click(51)]
SESSION_B = [page(), *click(NO), *typed(CP, "Muster Bank"), *click(SAVE)]  # other order, no ISIN, no SFDR

STEPS_A = ['Enter "Nordlicht Testbank" in the "Counterparty" field.',
           'Enter "XX0000000001" in the "ISIN" field.',
           'Select "Article 9" in the "SFDR Classification" field.',
           'In "Regulatory Based", click "Yes".',
           'Click "Verify & Save Record".']
STEPS_B = ['In "Regulatory Based", click "No".',
           'Enter "Muster Bank" in the "Counterparty" field.',
           'Click "Verify & Save Record".']


class CaptureTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "persisted_knowledge.json"
        for p in (patch.object(ks, "PERSISTED_FILE", self.file),
                  patch.object(wc, "_ask_claude", side_effect=RuntimeError("no key")),
                  patch.object(main, "_generate_grounded", side_effect=RuntimeError("no key"))):
            p.start()
            self.addCleanup(p.stop)

    def record(self, events, expert_id="exp_jacob_keller", **meta):
        return main.process_workflow(main.WorkflowPayload(events=events, meta={"expert_id": expert_id, **meta}))

    def ask(self, question):
        return main.answer(main.AnswerRequest(question=question))


class FromRecordingToSteps(CaptureTest):
    def test_two_sessions_give_two_guides_in_their_own_order(self):
        a, b = self.record(SESSION_A).procedure, self.record(SESSION_B).procedure
        self.assertEqual(a.steps, STEPS_A)
        self.assertEqual(b.steps, STEPS_B)
        self.assertEqual(a.title, "Test Record Screen (Counterparty: Nordlicht Testbank)")
        self.assertEqual(b.title, "Test Record Screen (Counterparty: Muster Bank)")

    def test_skipped_field_never_appears(self):
        # The browser also claims a full form; only the recording may count.
        self.record(SESSION_B, form={"isin": "YY-NEVER-TYPED", "sfdrArticle": "Article 6"})
        saved = self.file.read_text(encoding="utf8")
        for word in ("ISIN", "SFDR", "Article", "NEVER", "EXAMPLE", "ZZ999", "Alpen", "PAI"):
            self.assertNotIn(word, saved)

    def test_empty_session_gives_a_message_and_saves_nothing(self):
        for events in ([], [page()], [page(), *click(CP), *click(BLANK)], [page(), *typed(CP, "a"), *chose(CP, "")]):
            with self.assertRaises(HTTPException) as caught:
                self.record(events)
            self.assertEqual(caught.exception.status_code, 422)
            self.assertIn("Nothing to save", caught.exception.detail)
        self.assertFalse(self.file.exists())

    def test_corrected_typing_keeps_the_final_value_and_returning_is_a_new_step(self):
        steps = self.record([page(), *typed(CP, "Wrnog"), *typed(CP, "Right"), *click(YES),
                             *typed(CP, "Later"), *click(YES), *chose(CP, "")]).procedure.steps
        self.assertEqual(steps, ['Enter "Right" in the "Counterparty" field.',
                                 'In "Regulatory Based", click "Yes".',
                                 'Enter "Later" in the "Counterparty" field.',
                                 'In "Regulatory Based", click "Yes".',
                                 'Clear the "Counterparty" field.'])

    def test_password_is_not_stored(self):
        self.record([page(), *typed(PIN, "secret77"), *click(SAVE)])
        saved = self.file.read_text(encoding="utf8")
        self.assertIn('field (value hidden)', saved)
        self.assertNotIn("secret77", saved)

    def test_page_changes_during_the_recording_are_followed(self):
        steps = self.record([page(), {"type": 3, "data": {
            "source": 0, "removes": [{"parentId": 1, "id": SAVE}],
            "adds": [{"parentId": 1, "nextId": None, "node": el(80, "button")},
                     {"parentId": 80, "nextId": None, "node": txt(81, "Send")}],
            "texts": [{"id": 13, "value": "Client"}], "attributes": []}},
            *typed(CP, "Muster Bank"), *click(80)]).procedure.steps
        self.assertEqual(steps, ['Enter "Muster Bank" in the "Client" field.', 'Click "Send".'])


class WordingByClaude(CaptureTest):
    """Claude's reply is a stand-in here; these test what we do with it."""

    def guide(self, title, steps):
        wc._ask_claude.side_effect = None
        wc._ask_claude.return_value = wc._GuideDraft(title=title, steps=steps)
        return wc.write_guide(SESSION_B, "any-model")

    def test_faithful_draft_is_used(self):
        steps = ['Press "No" in "Regulatory Based".', 'Type "Muster Bank" into the "Counterparty" field.',
                 'Press the "Verify & Save Record" button.']
        guide = self.guide("How to record Muster Bank", steps)
        self.assertEqual((guide["method"], guide["steps"]), ("claude", steps))

    def test_drafts_that_go_beyond_the_recording_are_rejected(self):
        bad = {
            "extra step": [*STEPS_B, "Check the PAI indicators."],
            "missing step": STEPS_B[:2],
            "wrong order": [STEPS_B[1], STEPS_B[0], STEPS_B[2]],
            "wrong value": [STEPS_B[0], STEPS_B[1].replace("Muster", "Alpen"), STEPS_B[2]],
            "value left out": [STEPS_B[0], 'Enter the value in the "Counterparty" field.', STEPS_B[2]],
            "added advice": [STEPS_B[0], STEPS_B[1], STEPS_B[2] + " Wait for approval."],
            "opposite": ['In "Regulatory Based", do not click "No".', *STEPS_B[1:]],
        }
        for name, steps in bad.items():
            with self.subTest(name):
                guide = self.guide("Test Record Screen", steps)
                self.assertEqual((guide["method"], guide["steps"]), ("plain", STEPS_B))
                self.assertIn("did not match the recording", guide["label"])
        self.assertEqual(self.guide("Verify SFDR data", STEPS_B)["method"], "plain")

    def test_without_claude_the_guide_is_plain_and_says_so(self):
        procedure = self.record(SESSION_A).procedure
        self.assertEqual(procedure.method, "plain")
        self.assertIn("Claude was not available", procedure.label)


class FindingTheGuide(CaptureTest):
    QUESTION = "How do I fill in the test record screen for Nordlicht Testbank?"

    def test_question_finds_and_cites_the_guide(self):
        self.assertNotEqual(self.ask(self.QUESTION).engine, "grounded")  # unknown before the recording
        saved = self.record(SESSION_A)
        self.record(SESSION_B)
        reply = self.ask(self.QUESTION)
        self.assertEqual(reply.engine, "grounded")
        self.assertEqual([s.text for s in reply.steps], STEPS_A)
        self.assertEqual(reply.document_citations[0]["source_id"], saved.knowledge_id)
        self.assertIn("Claude was not available", reply.answer)

    def test_recorded_guide_goes_before_the_canned_demo_answer(self):
        question = "How do I verify SFDR data for Nordlicht Testbank?"
        self.assertEqual(self.ask(question).engine, "demo_hardcoded")
        self.record(SESSION_A)
        self.assertEqual([s.text for s in self.ask(question).steps], STEPS_A)

    def test_guide_for_one_client_does_not_answer_for_another(self):
        self.record(SESSION_A)
        self.assertEqual(self.ask("How do I verify SFDR data for Alpen Privatbank?").engine, "demo_hardcoded")
        general = self.ask("How do I open master data for a new ISIN?")
        self.assertNotIn("Nordlicht", " ".join([general.answer, *[s.text for s in general.steps]]))

    def test_guide_for_the_named_client_goes_before_the_general_runbook(self):
        page_b = page()
        page_b["data"]["node"]["childNodes"][0]["childNodes"][0]["textContent"] = "Master Data Opening"
        self.record([page_b, *typed(ISIN, "XX0000000002"), *typed(CP, "Muster Handelsbank")])
        reply = self.ask("How do I do the master data opening for Muster Handelsbank?")
        self.assertEqual(reply.document_citations[0]["source_type"], "captured_workflow")
        self.assertIn("runbook", [c["source_type"] for c in reply.document_citations])

    def test_recording_by_a_non_expert_stays_a_draft(self):
        self.assertEqual(self.record(SESSION_A, expert_id="user_cosmina").trust_level, "draft")
        self.assertEqual(self.ask(self.QUESTION).engine, "escalation_needed")


if __name__ == "__main__":
    unittest.main()
