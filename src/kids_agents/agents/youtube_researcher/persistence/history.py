"""Contrato de armazenamento historico independente do backend."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from kids_agents.agents.youtube_researcher.collectors.base import CollectionResult
from kids_agents.agents.youtube_researcher.schemas import ResearchQuery, ResearchReport


class AnalysisHistoryStore(Protocol):
    def start_run(self, query: ResearchQuery, source: str, started_at: datetime) -> str: ...

    def complete_run(
        self, run_id: str, query: ResearchQuery, collection: CollectionResult,
        report: ResearchReport, finished_at: datetime,
    ) -> None: ...

    def fail_run(
        self, run_id: str, finished_at: datetime, error: str,
        collection: CollectionResult | None = None,
    ) -> None: ...
