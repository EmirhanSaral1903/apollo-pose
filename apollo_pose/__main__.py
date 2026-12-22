"""python -m apollo_pose PHOTO --time 1971-07-31T02:11:11 [--tilt 25] [--mission 17]"""
import argparse
from datetime import datetime

import numpy as np

from .geometry import enu, sun_direction
from .localize import MIN_MATCHES, load_photo, localize
from .missions import MISSIONS
from .terrain import Terrain

ap = argparse.ArgumentParser(prog="apollo_pose", description=(
    "Find where an Apollo Metric Camera was when it took PHOTO."))
ap.add_argument("photo")
ap.add_argument("--time", required=True, type=datetime.fromisoformat, help="UTC, ISO 8601")
ap.add_argument("--tilt", type=float, default=0, help="nominal degrees off vertical")
ap.add_argument("--mission", type=int, choices=MISSIONS, default=15)
ap.add_argument("--dem", help="SLDEM2015 512 ppd tile to search")
a = ap.parse_args()

m = MISSIONS[a.mission]
photo, cam = load_photo(a.photo, mission=m)
p = localize(photo, cam, Terrain.load(a.dem or f"data/raw/{m.dem}"), sun_direction(a.time), tilt=a.tilt, altitudes=m.altitudes,
             log=lambda m: print(m, flush=True))
if p is None or p.inliers < MIN_MATCHES:
    raise SystemExit("No reliable position found in this terrain tile.")
lat, lon, alt = p.llh
off = np.degrees(np.arccos(-p.R[2] @ enu(lat, lon)[2]))
print(f"\nlatitude  {lat:9.4f} deg\nlongitude {lon:9.4f} deg\naltitude  {alt:9.3f} km"
      f"\noff-nadir {off:9.2f} deg\nmatches   {p.inliers:4d}, rms {p.rms_px:.2f} px")
