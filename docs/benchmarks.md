# Benchmarks

Every number here was **measured** by `benchmarks/run_simulator_benchmarks.py` on the stated
machine. Raw output: `benchmarks/results/2026-12-14-linux-4vcpu.json`. These benchmarks cover
the **synthetic simulator and geometry only**. They are not perception, latency or real-world
accuracy results, none of which exist yet.

Reproduce: `python benchmarks/run_simulator_benchmarks.py --repeat 5 --out result.json`

## Environment (2026-12-14)
Linux cloud container, Ubuntu 24.04 (glibc 2.39), kernel 6.18, x86_64 Intel Xeon, 4 vCPU,
15.7 GiB RAM, **no GPU**, Python 3.12.3, numpy 2.5.5, rcdrift 0.2.0, simulator 0.2.0.
Single-threaded pure Python + numpy. Not yet measured on Windows or customer hardware.

## Simulation throughput (median of 5)
| Scenario | fps | Frames | Simulated s | Runtime s | Frames/s | Real-time factor | Truth-only runtime s |
|---|---|---|---|---|---|---|---|
| solo_reference | 30 | 245 | 8.17 | 0.292 | 839 | 28.0× | 0.283 |
| solo_reference | 60 | 490 | 8.17 | 0.542 | 905 | 15.1× | 0.523 |
| tandem_matched | 30 | 263 | 8.77 | 0.609 | 432 | 14.4× | 0.598 |
| tandem_matched | 60 | 525 | 8.75 | 1.190 | 441 | 7.4× | 1.169 |

Runtime scales linearly with frame count. Observation corruption adds about 2–4%.
Spec acceptance check (30 s tandem at 60 fps, < 10 s): `tandem_matched` on `oval` with
`duration_s=30` gave 1801 frames in **4.46–4.65 s** (3 runs, observations included).

## Geometry kernels (median of 5, per call)
| Operation | Time |
|---|---|
| Exact oriented-rectangle separation (2000 random pairs) | 149 µs |
| Global course projection, hairpin (296 samples) | 65 µs |
| `ProgressTracker.update` (windowed projection + conflict check) | 119 µs |

The tracker costs more than a single global projection because every update also runs the
global-conflict check that detects nearby sections. These are pure-Python reference
implementations: correctness first, no vectorisation yet.

## Export (tandem_contact, 60 fps, 525 frames)
Serialise 0.18 s, write to disk 0.19 s, **4.04 MB** in total. The biggest files are `frames.jsonl`
(2.14 MB), `projections.jsonl` (0.72 MB) and `observations.jsonl` (0.54 MB).

## Memory
`tracemalloc` peak for `tandem_matched` at 60 fps, including observations: **9.9 MiB** (Python
allocations only).

## Rendering
`rcdrift simulate --scenario tandem_contact --fps 30 --render` (three PNGs + GIF) took ~15 s
wall time in total on this machine (single run, matplotlib Agg).
