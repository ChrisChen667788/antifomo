"""Tests use a tiny deterministic stand-in for the optional local HF runtime."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

if __package__:
    from . import enterprise_stage_model as model
else:
    import enterprise_stage_model as model


class StageModelTests(unittest.TestCase):
    def test_targets_are_questions_not_earlier_facts(self):
        self.assertEqual(
            model.focus_question("货已送到，昨天签收二十件。请问发货有多少件？"),
            "发货有多少件",
        )
        self.assertEqual(
            model.focus_question("只查财务确认到账金额，别把发票加上。"),
            "财务确认到账金额",
        )
        self.assertEqual(
            model.focus_question("这批验收合格的，一共多少台？"),
            "这批验收合格的一共多少台",
        )

    def test_reference_index_and_character_matching(self):
        self.assertEqual(len(set(map(len, model.REFERENCES.values()))), 1)
        samples = [
            "银行入账了多少钱",
            "库房里还剩多少件",
            "交给承运商发运的有多少",
            "运抵目的地数量",
            "有签收回单的数量",
            "通过终验的有几台",
            "售后维修次数",
        ]
        for stage, scores in zip(
            model.STAGES, model.lexical_scores(samples), strict=True
        ):
            result = model.predict(scores)
            self.assertEqual(result["prediction"], stage)
            self.assertAlmostEqual(result["score"], 1.0)
            self.assertGreater(result["margin"], 0)

    def test_unknown_tie_and_invalid_scores(self):
        self.assertIsNone(model.predict(model.lexical_scores(["xyz"])[0])["prediction"])
        self.assertIsNone(model.predict([0.8] * len(model.INDEX))["prediction"])
        for invalid in ([float("nan")] * len(model.INDEX), [0.1]):
            with self.assertRaises(ValueError):
                model.predict(invalid)

    def test_labels_are_hidden_until_both_predictions_are_complete(self):
        events = []

        class GuardedRow(dict):
            def get(self, key, *args):
                if key == "stage":
                    events.append("label")
                return super().get(key, *args)

        def fake_encoder(questions):
            self.assertEqual(questions, ["盘点实存数量", "已出库数量"])
            # Intentionally wrong first prediction for an independent scoring check.
            return [[float(stage == "shipped") for stage, _ in model.INDEX]] * 2, {}

        predict = model.predict

        def track_prediction(scores):
            events.append("predict")
            return predict(scores)

        rows = [
            GuardedRow(id="shipped", text="盘点实存数量", stage="stock"),
            GuardedRow(id="stock", text="已出库数量", stage="shipped"),
        ]
        with (
            patch.object(model, "bge_scores", fake_encoder),
            patch.object(model, "predict", track_prediction),
        ):
            result = model.evaluate(rows)
        self.assertEqual(events, ["predict"] * 4 + ["label"] * 2)
        self.assertEqual(result["summary"]["ngram"]["hits"], 2)
        self.assertEqual(result["summary"]["bge"]["accuracy"], 0.5)
        self.assertEqual(result["summary"]["bge"]["by_stage"]["stock"]["hits"], 0)
        self.assertIsNone(result["summary"]["bge"]["by_stage"]["service"]["accuracy"])
        self.assertTrue(result["diagnostic_only"])
        self.assertNotIn("text", result["results"][0])

    def test_reject_invalid_input(self):
        entry = {"id": "1", "text": "发货有几件？"}
        for rows in (
            None,
            [],
            [entry, entry],
            [{"text": "abc"}],
            [{"id": "a", "text": " "}],
        ):
            with self.assertRaises(ValueError):
                list(model.input_questions(rows))
        with (
            patch.object(
                model, "bge_scores", return_value=([[0] * len(model.INDEX)], {})
            ),
            self.assertRaisesRegex(ValueError, "Invalid stage"),
        ):
            model.evaluate([entry])

    def test_cli_input_unchanged_and_complete_scores(self):
        with tempfile.TemporaryDirectory() as folder:
            source, output = Path(folder, "questions.json"), Path(folder, "score.json")
            payload = json.dumps(
                [{"id": "q", "text": "收货人签字确认了几台？", "stage": "signed"}]
            )
            source.write_text(payload, encoding="utf-8")
            args = ["stage", "--input", str(source), "--output", str(output)]
            with (
                patch.object(sys, "argv", args),
                patch.object(
                    model,
                    "bge_scores",
                    side_effect=lambda qs: (model.lexical_scores(qs), {}),
                ),
            ):
                model.main()
            self.assertEqual(source.read_text(encoding="utf-8"), payload)
            saved = json.loads(output.read_text(encoding="utf-8"))
            for name in ("ngram", "bge"):
                self.assertTrue(saved["results"][0][name]["hit"])
                self.assertEqual(
                    set(saved["results"][0][name]["scores"]), set(model.STAGES)
                )


if __name__ == "__main__":
    unittest.main()
