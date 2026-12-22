"""Configuracao centralizada de logging compativel com terminal e Docker."""

from __future__ import annotations

import logging
import sys

VALID_LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})
DEFAULT_LOG_FORMAT = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
DEFAULT_DATE_FORMAT = "%Y-%m-%dT%H:%M:%S%z"


def configure_logging(level: str = "INFO", *, force: bool = False) -> logging.Logger:
    """Configura o logging da aplicacao direcionado para stdout.

    Args:
        level: Nivel de log desejado (DEBUG, INFO, WARNING, ERROR, CRITICAL).
        force: Quando ``True``, substitui handlers existentes no logger raiz.

    Returns:
        Logger principal do pacote ``kids_agents``.

    Raises:
        ValueError: Se o nivel informado nao for valido.
    """
    normalized_level = level.strip().upper()
    if normalized_level not in VALID_LOG_LEVELS:
        allowed = ", ".join(sorted(VALID_LOG_LEVELS))
        raise ValueError(
            f"Nivel de log invalido: {level!r}. Valores permitidos: {allowed}."
        )

    root_logger = logging.getLogger()
    if force or not root_logger.handlers:
        handler = logging.StreamHandler(stream=sys.stdout)
        formatter = logging.Formatter(
            fmt=DEFAULT_LOG_FORMAT,
            datefmt=DEFAULT_DATE_FORMAT,
        )
        handler.setFormatter(formatter)
        if force:
            root_logger.handlers.clear()
        root_logger.addHandler(handler)

    root_logger.setLevel(normalized_level)
    app_logger = logging.getLogger("kids_agents")
    app_logger.setLevel(normalized_level)
    return app_logger
