"""Build the 3D viewer's data (docs/data15.js, data17.js, datamoon.js) and docs/overlay.jpg."""
import argparse
import base64
import json
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from apollo_pose import ephemeris
from apollo_pose.geometry import MOON_R, enu, sun_direction
from apollo_pose.localize import load_photo
from apollo_pose.missions import MISSIONS
from apollo_pose.moon import GLOBAL_DEM, Moon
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


def build_moon():
    """Globe texture and, per frame, every candidate of the whole-Moon search."""
    res = [dict(r, new=new) for name, new in (("moon_blind.json", True), ("moon.json", False))
           for r in json.loads((Path("results") / name).read_text())]
    # Frames with a close-up view already have their photo in data15.js or data17.js.
    close = {(k, r["frame"]) for k, (names, _) in SETS.items() for name in names
             for r in json.loads((Path("results") / name).read_text()) if r["ok"]}
    dn = Moon.load(RAW / GLOBAL_DEM).levels[64]
    h = cv2.resize(np.asarray(dn, np.float32) * 0.5e-3, (5760, 1920), interpolation=cv2.INTER_AREA)
    t = Terrain(h, 60.0, -180.0, 16)
    # Lit from the local west everywhere, so relief shows at every longitude.
    lat = np.radians(t.lat(np.arange(1920)))[:, None]
    cell = np.radians(1 / 16) * MOON_R
    gx = cv2.Sobel(h, cv2.CV_32F, 1, 0, scale=1 / 8) / (cell * np.maximum(np.cos(lat), .5))
    gy = cv2.Sobel(h, cv2.CV_32F, 0, 1, scale=1 / 8) / cell
    img = 128 + 20 * np.clip(h, -6, 8) / 3 + 420 * np.clip(gx * .8 + gy * .5, -.3, .3)
    tex = cv2.resize(np.uint8(np.clip(img, 0, 255)), (4096, 1365), interpolation=cv2.INTER_AREA)
    frames = []
    for r in res:
        m = MISSIONS[r["mission"]]
        key = f"{m.prefix}-M-{r['frame']}"
        when = ephemeris.load(RAW / m.ephemeris)[key]["time"]
        n = [c[2] for c in r["candidates"]]
        sun = sun_direction(when)
        f = dict(id=key, sunv=np.round(sun, 5).tolist(), ok=r["ok"], new=r["new"],
                 win=int(np.argmax(n)) if r["ok"] else -1, cands=r["candidates"],
                 ref=np.round(r["ref"], 2).tolist(), inliers=max(n))
        if (r["mission"], r["frame"]) not in close:
            photo, cam = load_photo(RAW / f"{key}_MED.png", 512, m)
            f.update(img=jpg(photo, 72), f=cam.f / cam.w, tilt=r["tilt"],
                     time=when.isoformat()[:19], blind=True,
                     sun=round(float(np.degrees(np.arcsin(enu(*r["ref"])[2] @ sun)))))
        if r["ok"]:
            f.update(R=np.round(r["R"], 7).tolist(), C=np.round(r["C"], 3).tolist(),
                     llh=np.round(r["llh"], 4).tolist(),
                     eph=float(np.linalg.norm(r["diff_enu_km"])))
        frames.append(f)
    out = DOCS / "datamoon.js"
    out.write_text("(window.DATA??={}).moon=" + json.dumps(
        dict(texture=jpg(tex, 72), frames=frames), separators=(",", ":")))
    print(f"Moon: {len(frames)} frames, {out.stat().st_size // 1024} kB", flush=True)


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
    ap.add_argument("--moon", action="store_true", help="only the whole-Moon view")
    a = ap.parse_args()
    if a.moon:
        build_moon()
        raise SystemExit
    only = a.mission
    for k in [only] if only else SETS:
        made = build(k)
        if k == 15:
            figure(*made)
    if not only and (Path("results") / "moon.json").exists():
        build_moon()
