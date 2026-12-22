"""Build docs/data15.js and docs/data17.js for the 3D viewer and docs/overlay.jpg for the README."""
import argparse
import base64
import json
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from apollo_pose import ephemeris
from apollo_pose.geometry import sun_direction
from apollo_pose.localize import load_photo
from apollo_pose.missions import MISSIONS
from apollo_pose.terrain import Terrain

RAW, DOCS = Path("data/raw"), Path("docs")
MESH = (180, 270)


def jpg(img, q):
    return ("data:image/jpeg;base64,"
            + base64.b64encode(cv2.imencode(".jpg", img, [1, q])[1]).decode())


# mission -> results files and the moment whose Sun lights the base map
SETS = {15: (("true_sun.json", "blind.json"), "1971-07-31T02:05:20"),
        17: (("apollo17.json",), "1972-12-11T21:06:58")}


def build(mission):
    m = MISSIONS[mission]
    names, light = SETS[mission]
    res = [r for name in names
           for r in json.loads((Path("results") / name).read_text()) if r["ok"]]
    res.sort(key=lambda r: r["frame"])
    orbit = ephemeris.load(RAW / m.ephemeris)
    t = Terrain.load(RAW / m.dem)
    low = t.coarser(4)
    tex = np.uint8(np.clip(low.shade(sun_direction(datetime.fromisoformat(light))) * 190, 0, 255))
    tex = cv2.resize(tex, (2048, 1365), interpolation=cv2.INTER_AREA)
    h = cv2.resize(low.h, MESH[::-1], interpolation=cv2.INTER_AREA)
    frames = []
    for r in res:
        key = f"{m.prefix}-M-{r['frame']}"
        img, cam = load_photo(RAW / f"{key}_MED.png", 512, m)
        frames.append(dict(
            id=key, R=np.round(r["R"], 7).tolist(),
            C=np.round(r["C"], 3).tolist(), llh=np.round(r["llh"], 4).tolist(),
            f=cam.f / cam.w, sun=round(r["sun_elevation"]), tilt=r["tilt"],
            time=r["time"][:19], inliers=r["inliers"],
            blind=r["frame"] in m.blind.split(),
            eph=float(np.linalg.norm(np.array(r["C"]) - orbit[key]["C"])), img=jpg(img, 78)))
    data = dict(box=[t.lat_max, t.lat_max - 30, t.lon_min, t.lon_min + 45],
                mesh=MESH, h=(h * 1000).round().astype(int).ravel().tolist(),
                texture=jpg(tex, 80), frames=frames)
    DOCS.mkdir(exist_ok=True)
    out = DOCS / f"data{mission}.js"
    out.write_text(f"(window.DATA??={{}})[{mission}]=" + json.dumps(data, separators=(",", ":")))
    print(f"Apollo {mission}: {len(frames)} frames, {out.stat().st_size // 1024} kB", flush=True)
    return res, t


def figure(res, t):
    mid = t.coarser(2)
    # README figure: photo next to the terrain rendered from the recovered pose.
    rows = []
    for name in ("0410", "1115", "1520"):
        r = next((x for x in res if x["frame"] == name), None)
        if r is None:
            continue
        img, cam = load_photo(RAW / f"AS15-M-{name}_MED.png", 480)
        R, C = np.array(r["R"]), np.array(r["C"])
        b = R[2] @ C
        hit = C + R[2] * (-b - np.sqrt(b * b - C @ C + 1737.4 ** 2))
        lat = np.degrees(np.arcsin(hit[2] / 1737.4))
        lon = np.degrees(np.arctan2(hit[1], hit[0]))
        loc = mid.crop(lat, lon, 9)
        s = sun_direction(datetime.fromisoformat(r["time"]))
        ren = np.nan_to_num(loc.render(cam, R, C, loc.shade(s))[0])
        lo, hi = np.percentile(ren[ren > 0], (1, 99.7))
        ren = np.uint8(np.clip((ren - lo * .7) / (hi - lo * .7), 0, 1) * 255)
        yy, xx = np.mgrid[:cam.h, :cam.w] // 60
        rows.append(np.hstack([img, ren, np.where((yy + xx) % 2, img, ren)]))
    cv2.imwrite(str(DOCS / "overlay.jpg"), np.vstack(rows), [1, 85])


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mission", type=int, choices=SETS, help="default: both")
    only = ap.parse_args().mission
    for k in [only] if only else SETS:
        made = build(k)
        if k == 15:
            figure(*made)
