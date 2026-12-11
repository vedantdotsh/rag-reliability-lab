import unittest

from raglab.answering import ABSTENTION_ANSWER, _related, generate_extractive_answer
from raglab.models import Document, RetrievedDocument


def _context(document_id: str, text: str, score: float) -> RetrievedDocument:
    return RetrievedDocument(Document(document_id, document_id, text), score)


class AnsweringTests(unittest.TestCase):
    def test_abstains_without_supported_overlap(self):
        contexts = [_context("a", "The sky is blue.", 2.0)]
        answer = generate_extractive_answer("How do refunds work?", contexts)
        self.assertEqual(answer, ABSTENTION_ANSWER)

    def test_ignores_nonpositive_score_contexts(self):
        text = "Subscriptions can be refunded within 30 days."
        self.assertEqual(
            generate_extractive_answer("When are refunds allowed?", [_context("a", text, 0.0)]),
            ABSTENTION_ANSWER,
        )
        self.assertEqual(
            generate_extractive_answer("When are refunds allowed?", [_context("a", text, -1.0)]),
            ABSTENTION_ANSWER,
        )

    def test_extracts_overlapping_sentence_with_citation(self):
        text = "Subscriptions can be refunded within 30 days."
        answer = generate_extractive_answer(
            "When can subscriptions be refunded?",
            [_context("refund", text, 1.5)],
        )
        self.assertEqual(answer, f"{text} [refund]")

    def test_keeps_email_sentence_together(self):
        text = (
            "Customers request a refund by emailing billing@example.test "
            "with the workspace ID and invoice number."
        )
        answer = generate_extractive_answer(
            "What email is used to request a refund?",
            [_context("refund-policy", text, 1.0)],
        )
        self.assertIn(text, answer)
        self.assertIn("[refund-policy]", answer)

    def test_abstains_when_related_context_lacks_requested_detail(self):
        cases = [
            ("What is the phone number for 24/7 support?", "Support is available 24/7."),
            ("What is the base URL of the public API?", "The public API allows 100 requests."),
            ("What is the maximum number of exports that run simultaneously?",
             "Owners can run exports from Settings."),
            ("Which physical region hosts backups?", "Backups are stored in a separate region."),
            ("What is the documented response target for Severity 2 incidents?",
             "Severity 1 incidents receive a response within 15 minutes."),
        ]
        for question, text in cases:
            with self.subTest(question=question):
                self.assertEqual(
                    generate_extractive_answer(question, [_context("doc", text, 2.0)]),
                    ABSTENTION_ANSWER,
                )

    def test_answers_when_requested_detail_is_present(self):
        cases = [
            ("What is the phone number for support?", "The support phone number is +49 30 123456."),
            ("What is the base URL of the public API?", "The public API base URL is https://api.example.test/v1."),
            ("What is the maximum number of exports that run simultaneously?",
             "A maximum of 3 exports can run simultaneously."),
            ("Which physical region hosts backups?", "Backups are hosted in Frankfurt."),
            ("What is the documented response target for Severity 2 incidents?",
             "Severity 2 incidents receive a response within 2 hours."),
        ]
        for question, text in cases:
            with self.subTest(question=question):
                self.assertNotEqual(
                    generate_extractive_answer(question, [_context("doc", text, 2.0)]),
                    ABSTENTION_ANSWER,
                )

    def test_abstains_on_equally_scoped_conflicting_sources(self):
        contexts = [
            _context("old", "The maximum upload size is 25 MB.", 2.0),
            _context("new", "The maximum upload size is 100 MB.", 2.0),
        ]
        self.assertEqual(
            generate_extractive_answer("What is the maximum upload size?", contexts),
            ABSTENTION_ANSWER,
        )

    def test_requested_detail_must_be_in_selected_sentences(self):
        question = "What is the base URL of the public API?"
        contexts = [
            _context("overview", "The public API base URL requires authentication.", 2.0),
            _context("guide", "The public API base URL supports secure requests.", 2.0),
            _context("endpoint", "API endpoint: https://api.example.test/v1.", 1.0),
        ]
        answer = generate_extractive_answer(question, contexts)
        self.assertIn("https://api.example.test/v1. [endpoint]", answer)
        self.assertNotIn("[guide]", answer)
        self.assertEqual(
            generate_extractive_answer(question, contexts[:2]), ABSTENTION_ANSWER
        )
        self.assertIn(
            "https://api.example.test/v1. [endpoint]",
            generate_extractive_answer(question, contexts, max_sentences=3),
        )

    def test_numeric_corrections_remain_answerable(self):
        answer = generate_extractive_answer(
            "The API allows 500 requests per minute. Is that true?",
            [_context("api", "The API allows 600 requests per minute.", 2.0)],
        )
        self.assertIn("600 requests", answer)

    def test_unrelated_numeric_disagreement_does_not_block_an_answer(self):
        contexts = [
            _context("export", "Exports are delivered as a ZIP file.", 3.0),
            _context("old", "The maximum attachment upload size is 25 MB.", 2.0),
            _context("new", "The maximum attachment upload size is 100 MB.", 2.0),
        ]
        answer = generate_extractive_answer(
            "Is a workspace export delivered as a ZIP attachment?", contexts
        )
        self.assertIn("Exports are delivered as a ZIP file.", answer)

    def test_binds_requested_class_to_its_number(self):
        self.assertEqual(
            generate_extractive_answer(
                "What is the response target for Severity 2 incidents?",
                [_context("sev1", "Severity 1 incidents receive a response within 2 hours.", 2.0)],
            ),
            ABSTENTION_ANSWER,
        )

    def test_different_plan_values_are_qualified_not_conflicting(self):
        contexts = [
            _context("standard", "Application logs containing customer activity records are retained for 90 days on the Standard plan.", 2.0),
            _context("enterprise", "Application logs containing customer activity records are retained for 365 days on the Enterprise plan.", 2.0),
        ]
        self.assertNotEqual(
            generate_extractive_answer(
                "How long are application logs retained on Standard and Enterprise plans?", contexts
            ),
            ABSTENTION_ANSWER,
        )

    def test_date_is_not_a_phone_number(self):
        contexts = [
            _context("support", "Support is available 24/7.", 2.0),
            _context("terms", "Support terms were updated 2026-09-15.", 1.0),
        ]
        self.assertEqual(
            generate_extractive_answer("What is the support phone number?", contexts),
            ABSTENTION_ANSWER,
        )

    def test_unrelated_named_month_is_not_a_backup_region(self):
        text = "Backup checks happen in March. Backups are stored in a separate region."
        self.assertEqual(
            generate_extractive_answer(
                "Which physical region hosts backups?", [_context("backups", text, 2.0)]
            ),
            ABSTENTION_ANSWER,
        )


    def test_multi_part_question_keeps_evidence_for_each_part(self):
        contexts = [
            # The first sentence outranks the retention source globally but answers no part.
            _context("export", "The export download link opens the export download page. The "
                     "export download link expires after 24 hours.", 3.0),
            _context("retention", "Deleted workspace content can be recovered for 14 days.", 1.0),
        ]
        question = (
            "How long is the export download link valid, "
            "and how long can deleted workspace content be recovered?"
        )
        answer = generate_extractive_answer(question, contexts)
        self.assertIn("expires after 24 hours. [export]", answer)
        self.assertIn("recovered for 14 days. [retention]", answer)
        self.assertEqual(answer.count("["), 2)

    _PARAPHRASE_QUESTION = (
        "Which billing frequencies are offered, and what acknowledgment target applies to outages?"
    )
    _PARAPHRASE_CONTEXTS = (
        ("billing", ("Billing invoices list every billing contact. Paid plans can be "
                     "billed monthly or annually."), 3.0),
        ("incidents", "The on-call engineer acknowledges outages within 15 minutes.", 1.0),
    )

    def test_multi_part_matches_paraphrased_inflections(self):
        contexts = [_context(*values) for values in self._PARAPHRASE_CONTEXTS]
        answer = generate_extractive_answer(self._PARAPHRASE_QUESTION, contexts)
        self.assertIn(
            "The on-call engineer acknowledges outages within 15 minutes. [incidents]", answer
        )
        self.assertEqual(answer.count("[billing]"), 1)

    @unittest.expectedFailure
    def test_known_gap_frequency_paraphrase_needs_semantics(self):
        # "frequencies" -> "monthly or annually" has no lexical link, so the clause's best
        # overlap ties with the invoice distractor and rank picks the distractor.
        contexts = [_context(*values) for values in self._PARAPHRASE_CONTEXTS]
        answer = generate_extractive_answer(self._PARAPHRASE_QUESTION, contexts)
        self.assertIn("Paid plans can be billed monthly or annually. [billing]", answer)

    def test_part_evidence_must_support_that_part_not_just_overlap(self):
        contexts = [
            _context("export", "The export download link page shows the export download link. "
                     "The export link expires after 24 hours.", 3.0),
            _context("retention", "Deleted workspace content can be recovered for 14 days.", 1.0),
        ]
        answer = generate_extractive_answer(
            "How long is the export download link valid, and how long can deleted content be "
            "recovered?",
            contexts,
        )
        self.assertIn("expires after 24 hours. [export]", answer)
        self.assertIn("[retention]", answer)
        self.assertNotIn("shows the export download link", answer)

    def test_one_duration_cannot_answer_two_duration_parts(self):
        contexts = [
            _context("export", "The export download link expires after 24 hours.", 3.0),
            _context("retention", "Deleted workspace content can be recovered from the trash.", 1.0),
        ]
        question = (
            "How long is the export download link valid, "
            "and how long can deleted workspace content be recovered?"
        )
        self.assertEqual(generate_extractive_answer(question, contexts), ABSTENTION_ANSWER)
        self.assertNotEqual(
            generate_extractive_answer("How long is the export download link valid?", contexts),
            ABSTENTION_ANSWER,
        )

    def test_multi_part_respects_max_sentences(self):
        contexts = [
            _context("export", "The export is delivered as a ZIP file.", 2.0),
            _context("logs", "Standard application logs are retained for 90 days.", 2.0),
            _context("backups", "Daily backups are retained for 35 days.", 2.0),
        ]
        question = (
            "In what format are exports delivered, how long are Standard application logs "
            "retained, and how long are daily backups retained?"
        )
        for limit in (2, 3):
            with self.subTest(limit=limit):
                answer = generate_extractive_answer(question, contexts, max_sentences=limit)
                self.assertEqual(answer.count("["), limit)
        self.assertIn("ZIP file", generate_extractive_answer(question, contexts))
        # One sentence cannot hold both a format and a duration, so the whole-question check abstains.
        self.assertEqual(
            generate_extractive_answer(question, contexts, max_sentences=1), ABSTENTION_ANSWER
        )

    def test_single_part_question_keeps_top_ranked_sentences(self):
        text = (
            "Application logs are retained for 90 days on the Standard plan. "
            "Application logs are retained for 365 days on the Enterprise plan. "
            "Deleted workspace content can be recovered for 14 days."
        )
        answer = generate_extractive_answer(
            "How long are application logs retained on Standard and Enterprise plans?",
            [_context("retention", text, 2.0)],
        )
        self.assertEqual(
            answer,
            "Application logs are retained for 365 days on the Enterprise plan. [retention] "
            "Application logs are retained for 90 days on the Standard plan. [retention]",
        )

    def test_multi_part_question_still_abstains_on_conflicts(self):
        contexts = [
            _context("old", "The maximum upload size is 25 MB.", 2.0),
            _context("new", "The maximum upload size is 100 MB.", 2.0),
            _context("export", "The export is delivered as a ZIP file.", 1.0),
        ]
        self.assertEqual(
            generate_extractive_answer(
                "What is the maximum upload size, and what format are exports delivered in?",
                contexts,
            ),
            ABSTENTION_ANSWER,
        )


    def test_abstains_when_an_entire_clause_is_absent(self):
        contexts = [_context("export", "The export download link expires after 24 hours.", 2.0)]
        self.assertEqual(
            generate_extractive_answer(
                "How long is the export download link valid, "
                "and how long can archived invoices be retrieved?",
                contexts,
            ),
            ABSTENTION_ANSWER,
        )

    def test_parts_beyond_the_sentence_cap_are_still_validated(self):
        contexts = [
            _context("export", "The export is delivered as a ZIP file.", 2.0),
            _context("logs", "Standard application logs are retained for 90 days.", 2.0),
        ]
        question = (
            "In what format are exports delivered, how long are Standard application logs "
            "retained, and how long can archived invoices be retrieved?"
        )
        self.assertEqual(generate_extractive_answer(question, contexts), ABSTENTION_ANSWER)
        contexts.append(_context("invoices", "Archived invoices can be retrieved for 7 years.", 2.0))
        answer = generate_extractive_answer(question, contexts)
        self.assertEqual(answer.count("["), 2)
        self.assertIn("The export is delivered as a ZIP file. [export]", answer)
        self.assertIn("Standard application logs are retained for 90 days. [logs]", answer)

    def test_ambiguous_clauses_keep_single_part_answers(self):
        # Subordinate, relative and back-referencing clauses are not recognized as parts,
        # so these answers must stay exactly as the single-part extractor gives them.
        cases = [
            ("What happens to invoices, when a subscription is cancelled?",
             [("doc", "Invoices remain available after cancellation.", 2.0)],
             "Invoices remain available after cancellation. [doc]"),
            ("What role, who most admins hold, can delete a workspace?",
             [("doc", "Only owners can delete a workspace.", 2.0)],
             "Only owners can delete a workspace. [doc]"),
            ("Which plan includes SSO, and what does it cost?",
             [("sso", "The Enterprise plan includes SSO and is billed at 20 dollars per seat.",
               2.0)],
             "The Enterprise plan includes SSO and is billed at 20 dollars per seat. [sso]"),
            ("What happens to exports and where are they stored?",
             [("export", "Exports are kept in the EU region.", 2.0)],
             "Exports are kept in the EU region. [export]"),
            (("How long are logs retained, how long are backups retained, and what happens "
              "after that?"),
             [("logs", "Logs are retained for 90 days.", 2.0),
              ("backups", "Backups are retained for 35 days.", 1.9),
              ("deletion", "Expired data is permanently deleted.", 1.8)],
             "Logs are retained for 90 days. [logs] Backups are retained for 35 days. [backups]"),
        ]
        for question, sources, expected in cases:
            with self.subTest(question=question):
                contexts = [_context(*source) for source in sources]
                self.assertEqual(generate_extractive_answer(question, contexts), expected)

    def test_elliptical_follow_ups_keep_single_part_answers(self):
        cases = [
            ("Which exports failed and why?",
             [("doc", "Two exports failed because the link expired.", 2.0)]),
            ("Which logs are retained, and how long?",
             [("doc", "Audit logs are retained for 400 days.", 2.0)]),
            ("Which backups are encrypted, and how often?",
             [("doc", "Daily backups are encrypted at rest.", 2.0)]),
            ("Which data is replicated, and where?",
             [("doc", "Workspace data is replicated to a second EU region.", 2.0)]),
            ("Which plans include seats, and how many?",
             [("doc", "Business plans include 10 seats.", 2.0)]),
            ("What is the Enterprise discount, and for whom?",
             [("doc", "Nonprofits receive a 20 percent Enterprise discount.", 2.0)]),
            ("What does SSO require, and what else?",
             [("doc", "SSO requires a verified domain.", 2.0)]),
            ("Which plan is cheapest, and how so?",
             [("doc", "The Starter plan is cheapest because it has no SSO.", 2.0)]),
            ("Which plans include SSO, and how many users?",
             [("doc", "Business plans include SSO for 10 people.", 2.0)]),
            ("Which roles can see projects, and which settings?",
             [("doc", "Members can see every project.", 2.0)]),
            ("Which regions are supported, and which ones are in Europe?",
             [("regions", "Supported regions are US, EU and APAC.", 2.0),
              ("europe", "The EU region is hosted in Frankfurt.", 1.5)]),
        ]
        for question, sources in cases:
            with self.subTest(question=question):
                expected = " ".join(f"{text} [{doc}]" for doc, text, _ in sources)
                contexts = [_context(*source) for source in sources]
                self.assertEqual(generate_extractive_answer(question, contexts), expected)

    def test_inflection_matching_does_not_conflate_unrelated_words(self):
        for left, right in (("log", "logs"), ("acknowledge", "acknowledgment"),
                            ("acknowledge", "acknowledgement")):
            with self.subTest(left=left, right=right):
                self.assertTrue(_related(left, right))
        for left, right in (("product", "production"), ("depart", "department"),
                            ("export", "exporter"), ("standard", "standing")):
            with self.subTest(left=left, right=right):
                self.assertFalse(_related(left, right))
        contexts = [
            _context("catalog", "Product pages list every available plan.", 2.0),
            _context("logs", "Logs are retained for 30 days.", 1.0),
        ]
        self.assertEqual(
            generate_extractive_answer(
                "Which production regions are supported, and how long are logs retained?",
                contexts,
            ),
            ABSTENTION_ANSWER,
        )

    def test_leading_condition_is_not_a_separate_part(self):
        text = (
            "When the limit is exceeded, the service returns HTTP 429 and clients should retry "
            "with exponential backoff."
        )
        answer = generate_extractive_answer(
            "When API usage exceeds the limit, what status appears and what should the client do?",
            [_context("api", text, 2.0)],
        )
        self.assertEqual(answer, f"{text} [api]")


if __name__ == "__main__":
    unittest.main()
