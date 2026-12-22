"""Accuracy with known ground truth.

Photos are rendered from the full 512 ppd terrain with random albedo, exposure
gradients and film noise, then solved against the 256 ppd terrain starting from
a prior 8 km and ~1.5 degrees off (the regional search is usually within 3 km).
"""
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from apollo_pose.geometry import (Camera, enu, nadir_rotation, rotation_error_deg,
                                  to_xyz)
from apollo_pose.localize import Pose, refine
from apollo_pose.missions import MISSIONS
from apollo_pose.terrain import Terrain

DEM = "data/raw/sldem2015_512_00n_30n_000_045.jp2"


def window(ppd, lat, lon, half):
    """Terrain crop read from the cached tile without loading all of it."""
    dn = np.load(f"results/cache/{Path(DEM).stem}_{ppd}.npy", mmap_mode="r")
    t = Terrain(dn, 30.0, 0.0, ppd).crop(lat, lon, half)
    t.h = t.h.astype(np.float32) * 0.5e-3
    return t


def run(i):
    cv2.setNumThreads(3)
    rng = np.random.default_rng([15, i])
    w = 1500
    cam = Camera(w / (2 * np.tan(np.radians(MISSIONS[15].fov_deg / 2))), (w - 1) / 2, (w - 1) / 2, w, w)
    el = [20, 35, 50, 65][i % 4]
    lat, lon, alt = rng.uniform(6, 24), rng.uniform(6, 39), rng.uniform(100, 118)
    a = np.radians(el)
    sun = np.array([np.cos(a), 0, np.sin(a)]) @ enu(lat, lon)
    tip = cv2.Rodrigues(np.radians(rng.normal(0, 1, 3)))[0]
    R, C = tip @ nadir_rotation(lat, lon, rng.uniform(0, 360)), to_xyz(lat, lon, alt)
    t = window(512, lat, lon, 4.5)
    img = np.nan_to_num(t.render(cam, R, C, t.shade(sun, slope_gain=rng.uniform(.5, 3)))[0])
    for k, amp in ((5, .5), (60, .12)):          # exposure and albedo patches
        img *= cv2.resize(rng.uniform(1 - amp, 1 + amp, (k, k)), (w, w),
                          interpolation=cv2.INTER_CUBIC)
    photo = np.uint8(np.clip(140 * img + rng.normal(0, 5, img.shape), 0, 255))
    d = rng.normal(size=3)
    d *= 8.0 / np.linalg.norm(d)
    turn = cv2.Rodrigues(np.radians(rng.normal(0, 0.9, 3)))[0]
    p = refine(photo, cam, window(256, lat, lon, 9), sun,
               Pose(turn @ R, C + d @ enu(lat, lon)))
    if p is None:
        return dict(sun=el, ok=False)
    e = enu(lat, lon) @ (p.C - C) * 1000
    return dict(sun=el, ok=True, error_enu_m=e.tolist(), inliers=p.inliers,
                error_m=float(np.linalg.norm(e)), rotation_deg=rotation_error_deg(p.R, R))


def main(n=24, workers=4):
    for ppd in (256, 512):                       # decoded once, then cached
        if not Path(f"results/cache/{Path(DEM).stem}_{ppd}.npy").exists():
            Terrain.load(DEM, ppd)
    out = []
    with ProcessPoolExecutor(workers) as ex:
        for r in ex.map(run, range(n)):
            out.append(r)
            print(f"sun {r['sun']}: " + (f"{r['error_m']:6.1f} m  {r['rotation_deg']:.4f} deg  "
                  f"{r['inliers']} inliers" if r["ok"] else "FAILED"), flush=True)
    good = [o["error_m"] for o in out if o["ok"]]
    print(f"solved {len(good)}/{n}, median {np.median(good):.0f} m, worst {max(good):.0f} m")
    Path("results/synthetic.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
