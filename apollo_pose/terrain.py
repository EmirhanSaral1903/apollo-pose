"""Elevation tile, Sun-dependent shading and perspective rendering."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .geometry import MOON_R, enu, to_xyz


SLOPE_GAIN = 1.5


def read_full(path, threads=8):
    """Decode a tiled JPEG2000 raster in parallel (a minute or so, once).

    The file's built-in reduced resolutions are not used: they are centred on
    every other pixel, which would shift the terrain by half a pixel (~42 m).
    """
    import rasterio
    with rasterio.open(path) as src:
        out = np.empty(src.shape, src.dtypes[0])
        blocks = [w for _, w in src.block_windows(1)]

    def work(part):
        with rasterio.open(path) as src:
            for w in part:
                out[w.toslices()] = src.read(1, window=w)

    with ThreadPoolExecutor(threads) as ex:
        list(ex.map(work, [blocks[i::threads] for i in range(threads)]))
    return out


def area_mean(dn, k):
    r, c = dn.shape[0] // k, dn.shape[1] // k
    out = np.empty((r, c), np.int16)
    for i in range(0, r, 256):                   # in strips, to limit memory
        s = dn[i * k:(i + 256) * k, :c * k]
        out[i:i + 256] = np.rint(s.reshape(-1, k, c, k).mean((1, 3), dtype=np.float32))
    return out


@dataclass
class Terrain:
    """Height (km) on a regular lat/lon grid; row 0 is the northern edge."""
    h: np.ndarray
    lat_max: float
    lon_min: float
    ppd: float

    @classmethod
    def load(cls, jp2, ppd=256, cache=Path("results/cache")):
        """Read an SLDEM2015 512 ppd tile, resampled to `ppd` and cached."""
        jp2 = Path(jp2)
        part = jp2.stem.split("_")           # sldem2015_512_00n_30n_000_045
        lat_max = float(part[3][:-1]) * (1 if part[3][-1] == "n" else -1)
        npy = Path(cache) / f"{jp2.stem}_{ppd}.npy"
        if not npy.exists():
            npy.parent.mkdir(parents=True, exist_ok=True)
            full = npy.with_name(f"{jp2.stem}_{part[1]}.npy")
            if not full.exists():
                np.save(full, read_full(jp2))
            if full != npy:
                np.save(npy, area_mean(np.load(full), int(part[1]) // ppd))
        # 1 DN = 0.5 m
        return cls(np.load(npy).astype(np.float32) * 0.5e-3, lat_max,
                   float(part[4]), ppd)

    def coarser(self, k):
        r, c = self.h.shape
        h = cv2.resize(self.h, (c // k, r // k), interpolation=cv2.INTER_AREA)
        return Terrain(h, self.lat_max, self.lon_min, self.ppd / k)

    def crop(self, lat, lon, half_lat):
        """Window of +-half_lat degrees (wider in longitude) around a point."""
        half_lon = half_lat / np.cos(np.radians(lat))
        r0, r1 = (int((self.lat_max - lat + s * half_lat) * self.ppd) for s in (-1, 1))
        c0, c1 = (int((lon - self.lon_min + s * half_lon) * self.ppd) for s in (-1, 1))
        r0, c0 = max(r0, 0), max(c0, 0)
        return Terrain(self.h[r0:r1, c0:c1], self.lat_max - r0 / self.ppd,
                       self.lon_min + c0 / self.ppd, self.ppd)

    def lat(self, row):
        return self.lat_max - (np.asarray(row) + .5) / self.ppd

    def lon(self, col):
        return self.lon_min + (np.asarray(col) + .5) / self.ppd

    def rowcol(self, lat, lon):
        return ((self.lat_max - lat) * self.ppd - .5,
                (lon - self.lon_min) * self.ppd - .5)

    def sample(self, grid, lat, lon):
        """Bilinear lookup; NaN outside the tile."""
        lon = self.lon_min + (lon - self.lon_min) % 360
        r, c = self.rowcol(lat, lon)
        return cv2.remap(grid, c.astype(np.float32), r.astype(np.float32),
                         cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT,
                         borderValue=float("nan"))

    def shade(self, sun, shadows=True, slope_gain=SLOPE_GAIN):
        """Brightness under Sun direction `sun`: Lommel-Seeliger + Lambert mix.

        Emission is taken as vertical, which is adequate for matching. Steep
        slopes expose fresh, bright material; `slope_gain` models that, since it
        is what remains visible once a high Sun has washed out the shading.
        """
        rows, cols = self.h.shape
        lat = np.radians(self.lat(np.arange(rows)))[:, None]
        lon = np.radians(self.lon(np.arange(cols)))[None, :]
        cell = np.radians(1 / self.ppd) * MOON_R
        gx = cv2.Sobel(self.h, cv2.CV_32F, 1, 0, scale=1 / 8) / (cell * np.cos(lat))
        gy = -cv2.Sobel(self.h, cv2.CV_32F, 0, 1, scale=1 / 8) / cell
        cl, sl, co, so = np.cos(lat), np.sin(lat), np.cos(lon), np.sin(lon)
        se = (-so * sun[0] + co * sun[1]) + 0 * lat
        sn = -sl * (co * sun[0] + so * sun[1]) + cl * sun[2]
        su = cl * (co * sun[0] + so * sun[1]) + sl * sun[2]
        norm = np.sqrt(1 + gx ** 2 + gy ** 2)
        mu0 = np.clip((su - gx * se - gy * sn) / norm, 0, None)
        img = (0.6 * 2 * mu0 / (mu0 + 1 / norm) + 0.4 * mu0).astype(np.float32)
        img *= 1 + slope_gain * np.minimum(np.sqrt(norm ** 2 - 1), 0.7)
        if shadows:
            img[self._shadow(sun)] = 0
        return img

    def _shadow(self, sun):
        """Cast shadows by marching towards the Sun, one direction per tile."""
        rows, cols = self.h.shape
        lat0, lon0 = float(self.lat(rows / 2)), float(self.lon(cols / 2))
        e, n, u = enu(lat0, lon0) @ sun
        horiz = np.hypot(e, n)
        tan_el = u / horiz
        cell = np.radians(1 / self.ppd) * MOON_R
        # Relief above ~5 km over the neighbourhood is not expected.
        reach = min(5.0 / max(tan_el, 0.05), 40.0)
        out = np.zeros_like(self.h, bool)
        dx, dy = e / horiz / np.cos(np.radians(lat0)), -n / horiz
        step = 1.0
        while step * cell < reach:
            m = np.float32([[1, 0, dx * step], [0, 1, dy * step]])
            far = cv2.warpAffine(self.h, m, (cols, rows),
                                 flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                                 borderMode=cv2.BORDER_REPLICATE)
            d = step * cell
            out |= far - d * d / (2 * MOON_R) > self.h + d * tan_el
            step *= 1.15 if step > 6 else 1.0
            step += 1.0 if step <= 6 else 0.0
        return out

    def render(self, cam, R, C, shade):
        """Perspective view. Returns (image, lat, lon, height); NaN = no terrain."""
        d = cam.rays(R)
        b = d @ C
        cc = float(C @ C)
        h = np.zeros(b.shape, np.float32)
        for i in range(12):              # ray / terrain fixed-point iteration
            disc = b * b - cc + (MOON_R + h.astype(float)) ** 2
            t = -b - np.sqrt(np.where(disc > 0, disc, np.nan))
            p = C + t[..., None] * d
            r = np.linalg.norm(p, axis=-1)
            lat = np.degrees(np.arcsin(p[..., 2] / r))
            lon = np.degrees(np.arctan2(p[..., 1], p[..., 0]))
            new = self.sample(self.h, lat, lon)
            delta = np.nanmax(np.abs(new - h)) if np.isfinite(new).any() else 0
            h = np.where(np.isfinite(new), new, 0).astype(np.float32)
            if delta < 0.005:
                break
        img = self.sample(shade, lat, lon)
        h = np.where(np.isfinite(img), h, np.nan)
        return img, lat, lon, h

    def points(self, lat, lon, h):
        return to_xyz(lat, lon, h)
