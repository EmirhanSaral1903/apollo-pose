"""Per-mission constants: camera calibration, orbit range and data files.

Calibration comes from the Metric Camera instrument kernels and their addenda.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Mission:
    prefix: str
    focal_mm: float
    fov_deg: float
    radial: tuple                  # mm^-2, mm^-4, mm^-6
    altitudes: tuple               # km searched above the reference sphere
    ephemeris: str
    dem: str
    frames: str                    # development / test frames
    blind: str = ""
    tilt: dict = field(default_factory=dict)     # nominal, from the archive pages


MISSIONS = {
    15: Mission(
        "AS15", 76.054, 73.774, (-0.13361854e-5, 0.52261757e-9, -0.50728336e-13),
        (98, 121), "as15_metriccam_state_vectors.csv",
        "sldem2015_512_00n_30n_000_045.jp2",
        "0395 0410 0560 0575 0845 0980 1115 1130 1415 1520 1670 1805 2045 2150 2435",
        # Drawn at random after the method was frozen (commit 3c74b4f).
        "1400 1940 2015 2030 2285 2300 2420 2555 2570 2690",
        {"0845": 25, "1415": 25, "1520": 40, "1400": 25, "2555": 40, "2570": 40}),
    17: Mission(
        "AS17", 75.8069, 73.9688, (-0.1278842e-5, 0.5264148e-9, -0.5259516e-13),
        # Published altitudes are 95-125 km and the far side stands high.
        (88, 128), "as17_metriccam_state_vectors.csv",
        "sldem2015_512_30s_00s_135_180.jp2", "",
        "0201 0354 0677 0694 0847 1119 1561 1697 1714 2156",
        {"0847": 40, "1561": 40, "2156": 7}),
}
