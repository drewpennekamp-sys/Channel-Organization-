"""Replay metadata contract."""

from __future__ import annotations

from pydantic import Field, model_validator

from rcdrift.contracts.base import Contract, DataOrigin, Identifier, TimestampNs


class ReplayMetadata(Contract):
    replay_id: Identifier
    session_id: Identifier
    run_id: Identifier
    source_ids: tuple[Identifier, ...] = Field(min_length=1)
    video_relpath: str = Field(
        min_length=1, max_length=500, pattern=r"^[^/\\][^:]*$",
        description="Path relative to the local replay store; never absolute.",
    )
    telemetry_relpath: str | None = Field(default=None, max_length=500, pattern=r"^[^/\\][^:]*$")
    start_ts_ns: TimestampNs
    end_ts_ns: TimestampNs
    frame_count: int = Field(ge=0)
    video_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    origin: DataOrigin

    @model_validator(mode="after")
    def _check(self) -> ReplayMetadata:
        if self.end_ts_ns < self.start_ts_ns:
            raise ValueError("replay ends before it starts")
        for p in (self.video_relpath, self.telemetry_relpath):
            if p is not None and ".." in p.replace("\\", "/").split("/"):
                raise ValueError("replay paths must not contain '..'")
        return self
