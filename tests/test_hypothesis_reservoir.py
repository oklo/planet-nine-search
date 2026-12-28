import unittest

import torch

from p9search.science.hypothesis_reservoir import retain_distinct, retain_distinct_streaming


class HypothesisReservoirTests(unittest.TestCase):
    def test_true_orbit_survives_higher_competing_link(self):
        # Many nearby fine-grid samples describe the stronger false orbit.
        # A plain top-K would fill with those samples and lose the real orbit.
        coordinates = torch.tensor([[i * 0.02, 0.0] for i in range(20)] + [[8.0, 0.0]])
        scores = torch.tensor([80.9 - i * 0.01 for i in range(20)] + [79.14])[:, None, None]
        ids = torch.arange(21)[:, None, None]
        values, kept = retain_distinct(scores, ids, coordinates, count=2, minimum_rms=1.5)
        self.assertEqual(kept[:, 0, 0].tolist(), [0, 20])
        self.assertAlmostEqual(float(values[1, 0, 0]), 79.14, places=4)

    def test_stream_merge_keeps_separate_pixel_hypotheses(self):
        embed = torch.tensor([[0.0, 0.0], [0.1, 0.0], [5.0, 0.0], [10.0, 0.0]])
        first = torch.tensor([[[8.0, 2.0]], [[7.0, 9.0]]])
        ids = torch.tensor([[[0, 0]], [[2, 2]]])
        old, old_ids = retain_distinct(first, ids, embed, count=3)
        new = torch.tensor([[[10.0, 3.0]], [[6.0, 5.0]]])
        new_ids = torch.tensor([[[1, 1]], [[3, 3]]])
        val, kept = retain_distinct(
            torch.cat([old, new]), torch.cat([old_ids, new_ids]), embed, count=3
        )
        self.assertEqual(kept[:, 0, 0].tolist(), [1, 2, 3])
        self.assertEqual(kept[:, 0, 1].tolist(), [2, 3, 1])

    def test_invalid_entries_never_create_hypotheses(self):
        score = torch.tensor([[[float("nan")]], [[5.0]]])
        ids = torch.tensor([[[-1]], [[0]]])
        values, kept = retain_distinct(score, ids, torch.tensor([[0.0, 0.0]]), count=3)
        self.assertEqual(kept[:, 0, 0].tolist(), [0, -1, -1])

    def test_streaming_skip_matches_full_selection(self):
        # Integer scores force ties; a small embedding scale makes suppression
        # frequent; NaN, infinities, invalid ids and empty batches are mixed in.
        for seed in range(6):
            generator = torch.Generator().manual_seed(seed)
            motions, h, w = 600, 12, 13
            embed = torch.randn(motions, 4, generator=generator) * (0.6 + seed % 3)
            best = torch.full((8, h, w), -1e9)
            ids = torch.full((8, h, w), -1, dtype=torch.long)
            fast, fast_ids = best.clone(), ids.clone()
            for start in range(0, motions, 30):
                new = torch.randint(-6, 7, (30, h, w), generator=generator).float()
                keep = torch.rand((30, h, w), generator=generator) < 0.15 + 0.3 * (seed % 2)
                new = torch.where(keep, new, torch.full_like(new, -1e9))
                noise = torch.rand((30, h, w), generator=generator)
                new[noise < 0.01] = float("nan")
                new[(noise >= 0.01) & (noise < 0.015)] = float("inf")
                new[(noise >= 0.015) & (noise < 0.02)] = float("-inf")
                new_ids = torch.arange(start, start + 30)[:, None, None].expand(-1, h, w).clone()
                new_ids[(noise >= 0.02) & (noise < 0.025)] = -1
                if start == 60:
                    new.fill_(-1e9)
                best, ids = retain_distinct(
                    torch.cat([best, new]), torch.cat([ids, new_ids]), embed
                )
                fast, fast_ids = retain_distinct_streaming(
                    torch.cat([fast, new]), torch.cat([fast_ids, new_ids]), embed
                )
                self.assertTrue(torch.equal(best, fast), (seed, start))
                self.assertTrue(torch.equal(ids, fast_ids), (seed, start))

    def test_streaming_nan_does_not_hide_a_valid_score(self):
        embed = torch.tensor([[float(i * 10), 0.0] for i in range(10)])
        old = torch.tensor([9.0, 8, 7, 6, 5, 4, 3, 2])[:, None, None]
        old_ids = torch.arange(8)[:, None, None]
        new = torch.tensor([float("nan"), 20.0])[:, None, None]
        new_ids = torch.tensor([8, 9])[:, None, None]
        values, kept = retain_distinct_streaming(
            torch.cat([old, new]), torch.cat([old_ids, new_ids]), embed
        )
        self.assertEqual(kept[:, 0, 0].tolist(), [9, 0, 1, 2, 3, 4, 5, 6])
        self.assertEqual(float(values[0, 0, 0]), 20.0)

    def test_streaming_requires_new_rows(self):
        with self.assertRaises(ValueError):
            retain_distinct_streaming(
                torch.zeros((8, 1, 1)),
                torch.zeros((8, 1, 1), dtype=torch.long),
                torch.zeros((1, 2)),
            )


if __name__ == "__main__":
    unittest.main()
