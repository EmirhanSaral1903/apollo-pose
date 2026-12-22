"""Tests on synthetic terrain; none of them needs the downloaded data."""
from datetime import datetime

import cv2
import numpy as np
import pytest

from apollo_pose import ephemeris
from apollo_pose.geometry import (Camera, enu, nadir_rotation, rotation_error_deg,
                                  sun_direction, to_llh, to_xyz)
from apollo_pose.localize import Conic, Pose, localize, refine, solve
from apollo_pose.terrain import Terrain, area_mean

CAM = Camera(665.0, 499.5, 499.5, 1000, 1000)


@pytest.fixture(scope="module")
def terrain():
    """Cratered 16 x 16 degree tile at 64 pixels per degree."""
    rng = np.random.default_rng(1)
    n, ppd = 1024, 64
    h = cv2.resize(rng.normal(size=(40, 40)), (n, n), interpolation=cv2.INTER_CUBIC) * .25
    yy, xx = np.mgrid[:n, :n]
    for r in rng.pareto(1.8, 2500) * 2 + 2:
        r = min(r, 45)
        cy, cx = rng.uniform(0, n, 2)
        k = int(2 * r) + 1
        s = np.s_[max(int(cy) - k, 0):int(cy) + k, max(int(cx) - k, 0):int(cx) + k]
        d = np.hypot(yy[s] - cy, xx[s] - cx) / r
        h[s] += r * .06 * np.where(d < 1, d ** 2 - .8, .2 * np.exp(-((d - 1) / .3) ** 2))
    return Terrain(h.astype(np.float32), 16.0, 0.0, ppd)


def photo_of(terrain, R, C, sun, seed=0):
    """Photo with noise, uneven exposure and albedo the solver knows nothing of."""
    rng = np.random.default_rng(seed)
    img = np.nan_to_num(terrain.render(CAM, R, C, terrain.shade(sun, slope_gain=.7))[0])
    tone = cv2.resize(rng.uniform(.6, 1.4, (6, 6)), (1000, 1000), interpolation=cv2.INTER_CUBIC)
    return np.clip(150 * img * tone + rng.normal(0, 6, img.shape), 0, 255).astype(np.uint8)


def sun_at(lat, lon, az, el):
    az, el = np.radians([az, el])
    return np.array([np.sin(az) * np.cos(el), np.cos(az) * np.cos(el), np.sin(el)]) @ enu(lat, lon)


def test_coordinates_round_trip():
    lat, lon, h = to_llh(to_xyz(25.8, 8.7, 102.5))
    assert (lat, lon, h) == pytest.approx((25.8, 8.7, 102.5))


def test_nadir_camera_looks_down_with_heading_up():
    R = nadir_rotation(10, 20, 90)
    assert np.linalg.det(R) == pytest.approx(1)
    C = to_xyz(10, 20, 100)
    assert CAM.project(to_xyz(10, 20), R, C) == pytest.approx([499.5, 499.5])
    assert CAM.project(to_xyz(10, 20.5), R, C)[1] < 499      # east is up


@pytest.mark.parametrize("when, lat, lon, elevation", [
    # Centre coordinates and Sun elevations from the Apollo Image Archive.
    ("1971-07-31T02:11:11", 25.77, 8.80, 18), ("1971-07-31T13:57:48", 24.42, 17.60, 32),
    ("1971-08-01T11:33:52", 19.95, 28.22, 52), ("1971-08-04T12:29:36", 15.95, 12.96, 71)])
def test_sun_matches_archive(when, lat, lon, elevation):
    s = sun_direction(datetime.fromisoformat(when))
    assert np.degrees(np.arcsin(enu(lat, lon)[2] @ s)) == pytest.approx(elevation, abs=1.1)


