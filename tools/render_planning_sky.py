"""Render the atlas planning layer from its FITS map (requires astropy-healpix and Pillow)."""

from pathlib import Path

import astropy.units as u
import numpy as np
from astropy.io import fits
from astropy_healpix import HEALPix
from PIL import Image

SITE = Path(__file__).resolve().parents[1] / "coordinator/coordination"
STEM = "planning-sky-20261201"
SCALE = 0.06  # Percent per square degree, shared with the atlas legend.
RAMPS = {
    "": np.array([[252, 251, 253], [158, 154, 200], [63, 0, 125]]),
    "-dark": np.array([[23, 22, 23], [98, 95, 132], [227, 191, 227]]),
}


def half_mass_cells(mass):
    order = np.argsort(-mass, kind="stable")
    count = np.searchsorted(np.cumsum(mass[order]), 0.5) + 1
    selected = np.zeros(len(mass), dtype=bool)
    selected[order[:count]] = True
    return selected


def render():
    grid = HEALPix(nside=16, order="ring")
    area = grid.pixel_area.to_value(u.deg**2)
    with fits.open(SITE / f"{STEM}.fits", checksum=True) as hdus:
        hdu = hdus[1]
        if (hdu.header["ORDERING"], hdu.header["COORDSYS"], hdu.header["PROBTYPE"]) != (
            "RING",
            "C",
            "per pixel",
        ):
            raise ValueError("Expected equatorial RING pixel probabilities")
        native = HEALPix(nside=hdu.header["NSIDE"], order="ring")
        parents = grid.lonlat_to_healpix(*native.healpix_to_lonlat(np.arange(native.npix)))
        for column in ("BB_PROB", "MIX_PROB"):
            mass = np.bincount(parents, weights=hdu.data[column], minlength=grid.npix)
            np.testing.assert_allclose(mass.sum(), 1.0, atol=1e-12, rtol=0)
            if not np.all(np.isfinite(mass) & (mass >= 0)):
                raise ValueError(f"Invalid probability in {column}")
            core = half_mass_cells(mass)
            print(f"{column} 50% region: {core.sum()} cells, {core.sum() * area:,.1f} deg²")
            if column == "MIX_PROB":
                mixed_density = 100 * mass / area
    if mixed_density.max() > SCALE:
        raise ValueError("Map exceeds the published color scale")

    # Invert the atlas Mollweide projection at twice its SVG viewBox resolution.
    width, height = 2000, 1000
    x = (np.arange(width) + 0.5) / width * 2 - 1
    images = {suffix: np.zeros((height, width, 4), np.uint8) for suffix in RAMPS}
    for first in range(0, height, 40):
        rows = slice(first, min(first + 40, height))
        y = 1 - 2 * (np.arange(rows.start, rows.stop)[:, None] + 0.5) / height
        theta = np.arcsin(y)
        longitude = x * np.pi / np.cos(theta)
        valid = np.abs(longitude) <= np.pi
        ra = (np.pi - longitude[valid]) * u.rad
        latitude = np.arcsin((2 * theta + np.sin(2 * theta)) / np.pi)
        dec = np.broadcast_to(latitude, valid.shape)[valid] * u.rad
        density = grid.interpolate_bilinear_lonlat(ra, dec, mixed_density)
        for suffix, ramp in RAMPS.items():
            rgba = images[suffix]
            rgb = np.column_stack([np.interp(density, [0, SCALE / 2, SCALE], c) for c in ramp.T])
            rgba[rows, :, :3][valid] = np.rint(rgb).astype(np.uint8)
            rgba[rows, :, 3][valid] = 255
    for suffix, rgba in images.items():
        Image.fromarray(rgba).save(SITE / f"{STEM}{suffix}.png", optimize=True)


if __name__ == "__main__":
    render()
