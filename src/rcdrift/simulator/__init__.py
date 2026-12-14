"""Mathematical RC drift simulator (synthetic data only).

This package is a TESTING ORACLE. It prescribes kinematic trajectories (it is not a
vehicle-dynamics model) and produces exact ground truth plus separately corrupted
observations. Production perception code must never import it (enforced by tests).
"""

SIMULATOR_VERSION = "0.2.0"
