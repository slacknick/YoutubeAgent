"""Orquestrador do fluxo coleta -> analise -> geracao de relatorio."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import logging
from pathlib import Path

from kids_agents.agents.youtube_researcher.analyzers.base import BaseAnalyzer
from kids_agents.agents.youtube_researcher.collectors.base import BaseCollector, CollectionResult
from kids_agents.agents.youtube_researcher.reporters.base import BaseReporter
from kids_agents.agents.youtube_researcher.schemas import ResearchQuery, ResearchReport
from kids_agents.agents.youtube_researcher.persistence.history import AnalysisHistoryStore
from kids_agents.core.exceptions import (
    AnalysisError,
    CollectionError,
    ReportGenerationError,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class PipelineResult:
    """Saida consolidada da execucao do pipeline do YouTube Researcher."""

    report: ResearchReport
    rendered_report: str
    output_path: Path | None = None
    run_id: str | None = None


class YouTubeResearcherPipeline:
    """Integra coletor, analisador e gerador de relatorios via interfaces abstratas."""

    def __init__(
        self,
        collector: BaseCollector,
        analyzer: BaseAnalyzer,
        reporter: BaseReporter,
        history_store: AnalysisHistoryStore | None = None,
    ) -> None:
        self._collector = collector
        self._analyzer = analyzer
        self._reporter = reporter
        self._history_store = history_store

    def run(
        self,
        query: ResearchQuery,
        *,
        output_path: Path | None = None,
    ) -> PipelineResult:
        """Executa sequencialmente coleta, analise e renderizacao do relatorio.

        Args:
            query: Parametros da pesquisa de mercado.
            output_path: Caminho opcional onde o relatorio renderizado sera gravado.

        Returns:
            ``PipelineResult`` contendo o relatorio estruturado, texto e caminho salvo.

        Raises:
            CollectionError: Se a etapa de coleta falhar.
            AnalysisError: Se a etapa de analise falhar.
            ReportGenerationError: Se a geracao ou salvamento do relatorio falhar.
        """
        logger.info(
            "Iniciando pipeline YouTube Researcher (fonte=%s, palavras_chave=%s).",
            self._collector.source_name,
            list(query.keywords),
        )
        started_at = datetime.now(timezone.utc)
        run_id = (
            self._history_store.start_run(query, self._collector.source_name, started_at)
            if self._history_store is not None else None
        )

        collection: CollectionResult | None = None

        def mark_failed(exc: Exception) -> None:
            if self._history_store is not None and run_id is not None:
                self._history_store.fail_run(
                    run_id, datetime.now(timezone.utc), f"{type(exc).__name__}: {exc}", collection
                )

        try:
            collection = self._collector.collect(query)
        except CollectionError:
            mark_failed(CollectionError("collection failed"))
            logger.exception("Falha prevista na etapa de coleta.")
            raise
        except Exception as exc:
            mark_failed(exc)
            logger.exception("Erro inesperado na etapa de coleta.")
            raise CollectionError(f"Erro inesperado na coleta: {exc}") from exc

        try:
            report = self._analyzer.analyze(query, collection)
        except AnalysisError:
            mark_failed(AnalysisError("analysis failed"))
            logger.exception("Falha prevista na etapa de analise.")
            raise
        except Exception as exc:
            mark_failed(exc)
            logger.exception("Erro inesperado na etapa de analise.")
            raise AnalysisError(f"Erro inesperado na analise: {exc}") from exc

        try:
            rendered_report = self._reporter.render(report)
        except ReportGenerationError:
            mark_failed(ReportGenerationError("report failed"))
            logger.exception("Falha prevista na renderizacao do relatorio.")
            raise
        except Exception as exc:
            mark_failed(exc)
            logger.exception("Erro inesperado na renderizacao do relatorio.")
            raise ReportGenerationError(
                f"Erro inesperado ao renderizar relatorio: {exc}"
            ) from exc

        saved_path: Path | None = None
        if output_path is not None:
            saved_path = Path(output_path)
            try:
                saved_path.parent.mkdir(parents=True, exist_ok=True)
                saved_path.write_text(rendered_report, encoding="utf-8")
            except OSError as exc:
                mark_failed(exc)
                logger.exception("Falha ao salvar relatorio em '%s'.", saved_path)
                raise ReportGenerationError(
                    f"Nao foi possivel salvar o relatorio em '{saved_path}': {exc}"
                ) from exc
            logger.info("Relatorio salvo em '%s'.", saved_path)

        if self._history_store is not None and run_id is not None:
            try:
                self._history_store.complete_run(
                    run_id, query, collection, report, datetime.now(timezone.utc)
                )
            except Exception as exc:
                mark_failed(exc)
                from kids_agents.core.exceptions import PersistenceError
                raise PersistenceError(f"Falha ao persistir historico: {exc}") from exc

        logger.info(
            "Pipeline concluido com sucesso: %d videos analisados (dados_ficticios=%s).",
            report.total_videos,
            report.is_synthetic,
        )
        return PipelineResult(
            report=report,
            rendered_report=rendered_report,
            output_path=saved_path,
            run_id=run_id,
        )
