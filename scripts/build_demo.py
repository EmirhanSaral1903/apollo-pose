"""Build docs/data.js for the 3D viewer and docs/overlay.jpg for the README."""
import base64
import json
from pathlib import Path

import cv2
import numpy as np

from apollo_pose.geometry import sun_direction
from apollo_pose.localize import load_photo
from apollo_pose.terrain import Terrain
from datetime import datetime

RAW, DOCS = Path("data/raw"), Path("docs")
MESH = (180, 270)


def jpg(img, q):
    return ("data:image/jpeg;base64,"
            + base64.b64encode(cv2.imencode(".jpg", img, [1, q])[1]).decode())


def main():
    res = [r for r in json.loads(Path("results/true_sun.json").read_text()) if r["ok"]]
    t = Terrain.load(RAW / "sldem2015_512_00n_30n_000_045.jp2")
    mid, low = t.coarser(2), t.coarser(4)
    sun = sun_direction(datetime.fromisoformat("1971-07-31T02:05:20"))
    tex = np.uint8(np.clip(low.shade(sun) * 190, 0, 255))
    tex = cv2.resize(tex, (2048, 1365), interpolation=cv2.INTER_AREA)
    h = cv2.resize(low.h, MESH[::-1], interpolation=cv2.INTER_AREA)
    frames = []
    for r in res:
        img, cam = load_photo(RAW / f"AS15-M-{r['frame']}_MED.png", 512)
        frames.append(dict(
            id=f"AS15-M-{r['frame']}", R=np.round(r["R"], 7).tolist(),
            C=np.round(r["C"], 3).tolist(), llh=np.round(r["llh"], 4).tolist(),
            f=cam.f / cam.w, sun=round(r["sun_elevation"]), tilt=r["tilt"],
            time=r["time"][:19], inliers=r["inliers"], split=r["split_m"],
            eph=float(np.linalg.norm(r["diff_enu_km"])), img=jpg(img, 78)))
    data = dict(box=[t.lat_max, t.lat_max - 30, t.lon_min, t.lon_min + 45],
                mesh=MESH, h=(h * 1000).round().astype(int).ravel().tolist(),
                texture=jpg(tex, 80), frames=frames)
    DOCS.mkdir(exist_ok=True)
    (DOCS / "data.js").write_text("window.DATA=" + json.dumps(data, separators=(",", ":")))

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
    print(len(frames), "frames,", (DOCS / "data.js").stat().st_size // 1024, "kB")


if __name__ == "__main__":
    main()
