"""Localize every downloaded frame and compare with independent references.

Checks per frame:
  ephemeris  distance to NASA's 1971 orbit solution (itself good to ~2 km)
  laser      photo-derived range to the ground minus the Apollo laser altimeter
  split      distance between poses solved from two disjoint halves of the matches
"""
import argparse
import json
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from apollo_pose import ephemeris
from apollo_pose.geometry import Camera, enu, sun_direction, to_llh
from apollo_pose.localize import MIN_MATCHES, load_photo, localize, solve
from apollo_pose.missions import MISSIONS
from apollo_pose.terrain import Terrain

RAW = Path("data/raw")
FIXED_SUN = (315.0, 45.0)                        # usual map hillshade


def boresight_range(terrain, pose):
    one = Camera(1.0, 0, 0, 1, 1)
    _, la, lo, h = terrain.render(one, pose.R, pose.C, terrain.h)
    return float(np.linalg.norm(terrain.points(la, lo, h)[0, 0] - pose.C))


def run(job):
    mission, name, sun_mode = job
    m = MISSIONS[mission]
    cv2.setNumThreads(3)
    eph = ephemeris.load(RAW / m.ephemeris)[f"{m.prefix}-M-{name}"]
    terrain = Terrain.load(RAW / m.dem)
    photo, cam = load_photo(RAW / f"{m.prefix}-M-{name}_MED.png", mission=m)
    true_sun = sun_direction(eph["time"])
    sun = true_sun
    if sun_mode == "fixed":
        az, el = np.radians(FIXED_SUN)
        sun = np.array([np.sin(az) * np.cos(el), np.cos(az) * np.cos(el),
                        np.sin(el)]) @ enu(15, 22.5)
    t0 = time.time()
    p = localize(photo, cam, terrain, sun, tilt=m.tilt.get(name, 0),
                 altitudes=m.altitudes)
    lat, lon, alt = (float(v) for v in to_llh(eph["C"]))
    out = dict(frame=name, sun=sun_mode, table_error=eph["table_error"], tilt=m.tilt.get(name, 0), seconds=time.time() - t0,
               time=eph["time"].isoformat(), ref=[lat, lon, alt],
               sun_elevation=float(np.degrees(np.arcsin(enu(lat, lon)[2] @ true_sun))),
               ok=False)
    if p is None or p.inliers < MIN_MATCHES:
        out["inliers"] = p.inliers if p else 0
        return out
    la, lo, h = p.llh
    diff = enu(la, lo) @ (p.C - eph["C"])
    c = cam.scaled(1000)
    cell = (p.uv // 80).astype(int).sum(1) % 2    # checkerboard halves
    half = [solve(c, p.X[cell == k], p.uv[cell == k], p.R, p.C, 1.5) for k in (0, 1)]
    split = (float(np.linalg.norm(half[0].C - half[1].C) * 1000)
             if all(half) else None)
    rng = boresight_range(terrain, p)
    out.update(ok=True, llh=[la, lo, h], R=p.R.tolist(), C=p.C.tolist(),
               inliers=p.inliers, rms_px=p.rms_px, sigma_m=p.sigma_m.tolist(),
               diff_enu_km=diff.tolist(), split_m=split, range_km=rng,
               laser_minus=None if np.isnan(eph["slant"]) else rng - eph["slant"])
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("frames", nargs="*", help="default: the development frames")
    ap.add_argument("--mission", type=int, choices=MISSIONS, default=15)
    ap.add_argument("--blind", action="store_true", help="use the blind-test frames")
    ap.add_argument("--sun", choices=["true", "fixed"], default="true")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    m = MISSIONS[a.mission]
    frames = a.frames or (m.blind if a.blind else m.frames).split()
    res = []
    with ProcessPoolExecutor(a.workers) as ex:
        for r in ex.map(run, [(a.mission, f, a.sun) for f in frames]):
            res.append(r)
            if r["ok"]:
                d = np.linalg.norm(r["diff_enu_km"])
                las = "  n/a" if r["laser_minus"] is None else f"{r['laser_minus'] * 1000:+5.0f}"
                print(f"{r['frame']} sun {r['sun_elevation']:4.0f} tilt {r['tilt']:2d} "
                      f"inl {r['inliers']:4d} rms {r['rms_px']:.2f}px eph {d:5.2f}km "
                      f"laser {las}m split {r['split_m'] or -1:4.0f}m {r['seconds']:.0f}s",
                      flush=True)
            else:
                print(f"{r['frame']} sun {r['sun_elevation']:4.0f} tilt {r['tilt']:2d} "
                      f"FAILED ({r['inliers']} inliers) {r['seconds']:.0f}s", flush=True)
    out = a.out or Path(f"results/{a.sun}_sun.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1))
