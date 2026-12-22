"""Interface abstrata para formatadores e exportadores de relatorios."""

from __future__ import annotations

from abc import ABC, abstractmethod

from kids_agents.agents.youtube_researcher.schemas import ResearchReport


class BaseReporter(ABC):
    """Contrato abstrato para geracao de relatorios a partir de ``ResearchReport``."""

    @abstractmethod
    def render(self, report: ResearchReport) -> str:
        """Converte um ``ResearchReport`` em representacao textual formatada.

        Args:
            report: Relatorio consolidado produzido pelo analisador.

        Returns:
            Conteudo formatado do relatorio.

        Raises:
            ReportGenerationError: Em caso de falha na formatacao.
        """
