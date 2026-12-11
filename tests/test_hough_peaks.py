import torch
from torch.nn import functional as F

from p9search.science.hough import local_peaks


def reference(value):
    return value == F.max_pool2d(value[:, None], 5, 1, 2)[:, 0]


def test_split_peak_filter_matches_square_pooling_on_cpu():
    generator = torch.Generator().manual_seed(7)
    for trial in range(24):
        shape = [(32, 140, 140), (3, 1, 9), (2, 4, 1), (5, 6, 7)][trial % 4]
        value = torch.randn(shape, generator=generator)
        if trial % 3 == 0:
            value = torch.round(value * 2)  # ties between neighbours
        flat = value.view(-1)
        picks = torch.randint(0, flat.numel(), (6,), generator=generator)
        flat[picks[:2]] = float("nan")
        flat[picks[2:4]] = float("inf")
        flat[picks[4:]] = float("-inf")
        if trial % 5 == 0:
            value[0] = -1e9  # an empty map, as after masking invalid scores
        assert torch.equal(local_peaks(value), reference(value)), trial
