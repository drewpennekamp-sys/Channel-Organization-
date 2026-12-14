"""Frame input contracts shared by live cameras, video files and the simulator."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

import numpy as np
import numpy.typing as npt
from pydantic import Field

from rcdrift.contracts.base import Contract, DataOrigin, Identifier, TimeDomain, TimestampNs


class FrameSourceKind(StrEnum):
    USB_CAMERA = "usb_camera"
    VIDEO_FILE = "video_file"
    IP_CAMERA = "ip_camera"
    SIMULATOR = "simulator"


class PixelFormat(StrEnum):
    BGR8 = "bgr8"
    RGB8 = "rgb8"
    GRAY8 = "gray8"

    @property
    def channels(self) -> int:
        return 1 if self is PixelFormat.GRAY8 else 3


class FrameMetadata(Contract):
    source_id: Identifier
    source_kind: FrameSourceKind
    origin: DataOrigin
    frame_index: int = Field(ge=0, description="Index assigned by the source, gaps allowed.")
    capture_ts_ns: TimestampNs = Field(description="Capture time of exposure, in time_domain.")
    time_domain: TimeDomain = Field(
        default=TimeDomain.CAPTURE_MONOTONIC,
        description="Clock of capture_ts_ns (added in schema 0.2.0; default = 0.1.0 meaning).",
    )
    wall_clock_utc: datetime | None = None
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    pixel_format: PixelFormat
    dropped_before: int = Field(
        default=0, ge=0, description="Frames known to be lost since the previous packet."
    )


@dataclass(frozen=True, slots=True)
class FramePacket:
    """One frame plus metadata. Not a pydantic model: images stay as numpy arrays.

    ``image`` may be None for metadata-only pipelines (e.g. replaying telemetry).
    """

    metadata: FrameMetadata
    image: npt.NDArray[np.uint8] | None = None

    def __post_init__(self) -> None:
        img = self.image
        if img is None:
            return
        if img.dtype != np.uint8:
            raise ValueError(f"image dtype must be uint8, got {img.dtype}")
        m = self.metadata
        channels = m.pixel_format.channels
        expected = (m.height, m.width) if channels == 1 else (m.height, m.width, channels)
        if img.shape != expected:
            raise ValueError(f"image shape {img.shape} does not match metadata {expected}")
