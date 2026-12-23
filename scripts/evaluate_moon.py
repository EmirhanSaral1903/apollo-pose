"""Localize frames anywhere between 60 S and 60 N, with no hint of the region.

The answer is compared with NASA's orbit only afterwards. For each frame the
strongest *wrong* candidate is recorded too (with --all, over every candidate),
which shows how close the method came to a false match.
"""
import argparse
import json
import time
from pathlib import Path

import numpy as np

from apollo_pose import ephemeris
from apollo_pose.geometry import enu, sun_direction, to_llh
from apollo_pose.localize import MIN_MATCHES, load_photo
from apollo_pose.missions import MISSIONS
from apollo_pose.moon import GLOBAL_DEM, Moon, localize_moon
from apollo_pose.terrain import Terrain

RAW = Path("data/raw")
NEAR = 30.0                                      # km, "the right place"


def run(mission, name, moon, detail, every):
    m = MISSIONS[mission]
    eph = ephemeris.load(RAW / m.ephemeris)[f"{m.prefix}-M-{name}"]
    photo, cam = load_photo(RAW / f"{m.prefix}-M-{name}_MED.png", mission=m)
    tilt = m.tilt.get(name, 0)
    t0 = time.time()
    p, tried = localize_moon(photo, cam, moon, sun_direction(eph["time"]), detail,
                             stop=None if every else 120, tilt=tilt, altitudes=m.altitudes)
    seconds = time.time() - t0
    near = [np.linalg.norm(c.C - eph["C"]) < NEAR + 100 * bool(tilt) for c, _ in tried]
    wrong = [r.inliers for _, r in tried if r and np.linalg.norm(r.C - eph["C"]) > NEAR]
    # Decided on the global map alone; the finer tile only polishes the pose.
    won = max((r.inliers for _, r in tried if r), default=0)
    lat, lon, _ = (float(v) for v in to_llh(eph["C"]))
    out = dict(mission=mission, frame=name, tilt=tilt, seconds=seconds, ref=[lat, lon],
               ok=won >= MIN_MATCHES, inliers=won,
               rank=near.index(True) + 1 if any(near) else None, tried=len(tried),
               ncc=[round(c.score, 4) for c, _ in tried],
               candidates=[[*np.round(c.llh[:2], 3).tolist(), r.inliers if r else 0]
                           for c, r in tried],
               best_wrong_inliers=max(wrong, default=0))
    if p:
        out.update(llh=list(p.llh), C=p.C.tolist(), R=p.R.tolist(), rms_px=p.rms_px,
                   diff_enu_km=(enu(lat, lon) @ (p.C - eph["C"])).tolist())
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("frames", nargs="*", help="like 15:1130; default: all 35")
    ap.add_argument("--blind", action="store_true",
                    help="frames of results/moon_blind_frames.json, global map only")
    ap.add_argument("--all", action="store_true", help="refine every candidate")
    ap.add_argument("--out", type=Path, default=Path("results/moon.json"))
    a = ap.parse_args()
    jobs = [(int(k), v) for k, v in (f.split(":") for f in a.frames)] or [
        (k, f) for k, m in MISSIONS.items() for f in (m.frames + " " + m.blind).split()]
    if a.blind:
        jobs = [(f["mission"], f["frame"])
                for f in json.loads(Path("results/moon_blind_frames.json").read_text())
                if not a.frames or f"{f['mission']}:{f['frame']}" in a.frames]
    moon = Moon.load(RAW / GLOBAL_DEM)
    detail = {k: [] if a.blind else [Terrain.load(RAW / MISSIONS[k].dem)] for k in {k for k, _ in jobs}}
    res = []
    for k, f in jobs:
        r = run(k, f, moon, detail[k], a.all)
        res.append(r)
        d = np.linalg.norm(r["diff_enu_km"]) if "diff_enu_km" in r else float("nan")
        print(f"A{k} {f} tilt {r['tilt']:2d} {'ok    ' if r['ok'] else 'FAILED'} "
              f"inl {r['inliers']:4d} eph {d:7.1f}km rank {r['rank']} of {r['tried']} "
              f"wrong<= {r['best_wrong_inliers']:3d} {r['seconds']:.0f}s", flush=True)
        a.out.write_text(json.dumps(res, indent=1))
