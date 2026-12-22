"""Interface abstrata para coletores de dados de canais e videos."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from kids_agents.agents.youtube_researcher.schemas import Channel, ResearchQuery, Video


@dataclass(frozen=True, slots=True)
class SearchObservation:
    keyword: str
    video_id: str
    position: int
    searched_at: datetime
    from_cache: bool = False


@dataclass(frozen=True, slots=True)
class CollectionResult:
    """Pacote padronizado retornado por qualquer implementacao de coletor."""

    channels: tuple[Channel, ...]
    videos: tuple[Video, ...]
    source: str
    is_synthetic: bool
    collected_at: datetime | None = None
    collected_at_min: datetime | None = None
    collected_at_max: datetime | None = None
    cache_status: str = "none"
    fresh_requests_count: int = 0
    search_calls_used: int = 0
    general_quota_used: int = 0
    cache_hits: int = 0
    is_sample: bool = True
    sampling_notes: tuple[str, ...] = ()
    fresh_video_ids: tuple[str, ...] = ()
    fresh_channel_ids: tuple[str, ...] = ()
    fresh_video_collected_at: tuple[tuple[str, datetime], ...] = ()
    fresh_channel_collected_at: tuple[tuple[str, datetime], ...] = ()
    cached_video_collected_at: tuple[tuple[str, datetime], ...] = ()
    cached_channel_collected_at: tuple[tuple[str, datetime], ...] = ()
    search_results: tuple[SearchObservation, ...] = ()


class BaseCollector(ABC):
    """Contrato abstrato para fontes de dados do YouTube Researcher."""

    @property
    @abstractmethod
    def source_name(self) -> str:
        """Identificador curto da fonte de dados (ex.: ``mock``, ``youtube_data_api_v3``)."""

    @property
    @abstractmethod
    def is_synthetic(self) -> bool:
        """Indica se os dados retornados sao ficticios/simulados."""

    @abstractmethod
    def collect(self, query: ResearchQuery) -> CollectionResult:
        """Coleta canais e videos aderentes aos parametros de ``query``.

        Args:
            query: Criterios de pesquisa.

        Returns:
            ``CollectionResult`` com canais, videos e metadados da fonte.

        Raises:
            CollectionError: Em caso de falha na obtencao dos dados.
        """
