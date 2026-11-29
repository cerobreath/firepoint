# firepoint-eval: numbers, not eyeballs, for the thermal detector

Every detector version is scored on the same recorded clips against the acceptance criteria
(intel `0db131c9`): alert rate on static scenes, zero alerts while the camera moves, every hand-held
move recognised, zero alerts on static warm scenery, mover recall and latency, time per frame.

Two parts:

1. **Reference labeller** (`firepoint_eval.labeller`): offline, no CPU limit. It writes
   **automatic reference labels, not human ground truth** (`"provenance": "automatic_reference"`,
   `"ground_truth": false` in every file). They are good enough to rank detector versions and to
   catch regressions; disputed cases must be checked on the contact sheets or by a person.
2. **Scorer** (`firepoint_eval.scorer`): replays each clip through any edge source tree and scores
   the alerts against the labels; writes a markdown table and JSON with PASS/FAIL per criterion.

Recordings stay outside Git (people indoors). Labels, sheets and scores go to the gitignored
`data/firepoint/thermal/labels/` (`reference/` and `scores/`).

## Run

Needs Python >= 3.12 with numpy and opencv (the edge desktop venv works).

```sh
PY=firepoint/edge/.venv/bin/python
D=data/firepoint/thermal

PYTHONPATH=firepoint/eval/src $PY -m firepoint_eval.labeller $D/pan-run-*.mkv $D/shake-run-*.mkv $D/window-run-*.mkv \
  $D/static-street-20261128T232547Z.mkv $D/continuous/cont-*.mkv --jobs 6

PYTHONPATH=firepoint/eval/src $PY -m firepoint_eval.scorer /path/to/repo-or-worktree --jobs 3
PYTHONPATH=firepoint/eval/src $PY -m pytest -q firepoint/eval/tests
```

The labeller takes ~0.3 s per sampled frame (about 25 min for a 10-minute clip; clips run in
parallel). `--limit-s N` labels only the first N seconds for trials; `--reuse-motion` rebuilds
the event labels from a cached `<clip>.motion.json` in minutes.

Sanity sheets per clip in `labels/reference/sheets/`: `<clip>-timeline.png` (frame-to-frame
displacement on a log scale with motion, static and event bands), `<clip>-motion.jpg` (a frame
from each motion burst), `<clip>-events.jpg` (the 16 longest events with their box),
`<clip>-quiet.jpg` (random frames from quiet segments).

The scorer argument is a repository root (main checkout or any worktree). It first copies
`firepoint/src` and `firepoint/edge/src` into its work dir and records `git rev-parse` (with
`+dirty` for uncommitted detector changes), because a live checkout can change during a 20-minute
run. For each label file it then runs, against that frozen copy,

```
PYTHONPATH=<tree>/firepoint/src:<tree>/firepoint/edge/src:<eval>/src \
python -m firepoint_eval.replay_trace --trace trace.jsonl \
  replay <clip> --fps 10 --data-dir <tmp> --site 50.4510,31.1226
```

`replay_trace` calls `firepoint_edge.cli.main` with exactly the replay argv; it only wraps
`EdgeNode.step` to record, per processed frame, the replay time, wall milliseconds, the
`camera_moves` counter and the pause flag (`camera_paused`/`paused` if a version exposes one,
else `settle_until`), each returned alert, and every log record keyed on replay time. It pins the
replay start clock to 2000-01-01T00:00:00Z so `observed_at` in the outbox equals video time; the
scorer cross-checks outbox alerts against the trace (`outbox_matches_trace`). Nothing in the edge
tree is modified. `--replay-arg` passes extra replay options (for example a `--config`),
`--tag` names the output files, `--python` picks the interpreter for the replay, `--traces-from
<work dir>` rescores the traces of an earlier run (after relabelling) without replaying. Timing
is wall time on the scoring host, so score on an idle machine.

Outputs: `labels/scores/score-<tag>.json` and `.md`; replay work dirs (trace, stderr, outbox) are
kept under `/tmp/fp-score-<tag>-*`.

## Label file schema (`firepoint-eval-labels/1`)

One `<clip-stem>.labels.json` per clip, plus `<clip-stem>.motion.json` (the raw per-sample motion
series) and contact sheets in `sheets/`. All times are seconds of video time on the replay's time
base: decoded frame index / source fps, sampled at 10 fps exactly as `cli.replay` samples. All
boxes are `[x, y, w, h]` in full-resolution (640x512) pixels of the original frame.

| key | meaning |
|---|---|
| `schema`, `provenance`, `ground_truth` | `firepoint-eval-labels/1`, `automatic_reference`, `false` |
| `clip` | `path`, `name`, `source_fps`, `sample_fps`, `samples`, `duration_s`, `frame_wh`, `time_base` |
| `generator` | labeller version and every threshold used, creation time, wall time |
| `camera_motion[]` | `id`, `start`, `end`, `peak_step_px` (largest frame-to-frame displacement per 0.1 s), `mean_speed_px_s`, `path_px`, `net_px`, `max_rot_deg`, `kind` (`pan` / `shake` / `unregistered`), `significant`, `unreliable_steps`, `bursts` (`[start, end, peak_step_px]` sub-runs with steps >= 3 px) |
| `static_intervals[]` | `start`, `end`, `events_labelled`: camera still, 0.3 s before and 1 s after any motion excluded, >= 5 s long; movers are labelled only in intervals >= 20 s (shorter ones give no usable median background), alerts in the others count for the alert rate but not for precision or false alerts |
| `events[]` | moving warm objects inside static intervals: `id`, `start`, `end`, `static_interval`, `hits`, `max_area_px`, `median_area_px`, `excursion_px`, `path_px`, `peak_contrast_dn`, `complete`, `scored`, `trajectory` (`[t, x, y, w, h]` every 0.5 s plus the last point) |
| `quiet_segments[]` | `start`, `end`: static spans with no event within 2 s, >= 10 s long |
| `stationary_warm[]` | warm tracks that did not move (>= 1 s, excursion < 12 px): logged for inspection, not scored |
| `checks` | registration method counts, unreliable samples, median ECC correlation, p95 step inside static intervals, seconds per segment type, contact sheet paths |

