# Coordinate systems, units and sign conventions

These conventions are implemented in `rcdrift.core` and validated by `rcdrift.contracts`.
Any change to them is a breaking change.

## Units
| Quantity | Internal unit | Field suffix | Display |
|---|---|---|---|
| Length / position | metre | `_m` | cm (`core.units.m_to_cm`) |
| Time | integer nanoseconds (timestamps), float seconds (durations in maths) | `_ns`, `_s` | s / ms |
| Angle | radian, wrapped to [-pi, pi) | `_rad` | degrees |
| Speed | m/s | `_mps` | km/h or m/s |
| Angular rate | rad/s | `_radps` | deg/s |
| Image coordinates | pixels | `_px` | px |

Never mix units inside a computation. Convert only at the UI, file-import or config boundary.

## World frame (W)
- A right-handed frame attached to the track and defined by the track's calibration profile.
- **X, Y lie in the track surface plane and Z points up** out of the surface. When viewed
  from above, +Y is 90° counter-clockwise from +X.
- The origin and X direction are chosen during calibration, for example "origin at the start-gate
  left post, +X along the main straight". They are stored with the track/calibration profile.
- The track surface is assumed to be **planar (Z = 0)**. Non-planar tracks (banking, ramps) are
  outside the current scope and must be rejected by calibration quality checks once those exist.

## Angles
- All world angles are measured **counter-clockwise from +X**, wrapped to **[-pi, pi)**
  (`normalize_angle`; +pi is folded to -pi).
- `heading_rad`: direction the vehicle body's forward axis points.
- `course_rad`: direction of the velocity vector (direction of travel). It is undefined (`None`)
  below `DEFAULT_MIN_SPEED_FOR_DIRECTION_MPS` (0.15 m/s, provisional; tune on real noise).
- `drift_angle_rad = wrap(heading - course)`. It is **positive when the nose points
  counter-clockwise of the travel direction**, as in a counter-clockwise (left-hand) corner. A
  counter-steer drift through a clockwise corner gives a negative angle. It is `None` whenever
  course is undefined.
- `yaw_rate_radps` uses the shortest wrapped rotation between samples. That is ambiguous if the car
  rotates by pi or more between frames (for example, a fast spin at a low frame rate). Such cases
  must be flagged rather than resolved silently.

Many motorsport texts define the slip angle as `beta = course - heading`. That is the
**opposite sign** to our convention. Convert explicitly when you import external data.

## Vehicle body frame (B)
- Origin at the footprint centre (the centre of the rectangular plan-view footprint, not
  the centre of mass). +x is forward and +y is left.
- Footprint corners are returned in this order: front-left, front-right, rear-right, rear-left
  (`oriented_rectangle_corners`).

## Course progress and lateral offset
- `course_progress_m`: arc length along the reference trajectory, or along the centreline when no
  reference exists, from the start gate. It is computed by projecting onto a polyline
  (`project_point_to_polyline`).
- `signed_offset`: **positive = left of the direction of travel along the reference**.
- On courses where sections pass close to each other, a pure nearest-point projection can jump
  between sections. `rcdrift.engine.measurement.progress.ProgressTracker` therefore searches a
  motion-limited window around the previous progress, flags `uncertain` when a nearby section
  competes, and re-acquires after `lost` only when the match is unambiguous.
- **Open courses** extend straight beyond both ends. Before the start, progress is negative.
  Past the finish it exceeds the length. The lateral offset there is the perpendicular
  distance from the extended line, with the same left-positive sign. **Closed courses** wrap
  progress modulo the length. The tracker unwraps laps.
- Curvature is positive for left (counter-clockwise) turns. A left-turning corner has its
  inside on the +offset side.

## Image frame (I)
- Pixel coordinates `(u, v)`: u to the right, v **down**, and (0, 0) is the **centre** of the
  top-left pixel (OpenCV convention).
- Image angles (`OrientedBoxPx.angle_rad`) are `atan2(dv, du)`. Because v points down,
  a positive image angle looks **clockwise** on screen. The world frame is right-handed, so
  image angles must never be compared directly with world angles. Always transform the
  points first.

## Image -> world mapping
1. If intrinsics with distortion are present, undistort the pixel first.
2. Map it with the 3x3 `image_to_ground_homography` (homogeneous coordinates; divide by w).
3. The result is valid **only for points that lie on the ground plane**, such as tyre contact
   patches or a footprint projected straight down.

### Parallax limitation (do not hide it)
A feature at height `h` above the track, seen by a camera at height `H`, projects through the
ground-plane homography to a point displaced **radially away from the camera nadir** by

```
error = d * h / (H - h)
```

where `d` is the horizontal distance from the camera nadir to the feature's true position.
Example: H = 3.0 m, roof h = 0.12 m, d = 2.0 m gives an error of **8.3 cm**. That is well above the
3 cm target. Treating detected roof or body features as ground points is therefore **not acceptable**
for scoring. The pose stage must use one of these:
- vehicle-height compensation (requires camera pose: intrinsics + extrinsics), or
- ground-contact cues (tyres, shadow line), or
- a physically constrained 3-D box fit.
Which one is used, and its measured error, must be recorded.

### Absolute scale
Monocular video cannot recover metric scale without known dimensions. Every calibration
needs at least one known measurement (marker size, point-to-point distances or track
dimensions). A calibration with no metric reference is invalid.

## Timestamps
- `capture_ts_ns`: integer nanoseconds from a **monotonic** clock, as close to exposure as the
  source allows. Each source has its own clock. Cross-camera synchronisation is future
  work and must be explicit, never assumed.
- `wall_clock_utc` is optional and only for display/audit. Never difference wall-clock times.
- Velocity/acceleration always use the actual timestamp differences, which handles dropped frames.
  Timestamps must strictly increase within a source; violations raise errors.
