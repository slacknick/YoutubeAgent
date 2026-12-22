"""Avaliador heuristico de oportunidades de mercado para animacoes infantis."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
import logging
import math
import statistics

from kids_agents.agents.youtube_researcher.analyzers.base import BaseAnalyzer
from kids_agents.agents.youtube_researcher.collectors.base import CollectionResult
from kids_agents.agents.youtube_researcher.schemas import (
    Channel,
    MarketClassification,
    OpportunityLevel,
    OpportunityScore,
    OpportunityWeights,
    ResearchQuery,
    ResearchReport,
    ThemeOpportunity,
    Video,
    VideoAnalysis,
)
from kids_agents.core.exceptions import AnalysisError

logger = logging.getLogger(__name__)

_LEVEL_RANK = {
    OpportunityLevel.HIGH: 3,
    OpportunityLevel.MEDIUM: 2,
    OpportunityLevel.LOW: 1,
    OpportunityLevel.INSUFFICIENT_DATA: 0,
}

_CLASSIFICATION_PRIORITY = {
    MarketClassification.SERIES_POTENTIAL: 3,
    MarketClassification.MARKET_GAP: 2,
    MarketClassification.HIGH_DEMAND: 1,
    MarketClassification.INSUFFICIENT_DATA: 0,
}

_RECURRENCE_MARKERS = frozenset(
    {
        "ep",
        "ep.",
        "episode",
        "series",
        "part",
        "chapter",
        "routine",
        "daily",
        "habit",
        "habits",
        "adventure",
        "bedtime",
        "morning",
        "collection",
        "volume",
    }
)

INDICATOR_LIMITATIONS: tuple[str, ...] = (
    "Media diaria de visualizacoes (views_per_day): e apenas a media acumulada desde a publicacao (view_count / idade), NAO crescimento diario observado. A YouTube Data API v3 nao fornece historico diario.",
    "Relacao views/inscritos: depende da contagem de inscritos do canal (que pode estar indisponivel ou defasada); videos recomendados pelo algoritmo inflam a razao sem garantir retencao.",
    "Recencia do conteudo: assume que videos mais novos refletem melhor a demanda atual, mas pode subvalorizar conteudos infantis perenes (evergreen) de cauda longa.",
    "Consistencia entre videos do mesmo tema: exige ao menos 2 videos com visualizacoes e e sensivel a amostras pequenas ou agrupamento tematico imperfeito.",
    "Concentracao de concorrentes (HHI por numero de videos): mede apenas a distribuicao na amostra coletada, nao a participacao real de audiencia nem a forca de marca dos canais.",
    "Potencial de recorrencia do tema: baseado em quantidade de videos observados e marcadores textuais heuristicos (ex.: episodio, rotina); nao substitui validacao editorial nem retencao por episodio.",
    "Associacao tematica por keyword: palavras-chave da pesquisa funcionam como agrupamento inicial (podendo associar o mesmo video a multiplos temas sem duplica-lo na amostra), nao como classificacao semantica definitiva.",
    "OpportunityScore e classificacoes de mercado: sao heuristicas preliminares e configuraveis; ausencia de dados permanece N/D e nao deve ser lida como desempenho baixo ou alto.",
)


def _format_br_float(value: float, decimals: int = 2) -> str:
    return f"{value:,.{decimals}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _score_views_volume(view_count: int) -> float:
    """Pontua popularidade absoluta (0..100) pelo total de visualizacoes."""
    if view_count >= 500_000:
        return 100.0
    if view_count >= 200_000:
        return 75.0 + ((view_count - 200_000) / 300_000) * 25.0
    if view_count >= 50_000:
        return 45.0 + ((view_count - 50_000) / 150_000) * 30.0
    if view_count >= 10_000:
        return 20.0 + ((view_count - 10_000) / 40_000) * 25.0
    return (view_count / 10_000) * 20.0


def _score_views_per_day(views_per_day: float) -> float:
    """Pontuacao linear limitada em 0..100 para velocidade diaria de visualizacoes."""
    if views_per_day >= 15_000:
        return 100.0
    if views_per_day >= 5_000:
        return 70.0 + ((views_per_day - 5_000) / 10_000) * 30.0
    if views_per_day >= 1_000:
        return 40.0 + ((views_per_day - 1_000) / 4_000) * 30.0
    return (views_per_day / 1_000) * 40.0


def _score_views_to_subs(ratio: float) -> float:
    """Pontuacao linear limitada em 0..100 para alcance relativo aos inscritos."""
    if ratio >= 2.0:
        return 100.0
    if ratio >= 1.0:
        return 70.0 + (ratio - 1.0) * 30.0
    if ratio >= 0.3:
        return 35.0 + ((ratio - 0.3) / 0.7) * 35.0
    return (ratio / 0.3) * 35.0


def _score_freshness(age_days: int) -> float:
    """Favorece sinais recentes sem descartar videos de cauda longa."""
    if age_days <= 14:
        return 100.0
    if age_days <= 45:
        return 75.0
    if age_days <= 120:
        return 45.0
    return 20.0


def _compute_consistency_score(views_per_day_values: list[float]) -> float | None:
    """Mede consistencia de desempenho (0..100) via coeficiente de variacao."""
    if len(views_per_day_values) < 2:
        return None
    mean_vpd = statistics.fmean(views_per_day_values)
    if mean_vpd <= 0:
        return None
    std_vpd = statistics.pstdev(views_per_day_values)
    cv = std_vpd / mean_vpd
    # CV >= 1.5 indica dispersao extrema (ex.: pico viral isolado).
    return round(max(0.0, min(100.0, (1.0 - min(cv, 1.5) / 1.5) * 100.0)), 1)


def _compute_hhi_concentration(channel_ids: list[str]) -> float | None:
    """Calcula indice HHI (0..1) da concentracao de videos por canal na amostra.

    Requer ao menos 2 videos para evitar interpretar amostra unitaria como monopolio.
    """
    total = len(channel_ids)
    if total < 2:
        return None
    counts = Counter(channel_ids)
    hhi = sum((count / total) ** 2 for count in counts.values())
    return round(hhi, 3)


def _compute_recurrence_score(videos: list[Video], valid_count: int) -> float | None:
    """Estima potencial estrutural de recorrencia do tema (0..100)."""
    if valid_count == 0:
        return None

    volume_component = min(valid_count / 3.0, 1.0) * 60.0
    marker_hits: set[str] = set()
    for video in videos:
        tokens = set()
        for raw_text in (video.title, " ".join(video.tags), video.category or ""):
            cleaned = "".join(ch.lower() if ch.isalnum() else " " for ch in raw_text)
            tokens.update(cleaned.split())
        marker_hits.update(tokens & _RECURRENCE_MARKERS)

    # Ate 3 marcadores distintos completam o componente editorial (40 pontos).
    marker_component = min(len(marker_hits) / 3.0, 1.0) * 40.0
    return round(volume_component + marker_component, 1)


def _compute_differentiation_score(
    *,
    valid_video_count: int,
    unique_channel_count: int,
    hhi: float | None,
    theme_demand_score: float | None,
    is_isolated_spike: bool,
) -> float | None:
    """Estima oportunidade de diferenciacao (0..100) evitando inferencia sem amostra."""
    if valid_video_count < 2 or theme_demand_score is None or is_isolated_spike:
        return None

    if unique_channel_count <= 1:
        base = 85.0
    elif unique_channel_count == 2:
        base = 70.0
    elif unique_channel_count == 3:
        base = 45.0
    else:
        base = 25.0

    # Mercado muito pulverizado com varios canais sugere disputa intensa.
    if hhi is not None and unique_channel_count >= 3 and hhi <= 0.35:
        base -= 10.0
    # Poucos concorrentes com demanda moderada reforca espaco para posicionamento original.
    elif unique_channel_count <= 2 and 40.0 <= theme_demand_score < 75.0:
        base += 5.0

    return round(max(0.0, min(100.0, base)), 1)


def _detect_isolated_spike(views_per_day_values: list[float]) -> bool:
    """Identifica quando um unico video viral distorce a amostra do tema."""
    if len(views_per_day_values) < 2:
        return False
    median_vpd = statistics.median(views_per_day_values)
    max_vpd = max(views_per_day_values)
    if median_vpd <= 0:
        return max_vpd > 0
    return (max_vpd / median_vpd) >= 5.0


def _resolve_theme_keys(video: Video) -> tuple[str, ...]:
    if video.is_synthetic and video.theme:
        return (video.theme,)
    if video.matched_keywords:
        return tuple(dict.fromkeys(keyword.strip().lower() for keyword in video.matched_keywords if keyword.strip()))
    if video.theme:
        return (video.theme,)
    if video.category:
        return (video.category.strip().lower(),)
    return ("unclassified",)


class HeuristicAnalyzer(BaseAnalyzer):
    """Avalia videos e temas separando demanda, desempenho, diferenciacao e series.

    Todas as dimensoes dependentes de metricas ausentes permanecem ``None``;
    pesos configuraveis sao renormalizados apenas sobre dimensoes observadas e
    coberturas abaixo de ``min_data_coverage`` resultam em ``insufficient_data``.
    """

    def __init__(
        self,
        reference_time: datetime | None = None,
        *,
        weights: OpportunityWeights | None = None,
        min_data_coverage: float = 0.50,
    ) -> None:
        if reference_time is None:
            self._reference_time = datetime.now(timezone.utc)
        else:
            if reference_time.tzinfo is None or reference_time.utcoffset() is None:
                raise AnalysisError("reference_time deve incluir fuso horario (timezone-aware).")
            self._reference_time = reference_time.astimezone(timezone.utc)

        if not (0.0 < min_data_coverage <= 1.0):
            raise AnalysisError("min_data_coverage deve estar no intervalo (0, 1].")

        self._weights = OpportunityWeights() if weights is None else weights
        self._min_data_coverage = min_data_coverage

    @property
    def reference_time(self) -> datetime:
        """Instante UTC utilizado como base para calculo da idade dos videos."""
        return self._reference_time

    @property
    def weights(self) -> OpportunityWeights:
        """Pesos configurados para composicao do ``OpportunityScore``."""
        return self._weights

    def _analyze_video(self, video: Video, channel: Channel | None) -> VideoAnalysis:
        delta = self._reference_time - video.published_at
        if delta.total_seconds() < 0:
            raise AnalysisError(
                f"Video '{video.video_id}' possui published_at no futuro em relacao a reference_time."
            )

        age_days = delta.days
        effective_days = max(age_days, 1)
        recency_score = _score_freshness(age_days)
        theme_keys = _resolve_theme_keys(video)
        theme_key = theme_keys[0]
        rationale: list[str] = []

        if age_days == 0:
            rationale.append(
                "Video com menos de 24h; denominador minimo de 1 dia aplicado para evitar divisao por zero."
            )

        if video.view_count is None:
            rationale.append(
                "Visualizacoes indisponiveis na fonte; popularidade e desempenho relativo nao avaliados."
            )
            return VideoAnalysis(
                video=video,
                channel=channel,
                view_count=None,
                age_days=age_days,
                views_per_day=None,
                views_to_subscribers_ratio=None,
                recency_score=recency_score,
                popularity_score=None,
                relative_performance_score=None,
                opportunity_level=OpportunityLevel.INSUFFICIENT_DATA,
                opportunity_score=None,
                theme_key=theme_key,
                theme_keys=theme_keys,
                rationale=tuple(rationale),
            )

        views_per_day = round(video.view_count / effective_days, 2)
        popularity_score = round(
            0.55 * _score_views_per_day(views_per_day)
            + 0.45 * _score_views_volume(video.view_count),
            1,
        )

        views_to_subs: float | None = None
        relative_performance_score: float | None = None
        if channel is not None and channel.subscriber_count is not None and channel.subscriber_count > 0:
            views_to_subs = round(video.view_count / channel.subscriber_count, 3)
            relative_performance_score = round(_score_views_to_subs(views_to_subs), 1)
        elif channel is None:
            rationale.append("Dados do canal indisponiveis; desempenho relativo nao calculado.")
        else:
            rationale.append(
                "Contagem de inscritos indisponivel ou zero; desempenho relativo nao calculado."
            )

        # Escore preliminar individual mantido separado da avaliacao de tema.
        vpd_score = _score_views_per_day(views_per_day)
        if relative_performance_score is not None:
            opportunity_score = round(
                0.50 * vpd_score + 0.30 * relative_performance_score + 0.20 * recency_score,
                1,
            )
        else:
            opportunity_score = round(0.70 * vpd_score + 0.30 * recency_score, 1)

        if opportunity_score >= 70.0:
            opportunity_level = OpportunityLevel.HIGH
            rationale.append("Popularidade/ritmo fortes no nivel individual (sinal preliminar).")
        elif opportunity_score >= 45.0:
            opportunity_level = OpportunityLevel.MEDIUM
            rationale.append("Desempenho individual moderado; exige comparacao no nivel do tema.")
        else:
            opportunity_level = OpportunityLevel.LOW
            rationale.append("Baixa tracao individual segundo os criterios heuristicos iniciais.")

        if views_per_day >= 10_000:
            rationale.append(
                f"Velocidade diaria elevada ({_format_br_float(views_per_day)} views/dia)."
            )
        if views_to_subs is not None and views_to_subs >= 1.5:
            rationale.append(
                f"Desempenho acima da base de inscritos ({_format_br_float(views_to_subs)}x)."
            )

        return VideoAnalysis(
            video=video,
            channel=channel,
            view_count=video.view_count,
            age_days=age_days,
            views_per_day=views_per_day,
            views_to_subscribers_ratio=views_to_subs,
            recency_score=recency_score,
            popularity_score=popularity_score,
            relative_performance_score=relative_performance_score,
            opportunity_level=opportunity_level,
            opportunity_score=opportunity_score,
            theme_key=theme_key,
            theme_keys=theme_keys,
            rationale=tuple(rationale),
        )

    def _evaluate_theme(self, theme: str, items: list[VideoAnalysis]) -> ThemeOpportunity:
        valid_items = [item for item in items if item.views_per_day is not None]
        valid_vpds = [item.views_per_day for item in valid_items if item.views_per_day is not None]
        rel_scores = [
            item.relative_performance_score
            for item in valid_items
            if item.relative_performance_score is not None
        ]
        ratios = [
            item.views_to_subscribers_ratio
            for item in valid_items
            if item.views_to_subscribers_ratio is not None
        ]
        valid_channel_ids = [item.video.channel_id for item in valid_items]
        unique_channel_count = len(set(valid_channel_ids))

        rationale: list[str] = []
        limitations: list[str] = []

        if not valid_items:
            rationale.append(
                "Nenhum video do tema possui visualizacoes disponiveis; nenhuma nota foi inferida."
            )
            limitations.append(
                "Ausencia de dados de visualizacao impede avaliar demanda, consistencia, diferenciacao e series."
            )
            opportunity = OpportunityScore(
                overall_score=None,
                theme_demand_score=None,
                differentiation_score=None,
                series_potential_score=None,
                relative_performance_score=None,
                weights_used=self._weights,
                available_weight_coverage=0.0,
                primary_classification=MarketClassification.INSUFFICIENT_DATA,
                classifications=(MarketClassification.INSUFFICIENT_DATA,),
                criteria_notes=("Cobertura de dados 0%; classificacao mantida como insufficient_data.",),
            )
            return ThemeOpportunity(
                theme=theme,
                video_count=len(items),
                valid_video_count=0,
                unique_channel_count=0,
                median_views_per_day=None,
                median_views_to_subscribers_ratio=None,
                avg_recency_score=None,
                theme_consistency_score=None,
                competitor_concentration=None,
                theme_recurrence_score=None,
                is_isolated_spike=False,
                opportunity=opportunity,
                rationale=tuple(rationale),
                limitations=tuple(limitations),
            )

        median_vpd = round(statistics.median(valid_vpds), 2)
        median_ratio = round(statistics.median(ratios), 3) if ratios else None
        avg_recency = round(statistics.fmean(item.recency_score for item in valid_items), 1)
        consistency_score = _compute_consistency_score(valid_vpds)
        hhi = _compute_hhi_concentration(valid_channel_ids)
        recurrence_score = _compute_recurrence_score(
            [item.video for item in items], len(valid_items)
        )
        is_isolated_spike = _detect_isolated_spike(valid_vpds)

        # Demanda do tema usa mediana (robusta a virais isolados) + recencia media.
        theme_demand_score = round(
            0.75 * _score_views_per_day(median_vpd) + 0.25 * avg_recency, 1
        )
        relative_perf_score = round(statistics.fmean(rel_scores), 1) if rel_scores else None
        differentiation_score = _compute_differentiation_score(
            valid_video_count=len(valid_items),
            unique_channel_count=unique_channel_count,
            hhi=hhi,
            theme_demand_score=theme_demand_score,
            is_isolated_spike=is_isolated_spike,
        )

        # Potencial de serie exige consistencia observada (>= 2 videos) e recorrencia.
        series_potential_score: float | None = None
        if consistency_score is not None and recurrence_score is not None:
            series_potential_score = round(
                0.55 * consistency_score + 0.45 * recurrence_score, 1
            )

        if len(valid_items) < 2:
            limitations.append(
                "Amostra com apenas 1 video valido: consistencia, concentracao (HHI), diferenciacao e potencial de serie nao calculados."
            )
        if relative_perf_score is None:
            limitations.append(
                "Sem contagem de inscritos nos canais do tema: dimensao de desempenho relativo excluida do escore composto."
            )
        if len(valid_items) < len(items):
            missing = len(items) - len(valid_items)
            limitations.append(
                f"{missing} video(s) do tema sem visualizacoes foram excluidos das medias sem imputacao de zero."
            )

        # Composicao ponderada apenas sobre dimensoes realmente disponiveis.
        dimension_entries = (
            ("theme_demand", self._weights.theme_demand, theme_demand_score),
            ("differentiation", self._weights.differentiation, differentiation_score),
            ("series_potential", self._weights.series_potential, series_potential_score),
            ("relative_performance", self._weights.relative_performance, relative_perf_score),
        )
        available_weight = sum(weight for _, weight, value in dimension_entries if value is not None)
        coverage = round(available_weight / self._weights.total, 3)

        criteria_notes: list[str] = []
        if coverage < self._min_data_coverage or math.isclose(available_weight, 0.0):
            overall_score = None
            criteria_notes.append(
                f"Cobertura de pesos disponiveis ({coverage * 100:.0f}%) abaixo do minimo "
                f"({self._min_data_coverage * 100:.0f}%); escore composto omitido."
            )
        else:
            weighted_sum = sum(
                weight * value for _, weight, value in dimension_entries if value is not None
            )
            overall_score = round(weighted_sum / available_weight, 1)
            used_names = [name for name, _, value in dimension_entries if value is not None]
            criteria_notes.append(
                f"Cobertura de pesos: {coverage * 100:.0f}% (dimensoes usadas: {', '.join(used_names)})."
            )

        # Regras explicitas de classificacao de mercado.
        classifications: list[MarketClassification] = []
        if is_isolated_spike:
            rationale.append(
                "Pico viral isolado detectado: o melhor video supera em >= 5x a mediana diaria do tema; nao representa tendencia consistente."
            )
            limitations.append(
                "Evidencia distorcida por um unico video fora da curva; classificacoes de serie ou lacuna bloqueadas."
            )

        if overall_score is None or (len(valid_items) < 2 and theme_demand_score < 70.0):
            classifications.append(MarketClassification.INSUFFICIENT_DATA)
            rationale.append(
                "Dados insuficientes para sustentar uma classificacao confiavel de oportunidade."
            )
        elif is_isolated_spike and theme_demand_score < 45.0:
            classifications.append(MarketClassification.INSUFFICIENT_DATA)
            rationale.append(
                "Demanda mediana baixa apos isolar o pico viral; evidencia insuficiente de tendencia."
            )
        else:
            if (
                series_potential_score is not None
                and consistency_score is not None
                and recurrence_score is not None
                and not is_isolated_spike
                and consistency_score >= 65.0
                and recurrence_score >= 65.0
                and series_potential_score >= 70.0
            ):
                classifications.append(MarketClassification.SERIES_POTENTIAL)
                rationale.append(
                    "Desempenho consistente entre episodios e marcadores de recorrencia indicam potencial de serie."
                )

            if (
                differentiation_score is not None
                and not is_isolated_spike
                and theme_demand_score >= 45.0
                and differentiation_score >= 65.0
            ):
                classifications.append(MarketClassification.MARKET_GAP)
                rationale.append(
                    "Demanda validada combinada com baixa densidade de concorrentes sugere lacuna de mercado."
                )

            if theme_demand_score >= 70.0 and not is_isolated_spike:
                classifications.append(MarketClassification.HIGH_DEMAND)
                if differentiation_score is not None and differentiation_score < 45.0:
                    rationale.append(
                        "Demanda alta, porem com concorrencia elevada/saturacao na amostra observada."
                    )
                else:
                    rationale.append("Forte demanda mediana no tema segundo a amostra analisada.")

            if not classifications:
                classifications.append(MarketClassification.INSUFFICIENT_DATA)
                rationale.append(
                    "Os indicadores atuais nao atingem criterios claros de alta demanda, lacuna ou serie."
                )

        primary = classifications[0]
        criteria_notes.append(
            f"Pesos base: demanda={self._weights.theme_demand:.2f}, "
            f"diferenciacao={self._weights.differentiation:.2f}, "
            f"series={self._weights.series_potential:.2f}, "
            f"desempenho_relativo={self._weights.relative_performance:.2f}."
        )

        opportunity = OpportunityScore(
            overall_score=overall_score,
            theme_demand_score=theme_demand_score,
            differentiation_score=differentiation_score,
            series_potential_score=series_potential_score,
            relative_performance_score=relative_perf_score,
            weights_used=self._weights,
            available_weight_coverage=coverage,
            primary_classification=primary,
            classifications=tuple(classifications),
            criteria_notes=tuple(criteria_notes),
        )

        return ThemeOpportunity(
            theme=theme,
            video_count=len(items),
            valid_video_count=len(valid_items),
            unique_channel_count=unique_channel_count,
            median_views_per_day=median_vpd,
            median_views_to_subscribers_ratio=median_ratio,
            avg_recency_score=avg_recency,
            theme_consistency_score=consistency_score,
            competitor_concentration=hhi,
            theme_recurrence_score=recurrence_score,
            is_isolated_spike=is_isolated_spike,
            opportunity=opportunity,
            rationale=tuple(rationale),
            limitations=tuple(limitations),
        )

    def analyze(
        self,
        query: ResearchQuery,
        collection: CollectionResult,
    ) -> ResearchReport:
        """Executa analise individual de videos e avaliacao de oportunidades por tema."""
        try:
            channel_by_id = {channel.channel_id: channel for channel in collection.channels}
            analyses = [
                self._analyze_video(video, channel_by_id.get(video.channel_id))
                for video in collection.videos
            ]

            grouped: dict[str, list[VideoAnalysis]] = defaultdict(list)
            for item in analyses:
                for t_key in item.theme_keys:
                    grouped[t_key].append(item)

            theme_opportunities = [
                self._evaluate_theme(theme, items) for theme, items in grouped.items()
            ]
        except AnalysisError:
            raise
        except Exception as exc:
            raise AnalysisError(f"Erro inesperado durante a analise heuristica: {exc}") from exc

        analyses.sort(
            key=lambda item: (
                _LEVEL_RANK[item.opportunity_level],
                item.opportunity_score if item.opportunity_score is not None else -1.0,
                item.views_per_day if item.views_per_day is not None else -1.0,
            ),
            reverse=True,
        )

        theme_opportunities.sort(
            key=lambda t: (
                _CLASSIFICATION_PRIORITY[t.opportunity.primary_classification],
                t.opportunity.overall_score if t.opportunity.overall_score is not None else -1.0,
                t.opportunity.theme_demand_score
                if t.opportunity.theme_demand_score is not None
                else -1.0,
            ),
            reverse=True,
        )

        high_count = sum(1 for a in analyses if a.opportunity_level is OpportunityLevel.HIGH)
        medium_count = sum(1 for a in analyses if a.opportunity_level is OpportunityLevel.MEDIUM)
        low_count = sum(1 for a in analyses if a.opportunity_level is OpportunityLevel.LOW)
        insufficient_count = sum(
            1 for a in analyses if a.opportunity_level is OpportunityLevel.INSUFFICIENT_DATA
        )

        theme_counts = Counter(t.opportunity.primary_classification.value for t in theme_opportunities)

        summary_notes = (
            f"Amostra analisada: {len(analyses)} videos unicos em {len(collection.channels)} canais e {len(theme_opportunities)} associacoes tematicas.",
            (
                f"Distribuicao de videos (preliminar): {high_count} alta, "
                f"{medium_count} media, {low_count} baixa, "
                f"{insufficient_count} com dados insuficientes."
            ),
            (
                "Classificacao principal dos temas: "
                f"high_demand={theme_counts.get('high_demand', 0)}, "
                f"market_gap={theme_counts.get('market_gap', 0)}, "
                f"series_potential={theme_counts.get('series_potential', 0)}, "
                f"insufficient_data={theme_counts.get('insufficient_data', 0)}."
            ),
        )
        methodology_notes = (
            "Analise heuristica deterministica e configuravel (sem modelos de IA externos).",
            "Dimensoes avaliadas separadamente: popularidade do video, desempenho relativo, demanda pelo tema, oportunidade de diferenciacao e potencial de series.",
            "Demanda por tema usa mediana de views_per_day para reduzir distorcao causada por videos virais isolados.",
            "views_per_day representa apenas a media acumulada desde a publicacao, nao crescimento diario observado.",
            "Um mesmo video encontrado por multiplas keywords participa de todas as associacoes tematicas sem ser duplicado na lista consolidada.",
            "Ausencia de dados permanece N/D (None) e nunca e tratada como desempenho baixo ou alto; escores compostos so sao gerados quando a cobertura de pesos atinge o minimo configurado.",
        )

        logger.info(
            "Analise concluida: %d videos, %d temas (series=%d, gap=%d, demanda=%d, insuf=%d).",
            len(analyses),
            len(theme_opportunities),
            theme_counts.get("series_potential", 0),
            theme_counts.get("market_gap", 0),
            theme_counts.get("high_demand", 0),
            theme_counts.get("insufficient_data", 0),
        )

        return ResearchReport(
            query=query,
            generated_at=self._reference_time,
            data_source=collection.source,
            is_synthetic=collection.is_synthetic,
            channels=collection.channels,
            analyses=tuple(analyses),
            theme_opportunities=tuple(theme_opportunities),
            summary_notes=summary_notes,
            methodology_notes=methodology_notes,
            indicator_limitations=INDICATOR_LIMITATIONS,
            collected_at=collection.collected_at,
            collected_at_min=collection.collected_at_min,
            collected_at_max=collection.collected_at_max,
            cache_status=collection.cache_status,
            search_calls_used=collection.search_calls_used,
            general_quota_used=collection.general_quota_used,
            cache_hits=collection.cache_hits,
            is_sample=collection.is_sample,
            sampling_notes=collection.sampling_notes,
        )
