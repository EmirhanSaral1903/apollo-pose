"""Download Metric Camera frames, the SLDEM2015 tile and NASA's ephemeris.

Apollo 15: about 530 MB. Apollo 17: about 310 MB. Files already present with
the right size are skipped. --moon fetches the 495 MB global map instead.
"""
import argparse
import json
import shutil
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from apollo_pose.missions import MISSIONS

PDS = "https://pds-geosciences.wustl.edu"
MOON = ("http://imbrium.mit.edu/DATA/SLDEM2015/GLOBAL/JP2/"
        "SLDEM2015_128_60S_60N_000_360.JP2")


def photo(m, frame):
    return (f"https://apollo.im-ldi.com/data/metric/{m.prefix}/png/"
            f"{m.prefix}-M-{frame}_MED.png")


def urls(m):
    yield (f"{PDS}/lro/lro-l-lola-3-rdr-v1/lrolol_1xxx/data/sldem2015/tiles/jp2/{m.dem}")
    yield (f"{PDS}/lunar/urn-nasa-pds-a{m.prefix[2:]}photosupportdata/"
           f"geometry_orbital_photographic_ephemeris/{m.ephemeris}")
    for n in (m.frames + " " + m.blind).split():
        yield photo(m, n)


def fetch(url, out_dir):
    dst = out_dir / url.rsplit("/", 1)[1]
    with urllib.request.urlopen(url, timeout=60) as r:
        size = int(r.headers.get("Content-Length") or 0)
        if dst.exists() and size and dst.stat().st_size == size:
            return f"skip {dst.name}"
        part = dst.with_name(dst.name + ".part")
        with open(part, "wb") as f:
            shutil.copyfileobj(r, f, 1 << 20)
    if size and part.stat().st_size != size:
        raise IOError(f"{dst.name}: incomplete download")
    part.replace(dst)
    return f"ok   {dst.name} ({dst.stat().st_size / 1e6:.1f} MB)"


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mission", type=int, choices=MISSIONS, default=15)
    ap.add_argument("--moon", action="store_true", help="global map for --moon searches")
    ap.add_argument("--out", type=Path, default=Path("data/raw"))
    ap.add_argument("--moon-blind", action="store_true",
                    help="the 20 photos of the whole-Moon blind test, 285 MB")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    todo = [MOON] if a.moon else urls(MISSIONS[a.mission])
    if a.moon_blind:
        todo = [photo(MISSIONS[f["mission"]], f["frame"])
                for f in json.loads(Path("results/moon_blind_frames.json").read_text())]
    with ThreadPoolExecutor(4) as ex:
        for msg in ex.map(lambda u: fetch(u, a.out), todo):
            print(msg, flush=True)
