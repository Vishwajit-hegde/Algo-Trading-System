from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(slots=True)
class QualityReport:
    symbol: str
    checks: dict[str, Any]
    session_completeness_pct: float
    has_unadjusted_jump: bool
    excluded: bool
    exclusion_reasons: list[str]
