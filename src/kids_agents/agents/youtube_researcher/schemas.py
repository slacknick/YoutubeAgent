"""Modelos de dados tipados para o agente YouTube Researcher."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum

VALID_SEARCH_ORDERS = frozenset({"relevance", "date", "viewCount"})


class OpportunityLevel(StrEnum):
    """Classificacao preliminar do potencial de oportunidade de um video."""

    HIGH = "alta"
    MEDIUM = "media"
    LOW = "baixa"
    INSUFFICIENT_DATA = "dados_insuficientes"


class MarketClassification(StrEnum):
    """Classificacao de oportunidade de mercado para um tema analisado."""

    HIGH_DEMAND = "high_demand"
    MARKET_GAP = "market_gap"
    SERIES_POTENTIAL = "series_potential"
    INSUFFICIENT_DATA = "insufficient_data"


def _ensure_utc_aware(dt: datetime, field_name: str) -> datetime:
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f"O campo '{field_name}' deve incluir fuso horario (timezone-aware).")
    return dt.astimezone(timezone.utc)


def _validate_non_negative_int(value: int | None, field_name: str) -> None:
    if value is not None and value < 0:
        raise ValueError(f"O campo '{field_name}' nao pode ser negativo; recebido: {value}.")


def _validate_optional_unit_score(value: float | None, field_name: str, max_value: float = 100.0) -> None:
    if value is not None and not (0.0 <= value <= max_value):
        raise ValueError(
            f"O campo '{field_name}' deve estar entre 0 e {max_value}; recebido: {value}."
        )


def _dedupe_preserve_order(values: tuple[str, ...]) -> tuple[str, ...]:
    seen: set[str] = set()
    result: list[str] = []
    for raw in values:
        cleaned = raw.strip()
        if not cleaned:
            continue
        key = cleaned.lower()
        if key not in seen:
            seen.add(key)
            result.append(cleaned)
    return tuple(result)


@dataclass(frozen=True, slots=True)
class ResearchQuery:
    """Parametros de entrada que definem uma pesquisa de mercado no YouTube.

    Em pesquisas com multiplas palavras-chave, ``max_results`` representa o
    limite de resultados solicitado por keyword.
    """

    keywords: tuple[str, ...]
    country: str = "US"
    language: str = "en-US"
    target_age_min: int = 2
    target_age_max: int = 5
    max_results: int = 25
    segment: str = "original_kids_animation_songs_stories"
    order: str = "relevance"
    published_after: datetime | None = None
    published_before: datetime | None = None

    def __post_init__(self) -> None:
        cleaned_keywords = _dedupe_preserve_order(self.keywords)
        if not cleaned_keywords:
            raise ValueError("ResearchQuery deve conter ao menos uma palavra-chave valida.")
        object.__setattr__(self, "keywords", cleaned_keywords)

        country = self.country.strip().upper()
        if len(country) != 2:
            raise ValueError(f"Pais invalido em ResearchQuery: {self.country!r}.")
        object.__setattr__(self, "country", country)

        language = self.language.strip()
        if not language:
            raise ValueError("Idioma nao pode ser vazio em ResearchQuery.")
        object.__setattr__(self, "language", language)

        if self.target_age_min < 0 or self.target_age_max < self.target_age_min:
            raise ValueError("Faixa etaria invalida em ResearchQuery.")

        if self.max_results <= 0:
            raise ValueError("max_results deve ser maior que zero.")

        order = self.order.strip()
        if order not in VALID_SEARCH_ORDERS:
            allowed = ", ".join(sorted(VALID_SEARCH_ORDERS))
            raise ValueError(
                f"Ordenacao invalida em ResearchQuery: {self.order!r}. Valores permitidos: {allowed}."
            )
        object.__setattr__(self, "order", order)

        if self.published_after is not None:
            object.__setattr__(
                self,
                "published_after",
                _ensure_utc_aware(self.published_after, "published_after"),
            )
        if self.published_before is not None:
            object.__setattr__(
                self,
                "published_before",
                _ensure_utc_aware(self.published_before, "published_before"),
            )
        if (
            self.published_after is not None
            and self.published_before is not None
            and self.published_after > self.published_before
        ):
            raise ValueError("published_after nao pode ser posterior a published_before.")


@dataclass(frozen=True, slots=True)
class Channel:
    """Representa um canal do YouTube observado na pesquisa.

    Metricas opcionais permanecem ``None`` quando nao disponiveis na fonte,
    evitando preenchimento artificial.
    """

    channel_id: str
    name: str
    country: str | None = None
    language: str | None = None
    subscriber_count: int | None = None
    total_view_count: int | None = None
    video_count: int | None = None
    description: str | None = None
    is_synthetic: bool = False
    source: str = "unknown"
    created_at: datetime | None = None

    def __post_init__(self) -> None:
        if not self.channel_id.strip():
            raise ValueError("channel_id nao pode ser vazio.")
        if not self.name.strip():
            raise ValueError("name nao pode ser vazio.")
        _validate_non_negative_int(self.subscriber_count, "subscriber_count")
        _validate_non_negative_int(self.total_view_count, "total_view_count")
        _validate_non_negative_int(self.video_count, "video_count")
        if self.created_at is not None:
            object.__setattr__(self, "created_at", _ensure_utc_aware(self.created_at, "created_at"))


@dataclass(frozen=True, slots=True)
class Video:
    """Representa um video do YouTube coletado para analise.

    Metricas opcionais permanecem ``None`` quando nao disponiveis na fonte.
    ``matched_keywords`` guarda todas as palavras-chave da pesquisa que
    retornaram este video (associacao tematica inicial, nao semantica definitiva).
    """

    video_id: str
    channel_id: str
    title: str
    published_at: datetime
    view_count: int | None = None
    like_count: int | None = None
    comment_count: int | None = None
    duration_seconds: int | None = None
    tags: tuple[str, ...] = ()
    category: str | None = None
    category_id: str | None = None
    theme: str | None = None
    matched_keywords: tuple[str, ...] = ()
    language: str | None = None
    description: str | None = None
    is_synthetic: bool = False
    source: str = "unknown"

    def __post_init__(self) -> None:
        if not self.video_id.strip():
            raise ValueError("video_id nao pode ser vazio.")
        if not self.channel_id.strip():
            raise ValueError("channel_id nao pode ser vazio.")
        if not self.title.strip():
            raise ValueError("title nao pode ser vazio.")
        object.__setattr__(
            self,
            "published_at",
            _ensure_utc_aware(self.published_at, "published_at"),
        )
        _validate_non_negative_int(self.view_count, "view_count")
        _validate_non_negative_int(self.like_count, "like_count")
        _validate_non_negative_int(self.comment_count, "comment_count")
        _validate_non_negative_int(self.duration_seconds, "duration_seconds")
        object.__setattr__(
            self,
            "tags",
            tuple(tag.strip() for tag in self.tags if tag.strip()),
        )
        object.__setattr__(
            self,
            "matched_keywords",
            _dedupe_preserve_order(self.matched_keywords),
        )
        if self.theme is not None:
            cleaned_theme = self.theme.strip().lower()
            object.__setattr__(self, "theme", cleaned_theme or None)
        if self.category_id is not None:
            cleaned_cat_id = self.category_id.strip()
            object.__setattr__(self, "category_id", cleaned_cat_id or None)


@dataclass(frozen=True, slots=True)
class OpportunityWeights:
    """Pesos configuraveis para composicao do ``OpportunityScore``."""

    theme_demand: float = 0.30
    differentiation: float = 0.25
    series_potential: float = 0.25
    relative_performance: float = 0.20

    def __post_init__(self) -> None:
        for name, value in (
            ("theme_demand", self.theme_demand),
            ("differentiation", self.differentiation),
            ("series_potential", self.series_potential),
            ("relative_performance", self.relative_performance),
        ):
            if value < 0:
                raise ValueError(f"Peso '{name}' nao pode ser negativo; recebido: {value}.")
        if self.total <= 0:
            raise ValueError("A soma dos pesos de OpportunityWeights deve ser maior que zero.")

    @property
    def total(self) -> float:
        """Soma total dos pesos configurados."""
        return (
            self.theme_demand
            + self.differentiation
            + self.series_potential
            + self.relative_performance
        )

    def as_dict(self) -> dict[str, float]:
        """Retorna os pesos como dicionario simples para transparencia no relatorio."""
        return {
            "theme_demand": self.theme_demand,
            "differentiation": self.differentiation,
            "series_potential": self.series_potential,
            "relative_performance": self.relative_performance,
        }


@dataclass(frozen=True, slots=True)
class OpportunityScore:
    """Pontuacao composta de oportunidade com criterios e cobertura explicitos.

    Quando a cobertura de dados disponiveis e insuficiente, ``overall_score``
    permanece ``None`` para que ausencia de dados nunca seja tratada como
    desempenho baixo ou alto.
    """

    overall_score: float | None
    theme_demand_score: float | None
    differentiation_score: float | None
    series_potential_score: float | None
    relative_performance_score: float | None
    weights_used: OpportunityWeights
    available_weight_coverage: float
    primary_classification: MarketClassification
    classifications: tuple[MarketClassification, ...]
    criteria_notes: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        _validate_optional_unit_score(self.overall_score, "overall_score")
        _validate_optional_unit_score(self.theme_demand_score, "theme_demand_score")
        _validate_optional_unit_score(self.differentiation_score, "differentiation_score")
        _validate_optional_unit_score(self.series_potential_score, "series_potential_score")
        _validate_optional_unit_score(self.relative_performance_score, "relative_performance_score")
        if not (0.0 <= self.available_weight_coverage <= 1.0):
            raise ValueError(
                "available_weight_coverage deve estar entre 0 e 1; "
                f"recebido: {self.available_weight_coverage}."
            )


@dataclass(frozen=True, slots=True)
class VideoAnalysis:
    """Resultado da analise individual de um video com dimensoes separadas."""

    video: Video
    channel: Channel | None
    view_count: int | None
    age_days: int
    views_per_day: float | None
    views_to_subscribers_ratio: float | None
    recency_score: float
    popularity_score: float | None
    relative_performance_score: float | None
    opportunity_level: OpportunityLevel
    opportunity_score: float | None
    theme_key: str = "unclassified"
    theme_keys: tuple[str, ...] = ()
    rationale: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if self.age_days < 0:
            raise ValueError("age_days nao pode ser negativo.")
        if self.views_per_day is not None and self.views_per_day < 0:
            raise ValueError("views_per_day nao pode ser negativo.")
        if self.views_to_subscribers_ratio is not None and self.views_to_subscribers_ratio < 0:
            raise ValueError("views_to_subscribers_ratio nao pode ser negativo.")
        _validate_optional_unit_score(self.recency_score, "recency_score")
        _validate_optional_unit_score(self.popularity_score, "popularity_score")
        _validate_optional_unit_score(
            self.relative_performance_score, "relative_performance_score"
        )
        _validate_optional_unit_score(self.opportunity_score, "opportunity_score")
        if not self.theme_keys:
            object.__setattr__(self, "theme_keys", (self.theme_key,))


@dataclass(frozen=True, slots=True)
class ThemeOpportunity:
    """Avaliacao consolidada de oportunidade de mercado para um tema."""

    theme: str
    video_count: int
    valid_video_count: int
    unique_channel_count: int
    median_views_per_day: float | None
    median_views_to_subscribers_ratio: float | None
    avg_recency_score: float | None
    theme_consistency_score: float | None
    competitor_concentration: float | None
    theme_recurrence_score: float | None
    is_isolated_spike: bool
    opportunity: OpportunityScore
    rationale: tuple[str, ...] = field(default_factory=tuple)
    limitations: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if self.video_count < 0 or self.valid_video_count < 0 or self.unique_channel_count < 0:
            raise ValueError("Contagens de tema nao podem ser negativas.")
        _validate_optional_unit_score(self.avg_recency_score, "avg_recency_score")
        _validate_optional_unit_score(self.theme_consistency_score, "theme_consistency_score")
        _validate_optional_unit_score(
            self.competitor_concentration, "competitor_concentration", max_value=1.0
        )
        _validate_optional_unit_score(self.theme_recurrence_score, "theme_recurrence_score")


@dataclass(frozen=True, slots=True)
class ResearchReport:
    """Consolidacao final de uma execucao do agente YouTube Researcher."""

    query: ResearchQuery
    generated_at: datetime
    data_source: str
    is_synthetic: bool
    channels: tuple[Channel, ...]
    analyses: tuple[VideoAnalysis, ...]
    theme_opportunities: tuple[ThemeOpportunity, ...] = field(default_factory=tuple)
    summary_notes: tuple[str, ...] = field(default_factory=tuple)
    methodology_notes: tuple[str, ...] = field(default_factory=tuple)
    indicator_limitations: tuple[str, ...] = field(default_factory=tuple)
    collected_at: datetime | None = None
    collected_at_min: datetime | None = None
    collected_at_max: datetime | None = None
    cache_status: str = "none"
    search_calls_used: int = 0
    general_quota_used: int = 0
    cache_hits: int = 0
    is_sample: bool = True
    sampling_notes: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "generated_at",
            _ensure_utc_aware(self.generated_at, "generated_at"),
        )
        if self.collected_at is not None:
            object.__setattr__(
                self,
                "collected_at",
                _ensure_utc_aware(self.collected_at, "collected_at"),
            )
        for field_name in ("collected_at_min", "collected_at_max"):
            value = getattr(self, field_name)
            if value is not None:
                object.__setattr__(self, field_name, _ensure_utc_aware(value, field_name))
        if self.cache_status not in {"none", "cache", "mixed"}:
            raise ValueError("cache_status deve ser 'none', 'cache' ou 'mixed'.")
        if not self.data_source.strip():
            raise ValueError("data_source nao pode ser vazio.")

    @property
    def total_videos(self) -> int:
        """Quantidade total de videos unicos analisados no relatorio."""
        return len(self.analyses)

    @property
    def total_channels(self) -> int:
        """Quantidade total de canais distintos presentes no relatorio."""
        return len(self.channels)

    @property
    def total_themes(self) -> int:
        """Quantidade total de temas avaliados no relatorio."""
        return len(self.theme_opportunities)