`firepoint_eval.labels.validate` enforces required keys, time ranges inside the clip, trajectory
points inside their event, no overlaps between motion intervals and static intervals.

## How the labels are made

**Camera motion.** Each pair of consecutive sampled frames (0.1 s apart) is registered at full
resolution: ORB features on CLAHE-equalised frames, ratio-tested matches, RANSAC similarity
(dominant motion, so a person walking through is an outlier), then refined by `findTransformECC`
(affine, 2-level pyramid) on gradient-magnitude images. ECC is zero-mean normalised, so AGC gain and
offset cancel. If ECC disagrees with a well-supported RANSAC fit by more than 2 px, RANSAC wins; with
too few features, phase correlation seeds a 3-level ECC. The displacement is the mean motion of a
5x5 grid of points (translation, rotation and zoom together). A sample is moving when the step is
>= 1.0 px, or registration is unreliable, or the 1 s net drift is >= 2 px; intervals grow while
steps stay >= 0.4 px and gaps < 0.5 s are bridged. An interval is `significant` with a step
>= 3 px, net travel >= 10 px, or unreliable registration. Tripod noise measured on
`static-street-20261128T232521Z.mkv`: 0.011 px median, 0.046 px p99 per step.

**Moving warm objects.** Only in static intervals. Frames are warped into the interval's first
frame with the accumulated registration, then AGC-normalised by a robust affine fit to that
reference. A background is the per-pixel median of 1 fps frames over a centred 60 s window
(refreshed every 5 s), with per-pixel noise from the window's MAD. Each 10 fps frame is fitted to
the background again (robust gain/offset), and foreground is `residual > max(4 sigma, 6 DN)` with a
peak >= 10 DN, morphologically cleaned, components within 8 px merged. Detections are linked into
tracks greedily by centroid distance with a size gate and up to 1 s gaps; afterwards pieces of one
object are stitched (fragments running side by side, or a piece continuing another along its
predicted path within 1.5 s, as when a car passes behind the balcony railing). A track is an event when
it lasts >= 1 s with >= 5 hits and its centroid moves >= 12 px; it is `scored` when it lasts >= 2 s,
starts more than 1 s after its static interval begins (objects already in view when the camera
settles are don't-care) and never covers more than 10% of the frame (bodies next to the lens and AGC
ghosts after a large object leaves are not reliable references). Unscored events are don't-care:
an alert on them is neither a hit nor a false alert.

## How the scorer counts

- **Segments.** An alert is in camera motion if its time falls in a labelled motion interval; in
  `post_motion_settle` if it falls within 2 s after one; static if it falls in a static interval;
  quiet if it falls in a quiet segment.
- **Rate.** Alerts on static scenes per 10 min of static-camera time. Alerts the detector marks
  `priority: "low"` (a people/vehicle class, criterion 5) are excluded from C1, counted elsewhere.
- **Recognition.** A significant burst is recognised when a camera-move signal lands within
  [start - 0.3 s, end + 1 s]: a log line matching `camera (moved|unstable|shak|motion)`, an
  increment of `camera_moves`, or the pause flag switching on. Also reported: the fraction of motion
  frames during which the detector was paused.
- **Events.** An alert matches an event if it falls in [start - 1 s, end + 3 s] and its box
  overlaps the event's box at the nearest trajectory time, or the centres are closer than
  0.75 x the largest side + 12 px. Each alert goes to its closest event. Recall = scored events with
  at least one matching alert / scored events. Precision = alerts matched to scored events / (static
  alerts - alerts matched to don't-care events). Extra alerts on one event are duplicates.
  Latency = first matching alert - event start. Unmatched static alerts are false alerts.
- **Time per frame.** Wall time of `EdgeNode.step` on the scoring host (p50/p95/max), not the Pi.

Criteria mapping: C1 rate <= 2 per 10 min; C2a 0 alerts in motion; C2b all significant bursts
recognised; C3 0 alerts in quiet segments; C4 (static object, 30 s) and C5 (fire) are `n/a`
because the clips contain neither; C6 p95 <= 20 ms is a host proxy only.

## Known weaknesses of the automatic labels

- Not ground truth. Thresholds were chosen from these clips; a person should spot-check the sheets.
- Hand-held clips are mostly one long motion interval: tremor of 0.4-2 px per 0.1 s is labelled as
  motion, so very little hand-held time counts as static. Recognition is scored per burst (>= 3 px).
- Slow pans below 2 px per second are not motion.
- The median background absorbs anything that stays put for more than ~30 s: a person who stands
  still or a car that parks becomes background and its event ends; stationary objects are not
  labelled as events at all (C4 cannot be scored from these labels).
- Only warm (positive) residuals are objects; cold cars or occluding foreground are missed.
- Small far movers under 20 px or 10 DN and anything behind the balcony railing may be missed or
  split into several events; two people walking together are one event.
- AGC is modelled as one global gain/offset; local DDE changes around very hot objects can leave
  residuals that look like short stationary blobs.
- Events are labelled only in static intervals; movers during camera motion are not labelled.
