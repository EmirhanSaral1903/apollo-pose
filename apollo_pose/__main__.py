"""python -m apollo_pose PHOTO --time 1971-07-31T02:11:11 [--tilt 25]"""
import argparse
from datetime import datetime

import numpy as np

from .geometry import enu, sun_direction
from .localize import load_photo, localize
from .terrain import Terrain

ap = argparse.ArgumentParser(prog="apollo_pose", description=(
    "Find where the Apollo 15 Metric Camera was when it took PHOTO."))
ap.add_argument("photo")
ap.add_argument("--time", required=True, type=datetime.fromisoformat, help="UTC, ISO 8601")
ap.add_argument("--tilt", type=float, default=0, help="nominal degrees off vertical")
ap.add_argument("--dem", default="data/raw/sldem2015_512_00n_30n_000_045.jp2")
a = ap.parse_args()

photo, cam = load_photo(a.photo)
p = localize(photo, cam, Terrain.load(a.dem), sun_direction(a.time), tilt=a.tilt,
             log=lambda m: print(m, flush=True))
if p is None or p.inliers < 60:
    raise SystemExit("No reliable position found in this terrain tile.")
lat, lon, alt = p.llh
off = np.degrees(np.arccos(-p.R[2] @ enu(lat, lon)[2]))
print(f"\nlatitude  {lat:9.4f} deg\nlongitude {lon:9.4f} deg\naltitude  {alt:9.3f} km"
      f"\noff-nadir {off:9.2f} deg\nmatches   {p.inliers:4d}, rms {p.rms_px:.2f} px")
