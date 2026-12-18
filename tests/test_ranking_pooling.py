import torch
from torch.nn import functional as F

from p9search.science.ranking import local_contrast


def reference_contrast(score):
    x = score[:, None]
    count = 15**2 - 7**2
    mean = (F.avg_pool2d(x, 15, 1, 7) * 225 - F.avg_pool2d(x, 7, 1, 3) * 49) / count
    square = (F.avg_pool2d(x * x, 15, 1, 7) * 225 - F.avg_pool2d(x * x, 7, 1, 3) * 49) / count
    return ((x - mean) / (square - mean**2).clamp_min(0.04).sqrt())[:, 0]


def identical(a, b):
    return torch.equal(a.isnan(), b.isnan()) and torch.equal(
        torch.nan_to_num(a, nan=0.0), torch.nan_to_num(b, nan=0.0)
    )


def test_channels_last_contrast_is_bit_identical_on_cpu():
    generator = torch.Generator().manual_seed(11)
    for trial in range(16):
        shape = [(32, 140, 140), (1, 140, 140), (5, 9, 20), (3, 30, 4)][trial % 4]
        score = torch.randn(shape, generator=generator) * 10 ** (trial % 4)
        flat = score.view(-1)
        picks = torch.randint(0, flat.numel(), (3,), generator=generator)
        if trial % 2:
            flat[picks[0]] = float("nan")
            flat[picks[1]] = float("inf")
            flat[picks[2]] = -1e9
        assert identical(local_contrast(score), reference_contrast(score)), trial
