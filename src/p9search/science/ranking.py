import torch
from torch.nn import functional as F


def box_mean(x, size):
    """Zero-padded size x size mean of each (motion, 1, y, x) map.

    On CPU the motions are moved into the channel dimension of a channels-last
    tensor, where PyTorch pools all channels of a pixel together. Each output
    is the same sum over the same window in the same order, so the values are
    bit-identical to plain pooling; other devices keep plain pooling.
    """
    if x.device.type != "cpu":
        return F.avg_pool2d(x, size, 1, size // 2)
    stacked = x.permute(1, 0, 2, 3).contiguous(memory_format=torch.channels_last)
    return F.avg_pool2d(stacked, size, 1, size // 2).permute(1, 0, 2, 3)


def local_contrast(score):
    """Annular contrast, not a tail probability; inner seven pixels excluded."""
    x = score[:, None]
    count = 15**2 - 7**2
    mean = (box_mean(x, 15) * 225 - box_mean(x, 7) * 49) / count
    square = (box_mean(x * x, 15) * 225 - box_mean(x * x, 7) * 49) / count
    return ((x - mean) / (square - mean**2).clamp_min(0.04).sqrt())[:, 0]
