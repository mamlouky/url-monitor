"""Data shared by the worker, storage and API."""

from dataclasses import dataclass
from typing import Literal


ErrorKind = Literal["timeout", "network_error"]


@dataclass(frozen=True)
class CheckResult:
    url: str
    status_code: int | None
    response_time_ms: float
    checked_at: str
    error: ErrorKind | None = None


@dataclass(frozen=True)
class TargetStatus:
    url: str
    checks: list[CheckResult]


@dataclass(frozen=True)
class StatusResponse:
    targets: list[TargetStatus]