def test_render_agrees_with_projection(terrain):
    R, C = nadir_rotation(8, 8, 30), to_xyz(8, 8, 105)
    _, lat, lon, h = terrain.render(CAM, R, C, terrain.h)
    px = np.array([[200, 300], [500, 500], [800, 650]])
    i = px[:, 1], px[:, 0]
    assert CAM.project(to_xyz(lat[i], lon[i], h[i]), R, C) == pytest.approx(px, abs=.1)


def test_solver_survives_half_outliers():
    rng = np.random.default_rng(0)
    R, C = nadir_rotation(20, 10, 40), to_xyz(20, 10, 110)
    X = to_xyz(20 + rng.uniform(-2, 2, 200), 10 + rng.uniform(-2, 2, 200), rng.uniform(-3, 3, 200))
    uv = CAM.project(X, R, C) + rng.normal(0, .2, (200, 2))
    uv[:100] = rng.uniform(0, 1000, (100, 2))
    p = solve(CAM, X, uv, R, C, 1.5)
    assert np.linalg.norm(p.C - C) < 0.1
    assert rotation_error_deg(p.R, R) < 0.05


def test_refine_recovers_pose_from_rough_prior(terrain):
    sun = sun_at(8, 8, 90, 30)
    R, C = nadir_rotation(8.2, 7.6, 280), to_xyz(8.2, 7.6, 107)
    start = Pose(nadir_rotation(8.35, 7.45, 278), to_xyz(8.35, 7.45, 109))
    p = refine(photo_of(terrain, R, C, sun), CAM, terrain, sun, start)
    assert p is not None
    assert np.linalg.norm(p.C - C) < 0.3
    assert rotation_error_deg(p.R, R) < 0.2


def test_localize_without_position_prior(terrain):
    sun = sun_at(8, 8, 90, 25)
    R, C = nadir_rotation(6.5, 9.5, 143), to_xyz(6.5, 9.5, 104)
    p = localize(photo_of(terrain, R, C, sun), CAM, terrain, sun, keep=3)
    assert p is not None
    assert np.linalg.norm(p.C - C) < 0.3


def test_photo_from_elsewhere_is_rejected(terrain):
    sun = sun_at(8, 8, 90, 25)
    other = Terrain(terrain.h[::-1, ::-1].copy(), 16.0, 0.0, 64)
    photo = photo_of(other, nadir_rotation(5, 6, 0), to_xyz(5, 6, 105), sun)
    p = localize(photo, CAM, terrain, sun, keep=2, step=12)
    assert p is None or p.inliers < 60


def test_downsampling_does_not_shift_terrain():
    """A linear ramp must keep its value at every location after averaging."""
    r, c = np.mgrid[:64, :64]
    fine = Terrain((40 * r + 6 * c).astype(np.int16), 1.0, 0.0, 64)
    half = Terrain(area_mean(fine.h, 2), 1.0, 0.0, 32)
    lat, lon = half.lat([10, 20]), half.lon([5, 25])
    grids = [t.sample(t.h.astype(np.float32), lat, lon) for t in (fine, half)]
    assert grids[1] == pytest.approx(grids[0], abs=.6)


@pytest.mark.parametrize("lat_max, lon_min", [(30, 0), (0, 135), (-30, 90)])
def test_conic_grid_in_both_hemispheres(lat_max, lon_min):
    tile = Terrain(np.zeros((300, 450), np.float32), lat_max, lon_min, 10)
    g = Conic(tile, 1.0)
    lat, lon = lat_max - np.array([5., 15, 25]), lon_min + np.array([4., 20, 41])
    x, y = g.forward(lat, lon)
    back = g.latlon((y - g.y0) / g.km, (x - g.x0) / g.km)
    assert back[0] == pytest.approx(lat) and back[1] == pytest.approx(lon)
    # A step north on the ground, seen on the grid (x east, y south).
    dx, dy = np.subtract(g.forward(lat + .01, lon), (x, y))
    up_heading = -np.degrees(np.arctan2(dx, -dy))        # grid up, east of north
    assert g.convergence(lon) == pytest.approx(up_heading, abs=.01)
    assert np.hypot(dx, dy) == pytest.approx(np.radians(.01) * 1737.4, rel=.03)


