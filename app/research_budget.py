"""Request-local resource limits for autonomous browser research."""

from contextvars import ContextVar
from dataclasses import dataclass, field
from math import isfinite
from time import monotonic


@dataclass(frozen=True)
class ResearchLimits:
    pages: int = 8
    iterations: int = 6
    navigations: int = 12
    evidence_chars: int = 16000
    seconds: float = 90.0
    provider_calls: int = 8
    searches: int = 8
    extractions: int = 12

    def __post_init__(self) -> None:
        if not all(isfinite(value) and value > 0 for value in (
            self.pages, self.iterations, self.navigations, self.evidence_chars, self.seconds, self.provider_calls,
            self.searches, self.extractions,
        )):
            raise ValueError("Research limits must be positive and finite")


class ResearchLimitReached(RuntimeError):
    pass


class SearchLimitReached(ResearchLimitReached):
    """No search slots remain, but observed candidates can still be read."""


@dataclass
class ResearchBudget:
    limits: ResearchLimits
    deadline: float = field(init=False)
    provider_calls: int = 0
    iterations: int = 0
    navigations: int = 0
    pages: int = 0
    searches: int = 0
    extractions: int = 0
    searching: bool = False
    search_engine_failures: dict[str, int] = field(default_factory=dict)
    stage_ceilings: dict[str, int] = field(default_factory=dict)
    stage_deadline: float | None = None
    collection_deadline: float | None = None
    finished: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        self.deadline = monotonic() + self.limits.seconds

    def remaining(self) -> float:
        if self.finished:
            raise ResearchLimitReached("research request ended")
        seconds = self.deadline - monotonic()
        if seconds <= 0:
            raise ResearchLimitReached("time limit reached")
        if self.collection_deadline is not None:
            collection_remaining = self.collection_deadline - monotonic()
            if collection_remaining <= 0:
                raise ResearchLimitReached("collection deadline reached; time reserved for synthesis")
            seconds = min(seconds, collection_remaining)
        if self.stage_deadline is not None:
            stage_remaining = self.stage_deadline - monotonic()
            if stage_remaining <= 0:
                raise ResearchLimitReached("stage time limit reached")
            seconds = min(seconds, stage_remaining)
        return seconds

    def remaining_count(self, counter: str) -> int:
        return min(getattr(self.limits, counter), self.stage_ceilings.get(counter, getattr(self.limits, counter))) - getattr(self, counter)

    def reserve_search(self) -> None:
        self.remaining()
        if self.remaining_count("searches") <= 0:
            raise SearchLimitReached("search query limit reached")
        self.reserve_browser()
        self.searches += 1

    def reserve_extraction(self) -> None:
        self.remaining()
        if self.remaining_count("extractions") <= 0:
            raise ResearchLimitReached("extraction limit reached")
        self.reserve_browser()
        self.extractions += 1

    def reserve_provider(self) -> None:
        self.remaining()
        if self.provider_calls >= self.limits.provider_calls:
            raise ResearchLimitReached("provider-call limit reached")
        self.provider_calls += 1

    def reserve_browser(self, *, navigation: bool = False) -> None:
        self.remaining()
        if self.remaining_count("iterations") <= 0:
            raise ResearchLimitReached("research iteration limit reached")
        if navigation:
            if self.remaining_count("navigations") <= 0:
                raise ResearchLimitReached("navigation attempt limit reached")
            if self.remaining_count("pages") <= 0:
                raise ResearchLimitReached("page limit reached")
            self.navigations += 1
        self.iterations += 1


active_research: ContextVar[ResearchBudget | None] = ContextVar("active_research", default=None)


def research_timeout(default: float) -> float:
    budget = active_research.get()
    return min(default, budget.remaining()) if budget else default
