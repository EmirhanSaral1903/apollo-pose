"""Find the camera pose of one photo: regional search, then render-and-match."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import cv2
import numpy as np
from scipy.fft import fft2, ifft2, next_fast_len
from scipy.optimize import least_squares

from .geometry import (MOON_R, Camera, enu, nadir_rotation, to_llh,
                       to_xyz, undistort_map)
from .missions import MISSIONS

MIN_MATCHES = 60           # below this a result is reported as unreliable


@dataclass
class Pose:
    R: np.ndarray
    C: np.ndarray
    score: float = 0.0
    inliers: int = 0
    rms_px: float = float("nan")
    sigma_m: np.ndarray = None              # east, north, up formal 1-sigma
    X: np.ndarray = field(default=None, repr=False)
    uv: np.ndarray = field(default=None, repr=False)

    @property
    def llh(self):
        return tuple(float(v) for v in to_llh(self.C))


def load_photo(path, width=2024, mission=MISSIONS[15]):
    """Undistorted greyscale photo and its pinhole camera."""
    img = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    if img is None:
        raise FileNotFoundError(path)
    h, w = img.shape
    f = w / (2 * np.tan(np.radians(mission.fov_deg / 2)))
    cam = Camera(f, (w - 1) / 2, (h - 1) / 2, w, h)
    img = cv2.remap(img, *undistort_map(cam, mission.focal_mm, mission.radial), cv2.INTER_LINEAR)
    small = cam.scaled(width)
    return cv2.resize(img, (small.w, small.h), interpolation=cv2.INTER_AREA), small


def normalize(img, sigma):
    """Local contrast normalisation: removes albedo and film shading trends."""
    img = np.nan_to_num(img.astype(np.float32))
    d = img - cv2.GaussianBlur(img, (0, 0), sigma)
    s = np.sqrt(cv2.GaussianBlur(d * d, (0, 0), sigma))
    return np.clip(d / (s + 0.15 * s.mean() + 1e-6), -4, 4)


# --- stage 1: no position prior -------------------------------------------

def tilt_rotations(tilt):
    """Camera <- level-camera rotations for a tilt of unknown direction."""
    if not tilt:
        return [np.eye(3)]
    a = np.radians(tilt)
    return [cv2.Rodrigues(np.array(v, float) * a)[0]
            for v in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0))]


class Conic:
    """Lambert conformal conic grid over a tile: shapes kept, scale within ~1%."""

    def __init__(self, t, km):
        self.lo, self.hi = (float(t.lat(r)) for r in (t.h.shape[0] - 1, 0))
        self.w, self.e = (float(t.lon(c)) for c in (0, t.h.shape[1] - 1))
        f1, f2 = np.radians([self.lo + (self.hi - self.lo) * k for k in (1 / 6, 5 / 6)])
        g = lambda f: np.tan(np.pi / 4 + f / 2)
        self.n = np.log(np.cos(f1) / np.cos(f2)) / np.log(g(f2) / g(f1))
        self.F = MOON_R * np.cos(f1) * g(f1) ** self.n / self.n
        self.lon0 = (self.w + self.e) / 2
        lat = np.concatenate([np.linspace(self.lo, self.hi, 50)] * 2)
        lon = np.repeat([self.w, self.lon0], 50)
        x, y = self.forward(lat, lon)
        self.x0, self.y0, self.km = x.min(), y.min(), km
        self.shape = (int(np.ptp(y) / km) + 1, int(-2 * x.min() / km) + 1)

    def forward(self, lat, lon):             # x east, y south, km
        rho = self.F / np.tan(np.pi / 4 + np.radians(lat) / 2) ** self.n
        th = self.n * np.radians(lon - self.lon0)
        return rho * np.sin(th), rho * np.cos(th)

    def latlon(self, row, col):
        x, y = self.x0 + np.asarray(col) * self.km, self.y0 + np.asarray(row) * self.km
        sg = np.sign(self.n)
        rho = sg * np.hypot(x, y)
        lat = np.degrees(2 * np.arctan((self.F / rho) ** (1 / self.n)) - np.pi / 2)
        return lat, self.lon0 + np.degrees(np.arctan2(sg * x, sg * y)) / self.n

    def convergence(self, lon):
        """Heading of the grid's 'up' direction, degrees east of north."""
        return self.n * (lon - self.lon0)


