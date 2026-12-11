"""Reconstruct the two legacy parallax control tracks from their released field bundles."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from p9search.bundles import validate_bundle
from p9search.science.geometry import SectorGeometry, SkyFrame
from p9search.science.sector_photometry import coverage
from p9search.storage import sha256
from p9search.tasks import validate_task


def field_geometry(task_path):
    task = validate_task(json.loads(task_path.read_bytes()))
    cases = task["injections"]
    if (
        task["policy"]["prior"] is not None
        or [c["label"] for c in cases] != ["parallax control V20.0", "parallax control V21.0"]
        or len(task["sectors"]) != 3
    ):
        raise ValueError("Expected a three-visit, two-control parallax field")
    bundle = task_path.parent / (task["bundle_sha256"] + ".zip")
    if sha256(bundle) != task["bundle_sha256"]:
        raise ValueError("Field bundle digest differs")
    with TemporaryDirectory() as tmp, ZipFile(bundle) as archive:
        validate_bundle(archive, task["sectors"])
        archive.extractall(tmp)
        root = Path(tmp)
        frame = SkyFrame(root / f"s{task['reference_sector']:04d}")
        sectors = [SectorGeometry(root / f"s{s:04d}", frame) for s in task["sectors"]]
        layers = []
        for case, distance in zip(cases, (700, 1000), strict=True):
            params = case["parameters"].copy()
            if params[4] != 1 / distance:
                raise ValueError("Legacy control distance differs")
            rows = []
            for y in range(10, 140, 20):
                row = []
                for x in range(10, 140, 20):
                    params[:2] = [x, y]
                    supported = all(
                        coverage(
                            s.exact_positions(
                                params,
                                native=True,
                                kepler=True,
                                radial_velocity=case["radial_velocity"],
                            ),
                            s.cadences["native_keep"],
                        )["coverage"]
                        >= 0.95
                        for s in sectors
                    )
                    row.append("1" if supported else "0")
                rows.append("".join(row))
            layers.append(dict(distance_au=distance, rows=rows))
    return task["task_id"], dict(reference_sector=task["reference_sector"], layers=layers)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("tasks", nargs="+", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        masks = {}
        for task_id, geometry in pool.map(field_geometry, args.tasks):
            if task_id in masks:
                raise ValueError("Duplicate task")
            masks[task_id] = geometry
    args.output.write_text(json.dumps(masks, sort_keys=True, separators=(",", ":")) + "\n")
    print(f"Reconstructed both distance masks for {len(masks)} fields.")
