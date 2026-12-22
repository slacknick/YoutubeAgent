"""Excecoes de dominio compartilhadas pelo sistema de agentes."""


class KidsAgentsError(Exception):
    """Excecao base para erros previstos do sistema."""


class ConfigurationError(KidsAgentsError):
    """Erro ao carregar ou validar configuracoes e variaveis de ambiente."""


class CollectionError(KidsAgentsError):
    """Erro ocorrido durante a coleta de dados de canais ou videos."""


class QuotaExceededError(CollectionError):
    """Erro levantado quando um limite de quota (execucao, diario ou API) e atingido."""


class AnalysisError(KidsAgentsError):
    """Erro ocorrido durante a analise de dados coletados."""


class ReportGenerationError(KidsAgentsError):
    """Erro ocorrido durante a geracao ou persistencia de relatorios."""


class PersistenceError(KidsAgentsError):
    """Erro ocorrido ao gravar ou consultar o historico de pesquisa."""