class Templates:
    """The photo projected onto the ground for every heading, altitude and tilt."""

    def __init__(self, photo, cam, km, altitudes, tilt, step):
        # `step` is in degrees of heading and, equally, percent of altitude.
        n = int(np.ceil(np.log(altitudes[1] / altitudes[0]) / np.log(1 + step / 100))) + 1
        alts = np.geomspace(*altitudes, n)
        self.km, self.tilt, self.w, self.f = km, tilt, cam.w, cam.f
        # The photo at map resolution, so templates are cheap to resample.
        red = max(int(0.5 * km * cam.f / alts.mean()), 1)
        self.c = cam.scaled(cam.w // red)
        ph = cv2.resize(photo, (self.c.w, self.c.h), interpolation=cv2.INTER_AREA)
        self.photo = cv2.GaussianBlur(ph.astype(np.float32), (0, 0), 0.8)
        self.jobs = [(alt, hd, Rt) for Rt in tilt_rotations(tilt)
                     for alt in alts for hd in np.arange(0, 360, step)]

    def make(self, alt, heading, Rt):
        """Unit-variance template of size 2h+1, scaled so correlation = NCC."""
        km, c = self.km, self.c
        ax = Rt[2]                               # boresight in the level camera
        cz = MOON_R + alt                        # Moon centre is straight below
        t = ax[2] * cz - np.sqrt((ax[2] * cz) ** 2 - cz ** 2 + MOON_R ** 2)
        off = t * ax[:2]                         # boresight ground point
        half = int(0.46 * self.w / self.f * alt / km * (0.85 if self.tilt else 1))
        v = np.arange(-half, half + 1) * km
        x, y = np.meshgrid(v, v)
        a = np.radians(heading)
        X = np.cos(a) * x + np.sin(a) * y + off[0]
        Y = -np.sin(a) * x + np.cos(a) * y + off[1]
        Z = cz - np.sqrt(MOON_R ** 2 - X ** 2 - Y ** 2)
        q = np.stack([X, Y, Z], -1) @ Rt.T
        tpl = cv2.remap(self.photo,
                        (c.f * q[..., 0] / q[..., 2] + c.cx).astype(np.float32),
                        (c.f * q[..., 1] / q[..., 2] + c.cy).astype(np.float32),
                        cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        disc = x ** 2 + y ** 2 <= (half * km) ** 2
        tpl = normalize(tpl, 3 / km) * disc
        tpl -= tpl.sum() / disc.sum() * disc
        return tpl / (np.linalg.norm(tpl) * np.sqrt(disc.sum()) + 1e-9)

    def pair(self, pair, size):
        """One or two templates as the real and imaginary part of an image.

        They are centred on the origin and wrap around the corners, and
        corr(base, t1 + i t2) = corr(base, t1) - i corr(base, t2).
        """
        buf = np.zeros(size, np.complex64)
        for k, job in enumerate(pair):
            tpl = self.make(*job).astype(np.complex64) * (1j if k else 1)
            h = tpl.shape[0] // 2
            buf[:h + 1, :h + 1] += tpl[h:, h:]
            buf[:h + 1, -h:] += tpl[h:, :h]
            buf[-h:, :h + 1] += tpl[:h, h:]
            buf[-h:, -h:] += tpl[:h, :h]
        return buf


def base_image(terrain, grid, sun, lit_only=False):
    """Shaded, contrast-normalised terrain on a conic grid, zero outside."""
    rows, cols = grid.shape
    lat, lon = grid.latlon(*np.mgrid[:rows, :cols])
    shade = terrain.shade(sun, shadows=False)
    cells = grid.km / (np.radians(1 / terrain.ppd) * MOON_R)
    if cells > 1.5:                              # avoid aliasing on coarse grids
        shade = cv2.GaussianBlur(shade, (0, 0), 0.4 * cells)
    shade = terrain.sample(shade, lat, lon)
    inside = np.isfinite(shade)
    base = normalize(np.where(inside, shade, np.nanmean(shade)), 3 / grid.km)
    if lit_only:                                 # nothing is visible at night
        inside &= to_xyz(lat, lon) @ sun > 0
    base *= inside
    return base / max(base[inside].std(), 1e-6) if inside.any() else None


def best_places(found, keep):
    """Turn (score, lat, lon, grid heading offset, alt, heading, Rt) into poses."""
    found = sorted(found, key=lambda t: -t[0])
    out, hits = [], []
    for v, la, lo, conv, alt, hd, Rt in found:
        ground = to_xyz(la, lo)
        if any(np.linalg.norm(ground - g) < 15 for g in hits):
            continue
        hits.append(ground)
        R = Rt @ nadir_rotation(la, lo, hd + conv)
        b = -(R[2] @ ground)                     # back along the boresight
        t = -b + np.sqrt(b * b + (MOON_R + alt) ** 2 - MOON_R ** 2)
        out.append(Pose(R, ground - t * R[2], score=v))
        if len(out) == keep:
            break
    return out


def search_region(photo, cam, terrain, sun, tilt=0, km=0.6, altitudes=(98, 121),
                  step=1.5, keep=8, threads=8):
    """Search a whole terrain tile for the photo by brute-force correlation.

    Position, heading and altitude are unknown; `tilt` is the camera's nominal
    angle off vertical in degrees, in an unknown direction. Every heading and
    altitude gives a ground-projected template that is correlated with the shaded
    terrain in one FFT (two templates share a complex transform).
    """
    grid = Conic(terrain, km)
    rows, cols = grid.shape
    base = base_image(terrain, grid, sun)
    size = [next_fast_len(v) for v in base.shape]
    base_f = fft2(base.astype(np.complex64), size)
    tpl = Templates(photo, cam, km, altitudes, tilt, step)

    def correlate(pair):
        f = fft2(tpl.pair(pair, size), overwrite_x=True)
        np.conj(f, out=f)
        f *= base_f
        ncc = ifft2(f, overwrite_x=True)[:rows, :cols]
        out = []
        for k, job in enumerate(pair):
            v = ncc.imag if k else ncc.real
            r, q = divmod(int((v.argmin if k else v.argmax)()), cols)
            la, lo = (float(z) for z in grid.latlon(r, q))
            out.append((abs(float(v[r, q])), la, lo, grid.convergence(lo), *job))
        return out

    with ThreadPoolExecutor(threads) as ex:
        found = [f for fs in ex.map(correlate, zip(tpl.jobs[::2], tpl.jobs[1::2])) for f in fs]
    return best_places(found, keep)


# --- stage 2: render, match, solve ----------------------------------------

def match(photo_n, render_n, valid, patch, reach, grid, min_ncc):
    """NCC of rendered patches in the photo. Returns render px, photo px, score."""
    h, w = photo_n.shape
    m = patch // 2
    a, b, s = [], [], []
    # One patch per grid cell, centred on its most distinctive terrain feature.
    inside = cv2.erode(valid.astype(np.uint8), np.ones((patch, patch), np.uint8),
                       borderType=cv2.BORDER_CONSTANT, borderValue=0)
    corner = cv2.cornerMinEigenVal(cv2.GaussianBlur(render_n, (0, 0), 1.5), 9)
    corner = np.where(inside > 0, corner, -1)
    ys = np.linspace(0, h, grid + 1).astype(int)
    xs = np.linspace(0, w, grid + 1).astype(int)
    for r0, r1 in zip(ys, ys[1:]):
        for c0, c1 in zip(xs, xs[1:]):
            y, x = np.unravel_index(corner[r0:r1, c0:c1].argmax(), (r1 - r0, c1 - c0))
            y, x = int(y + r0), int(x + c0)
            if corner[y, x] <= 0:
                continue
            tpl = render_n[y - m:y + m + 1, x - m:x + m + 1]
            if tpl.std() < 0.2:
                continue
            x0, y0 = max(x - m - reach, 0), max(y - m - reach, 0)
            win = photo_n[y0:y + m + reach + 1, x0:x + m + reach + 1]
            ncc = cv2.matchTemplate(win, tpl, cv2.TM_CCOEFF_NORMED)
            _, v, _, (c, r) = cv2.minMaxLoc(ncc)
            if v < min_ncc or not (0 < r < ncc.shape[0] - 1 and 0 < c < ncc.shape[1] - 1):
                continue
            dx = _peak(ncc[r, c - 1], v, ncc[r, c + 1])
            dy = _peak(ncc[r - 1, c], v, ncc[r + 1, c])
            a.append((x, y))
            b.append((x0 + c + m + dx, y0 + r + m + dy))
            s.append(v)
    return np.array(a, int).reshape(-1, 2), np.array(b, float).reshape(-1, 2), np.array(s)


def _peak(l, c, r):
    d = l - 2 * c + r
    return 0.0 if d >= 0 else float(np.clip(0.5 * (l - r) / d, -.5, .5))


def solve(cam, X, uv, R, C, thresh):
    """RANSAC PnP then robust least squares. None when unsupported."""
    if len(X) < 12:
        return None
    X0 = X.mean(0)                              # keeps float conditioning sane
    cv2.setRNGSeed(0)
    ok, rv, tv, inl = cv2.solvePnPRansac(
        X - X0, uv, cam.K, None, iterationsCount=2000,
        reprojectionError=thresh, confidence=0.9999, flags=cv2.SOLVEPNP_SQPNP)
    if not ok or inl is None or len(inl) < 12:
        return None
    inl = inl.ravel()
    R0 = cv2.Rodrigues(rv)[0]
    C0 = X0 - R0.T @ tv.ravel()

    def unpack(p):
        return cv2.Rodrigues(p[:3] / 100)[0] @ R0, C0 + p[3:]

    for _ in range(3):
        res = least_squares(
            lambda p: (cam.project(X[inl], *unpack(p)) - uv[inl]).ravel(),
            np.zeros(6), loss="soft_l1", f_scale=thresh / 3, x_scale="jac")
        R1, C1 = unpack(res.x)
        e = np.linalg.norm(cam.project(X, R1, C1) - uv, axis=1)
        new = np.flatnonzero(e < thresh)
        if len(new) < 12:
            return None
        if len(new) == len(inl) and (new == inl).all():
            break
        inl = new
    r = cam.project(X[inl], R1, C1) - uv[inl]
    var = (r ** 2).sum() / (r.size - 6)
    try:
        cov = np.linalg.inv(res.jac.T @ res.jac)[3:, 3:] * var
        la, lo, _ = to_llh(C1)
        E = enu(la, lo)
        sigma = np.sqrt(np.diag(E @ cov @ E.T)) * 1000
    except np.linalg.LinAlgError:
        sigma = np.full(3, np.nan)
    return Pose(R1, C1, inliers=len(inl), rms_px=float(np.sqrt((r ** 2).sum(1).mean())),
                sigma_m=sigma, X=X[inl], uv=uv[inl])


# width, patch, search reach, grid, NCC threshold, RANSAC px
LEVELS = [(500, 41, 45, 16, 0.42, 5.0),
          (500, 41, 15, 20, 0.50, 2.5),
          (1000, 61, 15, 24, 0.50, 2.5),
          (1000, 61, 8, 30, 0.55, 1.5)]


def refine(photo, cam, terrain, sun, pose, levels=LEVELS, log=None):
    """Iteratively render from the current pose, match, and re-solve."""
    axis = pose.R[2]                            # centre on what the camera sees
    b = axis @ pose.C
    hit = pose.C + axis * (-b - np.sqrt(max(b * b - pose.C @ pose.C + MOON_R ** 2, 0)))
    hla, hlo, _ = to_llh(hit)
    local = terrain.crop(float(hla), float(hlo), 7.0)
    if min(local.h.shape) < 200:
        return None
    shade = local.shade(sun)
    for width, patch, reach, grid, min_ncc, thresh in levels:
        c = cam.scaled(width)
        ph = cv2.resize(photo, (c.w, c.h), interpolation=cv2.INTER_AREA)
        img, lat, lon, h = local.render(c, pose.R, pose.C, shade)
        valid = np.isfinite(img)
        ph_n, im_n = normalize(ph, patch / 2), normalize(img, patch / 2)
        a, uv, s = match(ph_n, im_n, valid, patch, reach, grid, min_ncc)
        if len(a) == 0:
            return None
        i = a[:, 1], a[:, 0]
        new = solve(c, to_xyz(lat[i], lon[i], h[i]), uv, pose.R, pose.C, thresh)
        if log:
            log(f"  {width}px: {len(a)} matches, "
                f"{new.inliers if new else 0} inliers"
                + (f", rms {new.rms_px:.2f}px, alt {new.llh[2]:.2f} km" if new else ""))
        if new is None:
            return None
        new.score = float(np.mean(s))
        pose = new
    return pose


def localize(photo, cam, terrain, sun, log=None, **kw):
    """Pose from a photo and its capture time only, within a terrain tile."""
    best = None
    k = max(int(terrain.ppd // 64), 1)
    for cand in search_region(photo, cam, terrain.coarser(k), sun, **kw):
        if log:
            la, lo, h = cand.llh
            log(f"candidate {la:.2f}N {lo:.2f}E ncc={cand.score:.3f}")
        p = refine(photo, cam, terrain, sun, cand, log=log)
        if p and (best is None or p.inliers > best.inliers):
            best = p
            if p.inliers > 120:
                break
    return best
