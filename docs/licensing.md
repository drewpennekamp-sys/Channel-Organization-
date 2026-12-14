# Licensing register

Product code is proprietary. Every third-party component, model weight and dataset must be
recorded here **before** it is added. "Verified" means someone read the actual licence text
for the exact version and artefact we ship (wheels can bundle extra binaries with different
licences).

**This document is engineering due diligence, not legal advice.** Get a lawyer's review
before commercial release.

## Current dependencies
| Component | Use | Licence | Status |
|---|---|---|---|
| Python 3.12 | runtime | PSF | OK for redistribution (embedded/installer) |
| numpy | maths | BSD-3-Clause (wheels bundle OpenBLAS: BSD) | OK; verify bundled libs at packaging time |
| pydantic / pydantic-core | contracts | MIT | OK |
| pytest, ruff, mypy, hatchling | dev only (not shipped) | MIT | OK |

### Optional `viz` extra (simulator rendering only; not needed by the core product)
Checked 2026-12-14 from the installed packages' metadata (exact versions below). All are permissive
and allow commercial, closed-source redistribution with notices.

| Component | Version | Licence | Notes |
|---|---|---|---|
| matplotlib | 3.11.2 | Matplotlib License (PSF-based, BSD-compatible) | bundled fonts: DejaVu (Bitstream Vera / public-domain changes) and STIX (SIL OFL 1.1). Ship notices if redistributed |
| pillow | 13.0.0 | MIT-CMU (HPND) | wheels bundle libjpeg-turbo, libpng, zlib, libtiff, libwebp, freetype etc. (permissive); verify at packaging time |
| contourpy | 1.4.0 | BSD-3-Clause | |
| cycler | 0.12.1 | BSD-3-Clause | |
| fonttools | 4.69.1 | MIT | |
| kiwisolver | 1.5.1 | BSD-3-Clause (Kiwi licence) | |
| pyparsing | 3.3.3 | MIT | |
| python-dateutil | 4.0.0 | BSD-3-Clause | |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause | |
| tzdata | 2026.6 | Apache-2.0 | |

The renderer is optional at runtime: `rcdrift simulate --render` fails cleanly (exit 3)
without it. The `dev` extra includes `viz` so development always type-checks and tests it.
No GPL/AGPL code was added. Cost: $0.

## Candidates for later phases (NOT yet added; status = to verify)
| Component | Intended use | Licence (expected) | Notes / risks |
|---|---|---|---|
| OpenCV (`opencv-python-headless`) | calibration, image ops, ArUco | Apache-2.0 | PyPI wheels bundle FFmpeg (LGPL-2.1+). Shipping is OK with dynamic linking + notices; verify the wheel contents |
| SciPy | optimisation, filtering | BSD-3-Clause | low risk |
| ONNX Runtime | local inference | MIT | DirectML / CUDA providers have their own terms; check each |
| PyTorch | training only | BSD-style | not shipped in the product if models are exported to ONNX |
| **Ultralytics YOLO (v5/v8/11)** | detection | **AGPL-3.0** | **Avoid**: would force source disclosure or require a paid enterprise licence (spend approval needed) |
| RT-DETR (lyuwenyu reference impl.) | detection | Apache-2.0 (code) | check weights' licence and training data separately |
| ByteTrack / OC-SORT | tracking | MIT | verify the specific repo and version |
| Pretrained weights (COCO etc.) | fine-tuning start | varies | COCO images have mixed Flickr licences; weights' commercial status must be checked case by case |
| FastAPI / Starlette / Uvicorn | local backend | MIT / BSD-3 | low risk |
| React | UI | MIT | low risk |
| Electron | desktop shell | MIT (bundles Chromium: BSD + others) | ship the third-party notices |
| SQLite | local storage | public domain | low risk |
| Blender | synthetic rendering (tool only, not shipped) | GPL-3.0 | renders we produce are not GPL; do not ship Blender or link its code; asset licences checked individually |
| PyQt | — | GPL/commercial | avoid; PySide6 (LGPL) if a Qt UI is ever chosen |

## Data and footage
| Source | Licence/consent | Allowed uses |
|---|---|---|
| (none yet) | — | — |

Rules: no footage without written permission covering training and evaluation. Record the owner,
date, scope and storage location for every clip. Raw footage stays out of git.
