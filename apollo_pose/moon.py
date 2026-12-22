"""Search the whole Moon between 60 S and 60 N on a GPU (needs PyTorch)."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from scipy.fft import next_fast_len

from .geometry import to_xyz
from .localize import Conic, Templates, base_image, best_places, refine
from .terrain import Terrain, area_mean, read_full

GLOBAL_DEM = "SLDEM2015_128_60S_60N_000_360.JP2"
LON_MIN = -180.0          # western edge of the raster, whatever its name says
# Grid spacing (km) and heading/altitude step (degrees/percent). Chosen on the
# Apollo 15 development frames: the fast grid ranks every vertical one first or
# second on the whole Moon, but loses some tilted ones.
FAST, FINE = dict(km=1.2, step=3), dict(km=0.6, step=1.5)
MARGIN = 3.0              # degrees of overlap between tiles, about half a photo


class Moon:
    """Global terrain: int16 half-metres, row 0 at 60 N, wrapping in longitude."""
    lat_max = 60.0

    def __init__(self, dn, ppd=128, lon_min=LON_MIN, coarse=None):
        self.lon_min, self.ppd = lon_min, ppd
        self.levels = {ppd: dn, ppd // 2: area_mean(dn, 2) if coarse is None else coarse}

    @classmethod
    def load(cls, jp2, cache=Path("results/cache")):
        """Decode once (about 1.8 GB of cache), then memory-map."""
        jp2 = Path(jp2)
        fine, coarse = (Path(cache) / f"{jp2.stem}_{p}.npy" for p in (128, 64))
        if not fine.exists():
            fine.parent.mkdir(parents=True, exist_ok=True)
            np.save(fine, read_full(jp2))
        if not coarse.exists():
            np.save(coarse, area_mean(np.load(fine, mmap_mode="r"), 2))
        return cls(np.load(fine, mmap_mode="r"), coarse=np.load(coarse, mmap_mode="r"))

    def window(self, lat0, lat1, lon0, lon1, ppd=None):
        """Terrain for a lat/lon box; lon0..lon1 may cross the raster's edge."""
        ppd = ppd or self.ppd
        dn = self.levels[ppd]
        r0 = max(round((self.lat_max - lat1) * ppd), 0)
        r1 = min(round((self.lat_max - lat0) * ppd), dn.shape[0])
        c0, c1 = (round((lon - self.lon_min) * ppd) for lon in (lon0, lon1))
        w = dn.shape[1]
        a, n = c0 % w, c1 - c0
        part = dn[r0:r1, a:a + n]
        if part.shape[1] < n:
            part = np.hstack([part, dn[r0:r1, :n - part.shape[1]]])
        return Terrain(part.astype(np.float32) * 0.5e-3, self.lat_max - r0 / ppd,
                       self.lon_min + c0 / ppd, ppd)

    def crop(self, lat, lon, half_lat):
        half_lon = half_lat / np.cos(np.radians(lat))
        return self.window(lat - half_lat, lat + half_lat, lon - half_lon, lon + half_lon)

    def tiles(self, sun):
        """Overlapping 30 x 45 degree search tiles that have some daylight."""
        for lat in (-60, -30, 0, 30):
            lo, hi = max(lat - MARGIN, -60), min(lat + 30 + MARGIN, 60)
            dx = MARGIN / np.cos(np.radians(max(abs(lo), abs(hi))))
            for lon in range(-180, 180, 45):
                w, e = lon - dx, lon + 45 + dx
                la, ln = np.meshgrid(np.linspace(lo, hi, 9), np.linspace(w, e, 13))
                if (to_xyz(la, ln) @ sun).max() > 0:
                    yield self.window(lo, hi, w, e, self.ppd // 2)


def search_tiles(photo, cam, tiles, sun, tilt=0, km=0.6, altitudes=(98, 121),
                 step=1.5, keep=30, batch=4, device=None):
    """`search_region` over many tiles at once: same templates, same scores.

    All tiles are padded to one FFT size, so each template is transformed once.
    """
    import torch
    device = device or ("cuda" if torch.cuda.is_available() else "cpu")

    def prepare(t):
        g = Conic(t, km)
        return g, base_image(t, g, sun, lit_only=True)

    with ThreadPoolExecutor(6) as ex:
        ready = [(g, b) for g, b in ex.map(prepare, tiles) if b is not None]
    grids = [g for g, _ in ready]
    size = [next_fast_len(max(g.shape[k] for g in grids)) for k in (0, 1)]
    base_f = [torch.fft.fft2(torch.from_numpy(b.astype(np.complex64)).to(device), s=size)
              for _, b in ready]
    del ready
    tpl = Templates(photo, cam, km, altitudes, tilt, step)
    pairs = list(zip(tpl.jobs[::2], tpl.jobs[1::2]))
    val, idx = [], []                            # [batch][tile, real/imag, pair]
    with ThreadPoolExecutor(8) as ex, torch.inference_mode():
        for i in range(0, len(pairs), 8 * batch):    # bounds the queued buffers
            part = pairs[i:i + 8 * batch]
            todo = [ex.submit(tpl.pair, p, size) for p in part]
            for j in range(0, len(todo), batch):
                buf = np.stack([t.result() for t in todo[j:j + batch]])
                f = torch.fft.fft2(torch.from_numpy(buf).to(device)).conj()
                peak = []
                for g, b in zip(grids, base_f):
                    ncc = torch.fft.ifft2(f * b)[:, :g.shape[0], :g.shape[1]]
                    peak += [ncc.real.flatten(1).max(1), (-ncc.imag).flatten(1).max(1)]
                shape = len(grids), 2, len(buf)
                val.append(torch.stack([p.values for p in peak]).reshape(shape))
                idx.append(torch.stack([p.indices for p in peak]).reshape(shape))
        val = torch.cat(val, 2).cpu().numpy()
        idx = torch.cat(idx, 2).cpu().numpy()
    found = []
    for t, g in enumerate(grids):
        r, c = np.divmod(idx[t], g.shape[1])
        la, lo = g.latlon(r, c)
        conv = g.convergence(lo)
        found += [(float(val[t, k, p]), float(la[k, p]), float(lo[k, p]),
                   float(conv[k, p]), *pairs[p][k])
                  for k in (0, 1) for p in range(len(pairs))]
    return best_places(found, keep)


def localize_moon(photo, cam, moon, sun, detail=(), stop=120, log=None, **kw):
    """Pose from a photo and its capture time, anywhere from 60 S to 60 N.

    Returns the best pose and, for diagnosis, every (candidate, refined pose)
    tried. `detail` holds finer tiles; one is used to polish the final pose where
    it covers it, but never to decide which candidate wins. `stop=None` tries
    every candidate.
    """
    grid = FINE if kw.get("tilt") else FAST
    cands = search_tiles(photo, cam, moon.tiles(sun), sun, **{**grid, **kw})
    tried, best = [], None
    with ThreadPoolExecutor(4) as ex:
        for i in range(0, len(cands), 4):
            part = cands[i:i + 4]
            for cand, p in zip(part, ex.map(lambda c: refine(photo, cam, moon, sun, c), part)):
                tried.append((cand, p))
                if log:
                    la, lo, _ = cand.llh
                    log(f"candidate {la:6.2f} {lo:7.2f} ncc {cand.score:.3f} "
                        f"inliers {p.inliers if p else 0}")
                if p and (best is None or p.inliers > best.inliers):
                    best = p
            if stop and best and best.inliers > stop:
                break
    for t in detail if best else ():
        p = refine(photo, cam, t, sun, best)
        if p and p.inliers >= best.inliers:
            best = p
    return best, tried
