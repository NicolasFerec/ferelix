"""Checks on synthetic inputs only. No access to a media library required."""

import importlib.util
import json
import unittest
from pathlib import Path
from unittest.mock import Mock

from app.services.segments.credits.inference import Predictor


@unittest.skipUnless(importlib.util.find_spec("numpy"), "optional AV features")
class AdaptiveTests(unittest.TestCase):
    def setUp(self):
        self.sound = [[-25.0] + [0.0] * 23 for _ in range(500)]
        self.title = [0.0] * 104
        self.title[39], self.title[41] = 0.01, 0.2

    def test_music_alone_never_triggers_a_probe(self):
        from app.services.segments.credits.adaptive import candidates

        times = list(range(0, 500, 5))
        low = [0.0] * len(times)
        self.assertEqual(candidates(times, low, low, self.sound, 0, 460), [])
        high = [0.9] * len(times)
        self.assertEqual(candidates(times, high, high, self.sound, 0, 460), [(140, 460)])

    def test_rejected_frame_or_missing_observation_splits_credits(self):
        from app.services.segments.credits.adaptive import confirmed

        t = list(range(0, 34, 2))
        high = [0.99] * len(t)
        scores = high.copy()
        scores[8] = 0.01
        self.assertEqual(confirmed(t, [self.title] * len(t), scores, high), [(0, 14), (18, 32)])
        t.pop(8)
        self.assertEqual(
            confirmed(t, [self.title] * len(t), high[:-1], high[:-1]),
            [(0, 14), (18, 32)],
        )
        self.assertFalse(confirmed(t, [[0.0] * 104] * len(t), high[:-1], high[:-1]))

    def test_probe_is_bounded_and_optional(self):
        from app.services.segments.credits.adaptive import refine_film

        t = list(range(0, 500, 5))
        worker = Mock()
        worker.scores.return_value = ([0.9] * len(t), [0.9] * len(t))
        fetch = Mock(side_effect=ValueError("no pictures"))
        parts = [(400, 500)]
        self.assertEqual(
            refine_film(parts, t, [self.title] * len(t), self.sound, 0, worker, fetch, None),
            parts,
        )
        fetch.assert_called_once_with(80, 290)
        worker.specialist.assert_not_called()

    def test_load_specialist_only_once(self):
        m = json.loads((Path(__file__).parents[2] / "app/services/segments/credits/illustrated.json").read_text())
        w = Predictor(m, "cpu")
        self.assertIs(w.specialist(), w.specialist())
        self.assertIs(w.specialist().model, m["illustrated"])
        self.assertIs(w.specialist().specialist(), w.specialist())
        self.assertEqual(len(w.specialist().scores([0, 2], [self.title] * 2)[0]), 2)

    def test_wait_for_visible_text_before_resuming(self):
        from app.services.segments.credits.adaptive import refine_film

        t = [0, 10, 20, 45, 55, 65]
        worker = Mock()
        worker.scores.return_value = ([0.9] * 6, [0.9] * 3 + [0.09, 0.99, 0.99])
        v = [self.title] * 3 + [[0.0] * 104, self.title, self.title]
        self.assertEqual(
            refine_film([(10, 20), (45, 65)], t, v, self.sound, 0, worker, None, None),
            [(10, 20), (55, 65)],
        )

    def test_trimming_a_later_scene_keeps_earlier_probe_grid(self):
        from app.services.segments.credits.adaptive import refine_film

        t = [0, 10, 200, 400, 410, 505]
        worker = Mock()
        worker.scores.return_value = ([0.9] * 6, [0.9] * 3 + [0.09, 0.99, 0.99])
        v = [self.title] * 3 + [[0.0] * 104, self.title, self.title]
        fetch = Mock(return_value=[])
        parts = refine_film([(10, 20), (400, 505)], t, v, self.sound, 0, worker, fetch, None)
        self.assertEqual(parts, [(10, 20), (410, 505)])
        fetch.assert_called_once_with(80, 290)

    def test_reuses_first_pass_scores(self):
        from app.services.segments.credits.adaptive import refine_film

        worker = Mock()
        parts = [(12, 30)]
        scores = ([0.99] * 3, [0.95] * 3)
        self.assertEqual(
            refine_film(
                parts,
                [0, 12, 30],
                [self.title] * 3,
                self.sound,
                0,
                worker,
                None,
                None,
                predictions=scores,
            ),
            parts,
        )
        worker.scores.assert_not_called()

    def test_fast_mode_does_not_change_trailing_card_sampling(self):
        from unittest.mock import patch

        from PIL import Image

        from app.services.segments.credits.analyze import scan

        model = json.loads((Path(__file__).parents[2] / "app/services/segments/credits/illustrated.json").read_text())
        image = Image.new("RGB", (384, 216))

        def combined(path, start, size, executable, accelerate, summaries):
            summaries.extend(self.sound)
            return [(t, image) for t in (0, 20, 40, 58)]

        def refine(parts, times, vectors, audio, origin, worker, fetch, vector, *, predictions):
            fetch(0, 20)
            return parts

        def tail(end, times, vectors, duration, fetch):
            fetch(end, duration)
            return end

        for fast in (True, False):
            with (
                self.subTest(fast=fast),
                patch("app.services.segments.credits.analyze.combined", side_effect=combined),
                patch("app.services.segments.credits.analyze.estimate", return_value=[(20, 40)]),
                patch("app.services.segments.credits.analyze.trailing_card", side_effect=tail),
                patch("app.services.segments.credits.adaptive.refine_film", side_effect=refine),
                patch("app.services.segments.credits.analyze.keyframes") as decode,
            ):
                scan(Path("sample"), 60, True, model, None, fast_illustrated=fast)
                self.assertEqual(
                    [c.kwargs["references_only"] for c in decode.call_args_list],
                    [False, fast],
                )

    def test_long_roll_survives_a_distant_logo_without_bridging_the_scene(self):
        from app.services.segments.credits.windows import guard

        times = [0, 10, 30, 50, 180, 300, 312]
        rows = [self.title] * len(times)
        self.assertEqual(
            guard([(10, 30), (50, 180), (300, 312)], times, rows, 312, True),
            [(50, 180), (300, 312)],
        )

    def test_short_visual_dip_needs_continuous_sound(self):
        from app.services.segments.credits.adaptive import confirmed

        t = list(range(0, 38, 2))
        rows = [self.title.copy() for _ in t]
        for row in rows:
            row[72] = -25
        scores = [0.98] * len(t)
        scores[8:11] = [0.32, 0.29, 0.44]
        self.assertEqual(confirmed(t, rows, scores, scores), [(0, 36)])
        rows[9][72] = -65
        self.assertEqual(confirmed(t, rows, scores, scores), [(0, 14), (22, 36)])

    def test_dark_illustrated_lettering_requires_sound_and_visual_support(self):
        from app.services.segments.credits.adaptive import confirmed

        t = list(range(0, 40, 2))
        rows = [[0.0] * 104 for _ in t]
        for row in rows:
            row[48], row[60], row[62], row[72] = 0.001, 0.09, 0.04, -25
        scores = [0.62] * len(t)
        self.assertEqual(confirmed(t, rows, scores, scores), [(0, 38)])
        rows[9][72] = -70
        self.assertEqual(confirmed(t, rows, scores, scores), [])
        rows[9][72] = -25
        for row in rows:
            row[48] = 0
        self.assertEqual(confirmed(t, rows, scores, scores), [])

    def test_drawn_cards_never_bridge_a_missing_frame_or_unlettered_scene(self):
        from app.services.segments.credits.adaptive import confirmed

        times = list(range(0, 50, 2))
        rows = [self.title.copy() for _ in times]
        for row in rows:
            row[60], row[62], row[72] = 0.09, 0.04, -25
        scores = [0.99] * len(times)
        scores[9:16] = [0.15] * 7
        self.assertEqual(confirmed(times, rows, scores, scores), [(0, 48)])
        rows[12][60] = 0
        self.assertEqual(confirmed(times, rows, scores, scores), [(0, 16), (32, 48)])
        for observations in (times, rows, scores):
            observations.pop(12)
        self.assertEqual(confirmed(times, rows, scores, scores), [(0, 16), (32, 48)])
