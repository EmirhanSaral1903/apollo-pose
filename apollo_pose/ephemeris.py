"""NASA's 1970s photographic ephemeris, used as reference only.

The tables were OCR'd from microfilm and contain wrong digits. Every row gives
the position twice (x/y/z, and nadir point plus radius); when the two disagree,
the one that fits the orbit through the neighbouring frames is used.
"""
import csv
from datetime import datetime

import numpy as np

from .geometry import MOON_R, to_xyz


def load(path):
    out = {}
    with open(path, newline="", encoding="latin-1") as f:
        for r in csv.DictReader(f):
            try:
                xyz = np.array([float(r[f"selenographic_{a}"]) for a in "xyz"])
                lon, lat = map(float, r["nadir_point"].strip("()").split(","))
                nadir = to_xyz(lat, lon, float(r["spacecraft_radius"]) - MOON_R)
                # The altimeter often gave nothing (0) or physically impossible
                # ranges; judge it by the altitude printed in the same row.
                slant = float(r["laser_slant_range"] or 0)
                if not 0.95 < slant / float(r["spacecraft_altitude"]) < 1.5:
                    slant = float("nan")
                out[r["image_name"]] = dict(
                    time=datetime.fromisoformat(r["utc_time_str"]), C=xyz,
                    alternatives=(xyz, nadir),
                    table_error=bool(np.linalg.norm(xyz - nadir) > 0.5),
                    sigma=np.array([float(r[f"sigma_{a}"] or "nan") for a in "xyz"]),
                    heading=float(r["heading"]), slant=slant)
            except ValueError:
                continue            # incomplete row
    good = sorted((e["time"], tuple(e["C"])) for e in out.values() if not e["table_error"])
    t = np.array([(g[0] - datetime(1970, 1, 1)).total_seconds() for g in good])
    P = np.array([g[1] for g in good])
    for e in out.values():
        if e["table_error"]:
            expected = _orbit(t, P, (e["time"] - datetime(1970, 1, 1)).total_seconds())
            xyz, nadir = e.pop("alternatives")
            e["C"] = nadir if expected is None else min(
                (xyz, nadir), key=lambda c: np.linalg.norm(c - expected))
        else:
            e.pop("alternatives")
    return out


def _orbit(t, P, when, reach=120.0):
    """Position at `when` from a quadratic through frames within `reach` seconds."""
    i = np.flatnonzero(np.abs(t - when) < reach)
    if len(i) < 4 or not (t[i[0]] < when < t[i[-1]]):
        return None
    s = (t[i] - when) / reach
    return np.polynomial.polynomial.polyfit(s, P[i], 2)[0]
