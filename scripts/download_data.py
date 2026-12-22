"""Download the Apollo 15 Metric Camera frames, SLDEM2015 tile and NASA ephemeris.

About 530 MB in total. Files already present with the right size are skipped.
"""
import argparse
import shutil
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

FRAMES = ("0395 0410 0560 0575 0845 0980 1115 1130 1415 1520 "
          "1670 1805 2045 2150 2435").split()
# Drawn at random from unused frames after the method was frozen (commit 3c74b4f).
BLIND = "1400 1940 2015 2030 2285 2300 2420 2555 2570 2690".split()
PDS = "https://pds-geosciences.wustl.edu"
IMG = "https://apollo.im-ldi.com/data/metric/AS15/png"
URLS = [
    f"{PDS}/lro/lro-l-lola-3-rdr-v1/lrolol_1xxx/data/sldem2015/tiles/jp2/"
    "sldem2015_512_00n_30n_000_045.jp2",
    f"{PDS}/lunar/urn-nasa-pds-a15photosupportdata/"
    "geometry_orbital_photographic_ephemeris/as15_metriccam_state_vectors.csv",
] + [f"{IMG}/AS15-M-{n}_MED.png" for n in FRAMES + BLIND]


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
    ap.add_argument("--out", type=Path, default=Path("data/raw"))
    out = ap.parse_args().out
    out.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(4) as ex:
        for msg in ex.map(lambda u: fetch(u, out), URLS):
            print(msg, flush=True)
