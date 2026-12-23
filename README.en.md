# apollo-pose

[Türkçe](README.md) | **English**

**Finds exactly where the camera was in lunar orbit, from a single Apollo 15 or 17 photo.**

The program takes a photo and the time it was taken, searches **the whole Moon** between 60° south and 60° north, and returns latitude, longitude, altitude and viewing direction. It does this by matching the photo against LRO/Kaguya terrain rendered under the Sun direction at capture time. There is no position prior and no trained model. Without a GPU, it can also search a 1350 × 900 km region on the CPU.

**[Live 3D demo →](https://emirhansaral1903.github.io/apollo-pose/?lang=en)** See Apollo 15 on the near side and [Apollo 17 on the far side](https://emirhansaral1903.github.io/apollo-pose/?lang=en#17), how the photos sit on the terrain, and how the [whole-Moon search](https://emirhansaral1903.github.io/apollo-pose/?lang=en#ay) finds the right place. The two photos it missed are there too.

![Photo, render from the recovered pose, and a checkerboard of the two](docs/overlay.jpg)

*Left: the 1971 photo. Middle: terrain rendered from the recovered position. Right: the two interleaved as a checkerboard. The last row is a frame tilted by 40°, which also shows the lunar horizon and part of the spacecraft.*

## Results

### Whole-Moon search: blind test

Twenty vertical frames from around the Moon, all in regions never used before. With no hint of the region, the program searched 60° S to 60° N (87% of the lunar surface):

| | Apollo 15 | Apollo 17 | Total |
|---|---|---|---|
| Located correctly | 10 / 10 | 9 / 10 | **19 / 20** |
| Wrong place reported as found | 0 | 0 | **0** |
| Rank of the true place among 30 candidates | always 1st | always 1st | |
| Matching points (60 needed) | 69-845 | 62-514 | |
| Difference from NASA's orbit record | 1.2-4.8 km | 2.1-3.1 km | |
| Distance between positions from two halves of the matches (median / worst) | | | 167 / 649 m |

Time per frame on a laptop RTX 4060 was 36-309 seconds, median 89 seconds.

- **The rules were fixed in advance.** The method was frozen at `e4c92a7`. The selection rule and the frames were committed at `eb50dfd`, before the photos were downloaded. Frames were drawn with a fixed seed, one from each of 10 longitude groups per mission.
- **The missed frame:** AS17-M-1479 was taken over the almost perfectly flat floor of Mare Crisium. The true place did not make it into the 30 candidates, and the program reported "not found". A later check showed that, when started from NASA's position, it reaches the right place with 62 matches, so it was the search stage that missed it. This check does not change the result: the frame counts as not found.
- **Borderline frames:** four frames (1098, 1614, 0136 and 2034) have 62-74 matches, just above the threshold. The Sun is at 64° or higher in all of them, and terrain is hard to recognize once the shadows are gone. These results are fragile: when 2034 is solved again from its own recovered position, it reaches only 57 matches.
- **The largest difference:** AS15-M-0136 is 4.8 km from NASA's record, almost entirely to the north. The two halves of its matches give positions only 193 m apart. Most of the difference therefore probably comes from the 1971 record, but no independent measurement has confirmed this.

### Whole-Moon search: earlier frames

The 35 frames already solved in the regional search, this time with no hint of the region. This is not a new blind test.

| | Apollo 15 development | Apollo 15 test | Apollo 17 test (far side) |
|---|---|---|---|
| Located, vertical frames | 12 / 12 | 7 / 7 | 7 / 7 |
| Located, tilted frames (7-40°) | 3 / 3 | 2 / 3 | 3 / 3 |
| Matching points (60 needed) | 65-487 | 100-296 | 348-838 |
| Difference from NASA's orbit record | 0.7-2.0 km | 1.1-2.7 km | 1.2-2.9 km |

The missed tilted frame is again AS15-M-2570: the program reached the right place but rejected it, because 54 matches is below the threshold. Tilted frames use a finer search grid and take 9-18 minutes each.

Across the 55 frames of both tests, 1650 candidates were tried, and none of those in a wrong place produced a consistent solution. The search grid was chosen on the Apollo 15 development frames only. Wrong candidates are rejected with the global map alone (237 m/pixel); where a detailed map of the region exists, it is used to refine the winning position. The blind test used no detailed map.

### Regional search

| | Apollo 15 development | Apollo 15 blind test | Apollo 17 blind test |
|---|---|---|---|
| Region | near side, flat maria | same region | **far side, cratered highlands** |
| Sun elevation | 19-71° | 57-80° | 2-42° |
| Located without a position hint | 15 / 15 | 9 / 10 | **10 / 10** |
| Distance between positions from two halves of the matches (median / worst) | 28 / 470 m | 93 / 369 m | 29 / 219 m |
| Difference from the laser altimeter, frames tilted under 10° (median / worst) | 61 / 84 m (4 frames) | no measurement | 144 / 465 m (8 frames) |
| Difference from NASA's orbit record | 0.9-2.0 km | 1.3-2.7 km | 1.7-2.9 km |

No test reported a wrong position as reliable. On 24 synthetic photos with a known answer, the median position error is **11 m** and the worst 37 m.

**How were the blind tests done?** Frames were drawn at random with a fixed seed from unused candidates, after the algorithm was frozen (`3c74b4f` and `5e78c68`). For Apollo 17, only the mission's own camera calibration and altitude range changed. Before that test, and without looking at its results, a direction error in the search grid was also fixed. The Apollo 15 frames were solved again after the fix: the same 15 and 9 frames were located, and positions of vertical development frames moved by at most 27 m. The only missed frame (AS15-M-2570) is tilted by 40°, faint and low in contrast. The program rejected its result because it reached 42 matches, short of the 60 required. The rejected position was in fact the right place (1.2 km from the 1971 record), but the threshold was not changed after seeing the result.

**Why does the Sun direction matter?** When the terrain is lit with the usual fixed map lighting instead of the Sun at capture time, only 4 of 12 vertical frames are located. With the correct Sun, all 12 are.

Frame-by-frame tables: [results/README.md](results/README.md)

### Why isn't NASA's orbit record the "right answer"?

The Apollo 15 table states its own uncertainty as about 2 km. The differences are of that size and mostly in the same direction: on average 1.1-1.3 km west for Apollo 15 and 2.2 km west for Apollo 17. This suggests a systematic shift between the old and new lunar coordinate systems. Accuracy was therefore also measured with the laser altimeter, split-half consistency and synthetic photos.

### Errors found in NASA's tables

The tables were transcribed from microfilm with OCR and contain wrong digits. Two of them surfaced when the position recovered from the photo disagreed with the table:

- **AS15-M-0560:** the Y coordinate is `107.05` instead of `1027.05`, which moves the position by 919 km.
- **AS17-M-0354:** the nadir latitude is `-11.656` instead of `-11.856`, which moves the position by 6 km.

Each row gives the position in two separate forms. They disagree in 81 of 2072 rows for Apollo 15 and 429 of 1838 rows for Apollo 17. For those rows, `apollo_pose/ephemeris.py` picks the value that fits the orbit of the neighbouring frames.

## How does it work?

1. **Sun direction.** Computed from the capture time. The same crater looks completely different under different light, so the terrain is lit by the Sun as it was when the photo was taken.
2. **Rendering.** Besides shading and cast shadows, steep slopes are drawn brighter. When the Sun is high the shadows vanish, and this brightness is mostly what remains.
3. **Search.** Thousands of heading and altitude combinations are each projected onto the map, taking the Moon's curvature into account, and searched with an FFT over the region or the whole daylit Moon.
4. **Refinement.** A perspective image is rendered from the candidate position, distinctive points such as craters are matched with the photo, and the pose is solved with PnP + RANSAC + least squares. This is repeated four times at increasing resolution.

Focal length, field of view and radial distortion come from each mission's own instrument kernel (`apollo_pose/missions.py`).

## Installation and usage

```
python -m venv .venv
.venv\Scripts\activate          # Linux/macOS: source .venv/bin/activate
pip install -e ".[test]"
python scripts/download_data.py                # Apollo 15, about 530 MB
python scripts/download_data.py --mission 17   # Apollo 17, about 310 MB

# For the whole-Moon search (NVIDIA GPU recommended)
pip install torch --index-url https://download.pytorch.org/whl/cu126
python scripts/download_data.py --moon         # global map, 495 MB
```

```
python -m apollo_pose data/raw/AS15-M-0410_MED.png --time 1971-07-31T02:11:11
python -m apollo_pose data/raw/AS17-M-0694_MED.png --time 1972-12-12T16:53:20 --mission 17
python -m apollo_pose data/raw/AS17-M-0694_MED.png --time 1972-12-12T16:53:20 --mission 17 --moon
```

For tilted frames, give the approximate tilt (its direction is not needed): `--tilt 25`

| Command | What it does |
|---|---|
| `python scripts/evaluate.py` | Solves the development frames and compares them with independent measurements |
| `python scripts/evaluate.py --blind --out results/blind.json` | Apollo 15 blind test |
| `python scripts/evaluate.py --mission 17 --blind --out results/apollo17.json` | Apollo 17 blind test |
| `python scripts/evaluate.py --sun fixed` | The same with fixed map lighting |
| `python scripts/evaluate_moon.py --all` | Searches the whole Moon for the earlier frames, with no hint of the region |
| `python scripts/evaluate_moon.py --blind --all --out results/moon_blind.json` | Whole-Moon blind test (first run `download_data.py --moon-blind`, 285 MB) |
| `python scripts/synthetic.py` | Measures the error on synthetic photos with a known answer |
| `python scripts/report.py` | Generates `results/README.md` |
| `python scripts/build_demo.py` | Generates the 3D viewer's data |
| `pytest` | Tests; they need no downloaded data |

**3D viewer:** the [live version](https://emirhansaral1903.github.io/apollo-pose/?lang=en), or open `docs/index.html` locally in a browser (Three.js is loaded from the internet).

## Limitations

- The photos tested come from two missions only. Apollo's orbits stay near the equator, so the frames lie between 28° N and 21° S. Higher latitudes are searched, but no photo taken there has been tested.
- Frames over flat, featureless maria may not be found. With the Sun above 60°, the number of matches gets close to the threshold.
- The poles are not supported; the terrain model ends at 60° latitude.
- Capture time, the mission's altitude range and, for tilted frames, the approximate camera tilt are given as input.
- Tilted frames are less certain. For AS15-M-1415 the two halves of the matches give positions 470 m apart; for 0845 the range differs from the laser measurement by 1.3 km.
- Over rough terrain the difference from the laser reaches hundreds of metres. A possible cause is that the laser points 1-1.5° away from the camera axis, but leave-one-out checks could not confirm this.
- Handheld photos, such as those from the Hasselblad cameras, are not supported.

## Data sources

- Photos: NASA/JSC/Arizona State University, [Apollo Image Archive](https://apollo.im-ldi.com/). The small copies in this repository are for education and research under its [terms of use](https://apollo.im-ldi.com/ABOUT_SCANS/index.html#AcceptableUse); the MIT licence covers the code only.
- Terrain: [SLDEM2015](https://pgda.gsfc.nasa.gov/products/54), LOLA and Kaguya teams (Barker et al., 2016).
- Orbit: [Apollo 15](https://doi.org/10.17189/1518445) and Apollo 17 Photographic Ephemeris Support Data, NASA PDS.
