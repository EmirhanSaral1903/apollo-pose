"""Draw frames for the whole-Moon blind test (results/moon_blind_frames.json).

The rule was fixed before any of these photos was downloaded or looked at:

* Apollo 15 and 17 Metric Camera frames with a consistent position in NASA's table;
* vertical (under 5 degrees), Sun at least 5 degrees up, altitude inside the
  mission's search range;
* camera at least 3 degrees outside both map tiles used so far;
* per mission, the frames are sorted by longitude into 10 equal groups and one is
  drawn from each (seed 2026), so the test is spread around the Moon. If a photo is
  missing from the archive, the next one in the group's shuffled order is taken.
"""
import csv
import json
import random
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np

from apollo_pose import ephemeris
from apollo_pose.geometry import enu, sun_direction, to_llh
from apollo_pose.missions import MISSIONS

RAW = Path("data/raw")
USED = ((0, 30, 0, 45), (-30, 0, 135, 180))      # lat, lat, lon, lon
GROUPS, SEED = 10, 2026


def eligible(m):
    path = RAW / m.ephemeris
    with open(path, newline="", encoding="latin-1") as f:
        rows = {r["image_name"]: r for r in csv.DictReader(f)}
    for name, e in ephemeris.load(path).items():
        lat, lon, alt = (float(v) for v in to_llh(e["C"]))
        try:
            tilt = np.hypot(float(rows[name]["x_tilt"]), float(rows[name]["y_tilt"]))
        except ValueError:
            continue
        sun = np.degrees(np.arcsin(enu(lat, lon)[2] @ sun_direction(e["time"])))
        used = any(a - 3 < lat < b + 3 and w - 3 < lon < o + 3 for a, b, w, o in USED)
        if (not e["table_error"] and tilt < 5 and sun >= 5 and not used
                and m.altitudes[0] < alt < m.altitudes[1]):
            yield dict(frame=name[-4:], lat=round(lat, 2), lon=round(lon, 2),
                       sun=round(float(sun)))


def size(m, frame):
    url = (f"https://apollo.im-ldi.com/data/metric/{m.prefix}/png/"
           f"{m.prefix}-M-{frame}_MED.png")
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=60) as r:
            return int(r.headers["Content-Length"])
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


if __name__ == "__main__":
    rng, out = random.Random(SEED), []
    for k, m in MISSIONS.items():
        pool = sorted(eligible(m), key=lambda c: (c["lon"], c["frame"]))
        print(f"Apollo {k}: {len(pool)} eligible frames")
        for g in np.array_split(np.arange(len(pool)), GROUPS):
            group = [pool[i] for i in g]
            rng.shuffle(group)
            for c in group:
                n = size(m, c["frame"])
                print(f"  {c['frame']} {c['lat']:7.2f} {c['lon']:8.2f} sun {c['sun']:2d} "
                      + (f"{n / 1e6:.1f} MB" if n else "missing, next"), flush=True)
                if n:
                    out.append(dict(mission=k, **c, bytes=n))
                    break
    print(f"{len(out)} frames, {sum(c['bytes'] for c in out) / 1e6:.0f} MB")
    Path("results/moon_blind_frames.json").write_text(json.dumps(out, indent=1))
