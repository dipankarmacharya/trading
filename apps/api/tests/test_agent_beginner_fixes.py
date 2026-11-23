"""Regression tests for beginner UX fixes found while driving the /agent UI.

1. A previously analyzed symbol must not narrow a later "scan and analyze up
   to 3" request to that single symbol.
2. "Should I buy/sell X?" gets a clear advice boundary (never a generic menu).
3. Scanner-evidence compare answers state the bottom line once.
"""

import unittest

from app.agent.llm.intent import (
    ADVICE_BOUNDARY_MARKDOWN,
    is_advice_question,
    is_forbidden_trading_action,
    plan_from_text,
)

SCAN3 = "Scan the market in classroom mode and analyze up to 3 of the results"


class ScanIgnoresBoundSymbolTests(unittest.TestCase):
    def test_bound_symbol_not_used_as_user_symbols(self):
        (a,) = plan_from_text(SCAN3, bound_symbol="TSLA", mode="offline_fixture")
        self.assertEqual(a.name, "market_research_workflow")
        self.assertNotIn("symbols", a.params)
        self.assertEqual(a.params["max_candidates"], 3)

    def test_explicit_symbol_in_message_still_binds(self):
        (a,) = plan_from_text(
            "Scan the market and analyze AAPL", bound_symbol="TSLA", mode="offline_fixture"
        )
        self.assertEqual(a.name, "market_research_workflow")
        self.assertEqual(a.params.get("symbols"), ["AAPL"])


class AdviceQuestionTests(unittest.TestCase):
    def test_detects_advice_phrasings(self):
        for q in (
            "Should I buy TSLA?",
            "should we sell AAPL",
            "Is NVDA a good buy?",
            "Is it a good time to buy MSFT?",
            "Would you recommend buying TSLA?",
        ):
            self.assertTrue(is_advice_question(q), q)
            self.assertFalse(is_forbidden_trading_action(q), q)
        self.assertFalse(is_advice_question("Analyze TSLA"))

    def test_buy_right_now_offline_is_cannot_verify_with_boundary(self):
        (a,) = plan_from_text("Should I buy TSLA right now?", mode="offline_fixture")
        self.assertEqual(a.name, "current_unavailable")
        self.assertEqual(a.params["semantic_status"], "CANNOT_VERIFY")
        self.assertTrue(a.draft_text.startswith(ADVICE_BOUNDARY_MARKDOWN))
        self.assertIn("TSLA", a.draft_text)

    def test_buy_without_time_runs_analysis_evidence(self):
        (a,) = plan_from_text("Should I buy TSLA?", mode="offline_fixture")
        self.assertEqual((a.kind, a.name), ("playbook", "stock_analysis"))
        self.assertEqual(a.params["symbol"], "TSLA")

    def test_advice_without_symbol_explains_boundary(self):
        (a,) = plan_from_text("Should I buy something?", mode="offline_fixture")
        self.assertEqual(a.kind, "respond")
        self.assertIn(ADVICE_BOUNDARY_MARKDOWN, a.draft_text)
        self.assertNotIn("I can help with:", a.draft_text)


class CompareBottomLineOnceTests(unittest.TestCase):
    def test_single_bottom_line(self):
        from app.agent import followups

        class _Ep:
            report = {"scan": {}, "sections": []}
            clock_now = None
            report_id = "rr_x"
            episode_id = "ep_x"

        orig = followups._sections
        followups._sections = lambda ep: []
        try:
            text = followups.answer_scanner_evidence_no_rank(_Ep())
        finally:
            followups._sections = orig
        self.assertEqual(text.count("**Bottom line:**"), 1)
        self.assertEqual(
            followups.answer_compare_setups(_Ep()).count("**Bottom line:**"), 1
        )


if __name__ == "__main__":
    unittest.main()
