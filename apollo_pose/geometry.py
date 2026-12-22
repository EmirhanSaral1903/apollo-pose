"""Camera model, lunar coordinates and Sun direction.

World frame: Moon-fixed, km, z = north pole, x = lat 0 / lon 0.
Camera frame: x right, y down, z forward (OpenCV convention).
`R` maps world -> camera and `C` is the camera centre in the world frame.
"""
from dataclasses import dataclass
from datetime import datetime

import cv2
import numpy as np

MOON_R = 1737.4            # km, SLDEM2015 reference sphere
FOCAL_MM = 76.054          # Apollo 15 Metric Camera instrument kernel
# Radial distortion (mm^-2, mm^-4, mm^-6), Apollo 15 Metric addendum kernel.
RADIAL = (-0.13361854e-5, 0.52261757e-9, -0.50728336e-13)


def to_xyz(lat, lon, h=0.0):
    """Degrees and height above the sphere (km) -> Moon-fixed km."""
    lat, lon = np.radians(lat), np.radians(lon)
    r = MOON_R + np.asarray(h, float)
    return np.stack([r * np.cos(lat) * np.cos(lon),
                     r * np.cos(lat) * np.sin(lon),
                     r * np.sin(lat)], axis=-1)


def to_llh(p):
    p = np.asarray(p, float)
    r = np.linalg.norm(p, axis=-1)
    return (np.degrees(np.arcsin(p[..., 2] / r)),
            np.degrees(np.arctan2(p[..., 1], p[..., 0])), r - MOON_R)


def enu(lat, lon):
    """Rows are the local east, north and up unit vectors."""
    la, lo = np.radians(lat), np.radians(lon)
    return np.array([
        [-np.sin(lo), np.cos(lo), 0],
        [-np.sin(la) * np.cos(lo), -np.sin(la) * np.sin(lo), np.cos(la)],
        [np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)]])


def nadir_rotation(lat, lon, heading):
    """Straight-down camera whose image 'up' points to `heading` (deg, E of N)."""
    e, n, u = enu(lat, lon)
    a = np.radians(heading)
    up = np.cos(a) * n + np.sin(a) * e
    return np.stack([np.cross(up, u), -up, -u])


@dataclass
class Camera:
    f: float
    cx: float
    cy: float
    w: int
    h: int

    @property
    def K(self):
        return np.array([[self.f, 0, self.cx], [0, self.f, self.cy], [0, 0, 1.]])

    def scaled(self, w):
        s = w / self.w
        return Camera(self.f * s, (self.cx + .5) * s - .5,
                      (self.cy + .5) * s - .5, w, round(self.h * s))

    def rays(self, R):
        """Unit viewing direction of every pixel in the world frame (h, w, 3)."""
        x, y = np.meshgrid((np.arange(self.w) - self.cx) / self.f,
                           (np.arange(self.h) - self.cy) / self.f)
        d = np.stack([x, y, np.ones_like(x)], -1) @ R
        return d / np.linalg.norm(d, axis=-1, keepdims=True)

    def project(self, X, R, C):
        q = (np.asarray(X) - C) @ R.T
        return np.stack([self.f * q[..., 0] / q[..., 2] + self.cx,
                         self.f * q[..., 1] / q[..., 2] + self.cy], -1)


def undistort_map(cam):
    """cv2.remap maps producing an ideal pinhole image from the film image."""
    mm = FOCAL_MM / cam.f
    x, y = np.meshgrid((np.arange(cam.w) - cam.cx) * mm,
                       (np.arange(cam.h) - cam.cy) * mm)
    xd, yd = x.copy(), y.copy()
    for _ in range(4):           # invert ideal = film * (1 + k1 r2 + ...)
        r2 = xd ** 2 + yd ** 2
        g = 1 + r2 * (RADIAL[0] + r2 * (RADIAL[1] + r2 * RADIAL[2]))
        xd, yd = x / g, y / g
    return ((xd / mm + cam.cx).astype(np.float32),
            (yd / mm + cam.cy).astype(np.float32))


def rotation_error_deg(Ra, Rb):
    return float(np.degrees(np.linalg.norm(cv2.Rodrigues(Ra @ Rb.T)[0])))


def sun_direction(when: datetime):
    """Unit vector towards the Sun in the Moon-fixed frame.

    Low-precision solar position plus the IAU lunar rotation model with its
    main libration terms; good to a few hundredths of a degree.
    """
    d = (when - datetime(2000, 1, 1, 12)).total_seconds() / 86400
    rad = np.radians
    g = rad(357.529 + 0.98560028 * d)
    lam = rad(280.459 + 0.98564736 * d + 1.915 * np.sin(g) + 0.020 * np.sin(2 * g))
    eps = rad(23.439 - 0.00000036 * d)
    # Geocentric Sun; the Moon's own offset shifts this by at most 0.15 deg.
    s = np.array([np.cos(lam), np.cos(eps) * np.sin(lam), np.sin(eps) * np.sin(lam)])

    e1, e2, e3 = (rad(125.045 - 0.0529921 * d), rad(250.089 - 0.1059842 * d),
                  rad(260.008 + 13.0120009 * d))
    e4, e5, e6 = (rad(176.625 + 13.3407154 * d), rad(357.529 + 0.9856003 * d),
                  rad(311.589 + 26.4057084 * d))
    ra = rad(269.9949 - 3.8787 * np.sin(e1) - 0.1204 * np.sin(e2)
             + 0.0700 * np.sin(e3) - 0.0172 * np.sin(e4))
    de = rad(66.5392 + 1.5419 * np.cos(e1) + 0.0239 * np.cos(e2)
             - 0.0278 * np.cos(e3) + 0.0068 * np.cos(e4))
    w = rad(38.3213 + 13.17635815 * d - 1.4e-12 * d * d + 3.5610 * np.sin(e1)
            + 0.1208 * np.sin(e2) - 0.0642 * np.sin(e3) + 0.0158 * np.sin(e4)
            + 0.0252 * np.sin(e5) - 0.0066 * np.sin(e6))

    def rz(a):
        return np.array([[np.cos(a), np.sin(a), 0], [-np.sin(a), np.cos(a), 0], [0, 0, 1]])

    def rx(a):
        return np.array([[1, 0, 0], [0, np.cos(a), np.sin(a)], [0, -np.sin(a), np.cos(a)]])

    return rz(w) @ rx(np.pi / 2 - de) @ rz(np.pi / 2 + ra) @ s
