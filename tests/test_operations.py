import unittest

from analytics.operations import event_plan, load_season, margin_review, purchasing


class OperationsTests(unittest.TestCase):
    def setUp(self):
        self.data = load_season()

    def test_target_and_future_sales_are_excluded(self):
        history, plan = self.data["history"], self.data["plan"]
        expected = event_plan(history, plan)
        for day in [plan["date"], "2024-08-10"]:
            history = [*history, dict(history[0], date=day, gross=999999)]
        self.assertEqual(event_plan(history, plan), expected)
        self.assertEqual(expected["model"], "weighted_history_per_guest")
        self.assertEqual(expected["holdouts"], 4)

    def test_round_after_buffer_and_preserve_unknown_stock(self):
        rows = purchasing(self.data["inventory"], 150)
        self.assertEqual([r["cases"] for r in rows], [3, 1, 0, None])

    def test_unpriced_sales_do_not_enter_margin_denominator(self):
        rows, categories = margin_review(self.data["menu"])
        wine = categories["Wine"]
        self.assertEqual(wine["net"], 410*9-82+315*10-126)
        self.assertAlmostEqual(wine["realized"], 1-(410*1.9+315*2.6)/wine["net"])
        self.assertEqual([r["action"] for r in rows if r["cost"] is None], ["Verify cost"]*2)

    def test_volume_and_margin_use_category_thresholds(self):
        rows, _ = margin_review(self.data["menu"])
        self.assertEqual([r["action"] for r in rows[:4]],
                         ["Keep / feature","Review price","Test promotion","Review listing"])