@pytest.mark.parametrize("broken", ["xyz", "nadir"])
def test_table_typos_are_resolved_from_neighbours(tmp_path, broken):
    head = ["image_name", "utc_time_str", "selenographic_x", "selenographic_y",
            "selenographic_z", "nadir_point", "spacecraft_radius", "spacecraft_altitude",
            "laser_slant_range", "heading", "sigma_x", "sigma_y", "sigma_z"]
    lines = [",".join(head)]
    for i in range(7):
        lat, lon = 10 + .3 * i, 20 - 1.2 * i
        x, y, z = to_xyz(lat, lon, 110)
        if i == 3 and broken == "xyz":
            y -= 100
        if i == 3 and broken == "nadir":
            lat -= .2
        lines.append(f'F{i},1971-07-31T00:{i // 2:02d}:{i % 2 * 24:02d},{x},{y},{z},"({lon},{lat})",'
                     "1847.4,110,0,0,,,")
    p = tmp_path / "table.csv"
    p.write_text("\n".join(lines))
    e = ephemeris.load(p)
    assert [k for k, v in e.items() if v["table_error"]] == ["F3"]
    assert np.linalg.norm(e["F3"]["C"] - to_xyz(10.9, 16.4, 110)) < .1


def _moon(ppd=8):
    from apollo_pose.moon import Moon
    dn = np.random.default_rng(3).integers(-4000, 4000, (120 * ppd, 360 * ppd), np.int16)
    return Moon(dn, ppd=ppd, lon_min=0.0)


def test_moon_window_wraps_in_longitude():
    m = _moon()
    dn = m.levels[8]
    for lon in (0.0, 360.0, -180.0, 179.0):
        t = m.crop(0.0, lon, 10.0)
        assert t.h.shape == (160, 160)
        row, col = np.arange(160), np.arange(160)
        r = np.rint((60 - t.lat(row)) * 8 - .5).astype(int)
        c = np.rint((t.lon(col) % 360) * 8 - .5).astype(int)
        np.testing.assert_allclose(t.h, dn[np.ix_(r, c)] * 0.5e-3, atol=1e-6)
        assert np.isfinite(t.sample(t.h, np.array([[5.0]]), np.array([[lon - 365.0]]))).all()


def test_moon_tiles_cover_daylight_only():
    m = _moon()
    sun = to_xyz(0.0, 100.0) / 1737.4
    boxes = [(t.lat_max - t.h.shape[0] / t.ppd, t.lat_max, t.lon_min,
              t.lon_min + t.h.shape[1] / t.ppd) for t in m.tiles(sun)]
    assert 16 <= len(boxes) < 32
    for la in np.arange(-59, 60, 7.0):
        for lo in np.arange(12, 188, 7.0):
            assert any(a <= la <= b and (lo - w) % 360 <= e - w for a, b, w, e in boxes)


def test_gpu_search_matches_cpu_search(terrain):
    pytest.importorskip("torch")
    from apollo_pose.localize import search_region
    from apollo_pose.moon import search_tiles
    lat, lon = terrain.lat(terrain.h.shape[0] / 2), terrain.lon(terrain.h.shape[1] / 2)
    sun = sun_at(lat, lon, 80, 25)
    R = nadir_rotation(lat, lon, 40)
    photo = photo_of(terrain, R, to_xyz(lat, lon, 110), sun)
    kw = dict(km=1.2, step=10, keep=3)
    a = search_region(photo, CAM, terrain, sun, **kw)
    b = search_tiles(photo, CAM, [terrain], sun, device="cpu", **kw)
    assert len(a) == len(b) > 0
    for p, q in zip(a, b):
        assert abs(p.score - q.score) < 1e-4
        assert np.linalg.norm(p.C - q.C) < 1e-6
