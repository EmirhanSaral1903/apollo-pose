"""NASA's 1971 photographic ephemeris, used as reference only."""
import csv
from datetime import datetime

import numpy as np

from .geometry import MOON_R, to_xyz


def load(path):
    out = {}
    with open(path, newline="", encoding="latin-1") as f:
        for r in csv.DictReader(f):
            try:
                C = np.array([float(r[f"selenographic_{a}"]) for a in "xyz"])
                lon, lat = map(float, r["nadir_point"].strip("()").split(","))
                nadir = to_xyz(lat, lon, float(r["spacecraft_radius"]) - MOON_R)
                # The table was OCR'd from microfilm: distrust x/y/z when they
                # contradict the nadir point printed on the same page.
                bad = np.linalg.norm(C - nadir) > 0.5
                # The altimeter often gave nothing (0) or physically impossible
                # ranges; judge it by the altitude printed in the same row.
                slant = float(r["laser_slant_range"] or 0)
                if not 0.95 < slant / float(r["spacecraft_altitude"]) < 1.5:
                    slant = float("nan")
                out[r["image_name"]] = dict(
                    time=datetime.fromisoformat(r["utc_time_str"]),
                    C=nadir if bad else C, table_error=bool(bad),
                    sigma=np.array([float(r[f"sigma_{a}"] or "nan") for a in "xyz"]),
                    heading=float(r["heading"]),
                    slant=slant)
            except ValueError:
                continue            # incomplete row
    return out
