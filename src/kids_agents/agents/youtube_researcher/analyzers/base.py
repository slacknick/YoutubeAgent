"""Interface abstrata para analisadores de mercado e oportunidades."""

from __future__ import annotations

from abc import ABC, abstractmethod

from kids_agents.agents.youtube_researcher.collectors.base import CollectionResult
from kids_agents.agents.youtube_researcher.schemas import ResearchQuery, ResearchReport


class BaseAnalyzer(ABC):
    """Contrato abstrato para componentes que analisam dados coletados."""

    @abstractmethod
    def analyze(
        self,
        query: ResearchQuery,
        collection: CollectionResult,
    ) -> ResearchReport:
        """Analisa canais e videos coletados e produz um ``ResearchReport``.

        Args:
            query: Parametros originais da pesquisa.
            collection: Resultado padronizado entregue pelo coletor.

        Returns:
            ``ResearchReport`` consolidado.

        Raises:
            AnalysisError: Em caso de dados invalidos ou falha durante a analise.
        """
