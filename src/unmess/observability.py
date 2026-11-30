"""Small, dependency-free structured timing spans for ingestion profiling."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from time import perf_counter
from typing import TypeAlias

SpanValue: TypeAlias = str | int | float | bool | None


@dataclass(frozen=True)
class TimingSpan:
    name: str
    duration_s: float
    attributes: dict[str, SpanValue] = field(default_factory=dict)
    status: str = "ok"

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


class TimingTrace:
    """Collect ordered spans without introducing a telemetry backend."""

    def __init__(self) -> None:
        self.spans: list[TimingSpan] = []

    @contextmanager
    def span(self, name: str, **attributes: SpanValue) -> Iterator[None]:
        started = perf_counter()
        status = "ok"
        try:
            yield
        except Exception:
            status = "error"
            raise
        finally:
            self.spans.append(
                TimingSpan(
                    name=name,
                    duration_s=perf_counter() - started,
                    attributes=dict(attributes),
                    status=status,
                )
            )

    def event(self, name: str, **attributes: SpanValue) -> None:
        self.spans.append(TimingSpan(name=name, duration_s=0.0, attributes=dict(attributes)))

    def extend(self, spans: list[TimingSpan]) -> None:
        self.spans.extend(spans)

    def totals(self) -> Mapping[str, float]:
        result: dict[str, float] = {}
        for span in self.spans:
            result[span.name] = result.get(span.name, 0.0) + span.duration_s
        return result
