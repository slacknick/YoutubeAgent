"""Ponto de entrada CLI para execucao local do YouTube Researcher."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from datetime import datetime, timezone
import logging
import json
import sqlite3
from pathlib import Path
import sys

from kids_agents.agents.youtube_researcher.analyzers import HeuristicAnalyzer
from kids_agents.agents.youtube_researcher.collectors import (
    BaseCollector,
    DualBucketQuotaTracker,
    MockCollector,
    YouTubeDataCollector,
    YouTubeDiskCache,
)
from kids_agents.agents.youtube_researcher.pipeline import YouTubeResearcherPipeline
from kids_agents.agents.youtube_researcher.reporters import MarkdownReporter
from kids_agents.agents.youtube_researcher.persistence import SQLiteHistoryStore
from kids_agents.agents.youtube_researcher.schemas import ResearchQuery
from kids_agents.core.config import AppConfig, load_config
from kids_agents.core.exceptions import ConfigurationError, KidsAgentsError
from kids_agents.core.logging_config import configure_logging

DEFAULT_KEYWORDS = ("animation", "song", "story", "preschool")

logger = logging.getLogger(__name__)


def _parse_iso_datetime(raw: str | None) -> datetime | None:
    if raw is None:
        return None
    normalized = raw.strip()
    if not normalized:
        return None
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def build_parser() -> argparse.ArgumentParser:
    """Cria o parser de argumentos da CLI."""
    parser = argparse.ArgumentParser(
        prog="youtube-researcher",
        description=(
            "Executa o agente YouTube Researcher usando dados ficticios (mock) "
            "ou YouTube Data API v3 (youtube)."
        ),
    )
    parser.add_argument(
        "--source",
        choices=("mock", "youtube"),
        default="mock",
        help="Fonte de coleta: 'mock' (padrao, offline) ou 'youtube' (API v3).",
    )
    parser.add_argument(
        "--keywords",
        nargs="+",
        default=list(DEFAULT_KEYWORDS),
        help="Palavras-chave da pesquisa (uma busca search.list por keyword na API).",
    )
    parser.add_argument(
        "--max-results",
        type=int,
        default=25,
        help="Numero maximo de videos por palavra-chave.",
    )
    parser.add_argument(
        "--order",
        choices=("relevance", "date", "viewCount"),
        default="relevance",
        help="Ordenacao utilizada no search.list.",
    )
    parser.add_argument(
        "--published-after",
        type=str,
        default=None,
        help="Inicio da janela de publicacao em ISO 8601 (ex.: 2026-10-01T00:00:00Z).",
    )
    parser.add_argument(
        "--published-before",
        type=str,
        default=None,
        help="Fim da janela de publicacao em ISO 8601 (ex.: 2026-12-21T00:00:00Z).",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Desabilita leitura e gravação do cache local ao usar --source youtube.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Caminho do arquivo Markdown de saida (opcional).",
    )
    parser.add_argument(
        "--print-report",
        action="store_true",
        help="Imprime o relatorio Markdown no stdout apos a execucao.",
    )
    parser.add_argument("--database", type=Path, default=None, help="Caminho do banco SQLite (padrão: data/youtube_research.db).")
    history = parser.add_mutually_exclusive_group()
    history.add_argument("--list-runs", action="store_true", help="Lista execuções armazenadas no histórico.")
    history.add_argument("--video-history", metavar="VIDEO_ID", help="Mostra snapshots históricos de um vídeo.")
    history.add_argument("--topic-history", metavar="KEYWORD", help="Mostra pontuações históricas de um tema/keyword.")
    return parser


def _build_collector(source: str, config: AppConfig, *, use_cache: bool) -> BaseCollector:
    if source == "mock":
        return MockCollector()
    if not config.youtube_api_key:
        raise ConfigurationError(
            "YOUTUBE_API_KEY nao configurada no ambiente. Defina-a antes de usar --source youtube."
        )
    cache = YouTubeDiskCache(
        config.youtube_cache_dir,
        search_ttl_seconds=config.youtube_search_cache_ttl_seconds,
        videos_ttl_seconds=config.youtube_videos_cache_ttl_seconds,
        channels_ttl_seconds=config.youtube_channels_cache_ttl_seconds,
    )
    quota_tracker = DualBucketQuotaTracker(
        config.youtube_quota_state_path,
        search_max_calls_per_run=config.search_max_calls_per_run,
        search_daily_call_limit=config.search_daily_call_limit,
        general_max_quota_per_run=config.youtube_max_general_quota_per_run,
        general_daily_quota_limit=config.youtube_daily_general_quota_limit,
    )
    return YouTubeDataCollector(
        config.youtube_api_key,
        cache=cache,
        quota_tracker=quota_tracker,
        timeout_seconds=config.youtube_request_timeout_seconds,
        use_cache=use_cache,
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Executa a CLI e retorna o codigo de saida do processo."""
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        config = load_config()
        configure_logging(config.log_level)
        database_path = args.database or config.youtube_research_db_path
        history_store = SQLiteHistoryStore(database_path)
        if args.list_runs or args.video_history or args.topic_history:
            if args.list_runs:
                records = history_store.list_runs()
            elif args.video_history:
                records = history_store.video_history(args.video_history)
            else:
                records = history_store.topic_history(args.topic_history)
            print(json.dumps(records, ensure_ascii=False, indent=2))
            return 0

        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        prefix = "mock_research" if args.source == "mock" else "youtube_research"
        output_path = (
            args.output
            if args.output is not None
            else config.reports_dir / f"{prefix}_{timestamp}.md"
        )

        query = ResearchQuery(
            keywords=tuple(args.keywords),
            country=config.target_country,
            language=config.target_language,
            target_age_min=config.target_age_min,
            target_age_max=config.target_age_max,
            max_results=args.max_results,
            segment=config.target_segment,
            order=args.order,
            published_after=_parse_iso_datetime(args.published_after),
            published_before=_parse_iso_datetime(args.published_before),
        )

        collector = _build_collector(args.source, config, use_cache=not args.no_cache)
        pipeline = YouTubeResearcherPipeline(
            collector=collector,
            analyzer=HeuristicAnalyzer(),
            reporter=MarkdownReporter(),
            history_store=history_store,
        )
        result = pipeline.run(query, output_path=output_path)

        if args.print_report:
            print(result.rendered_report)
        else:
            logger.info("Relatorio gerado em: %s", result.output_path)
        return 0
    except (KidsAgentsError, ValueError, sqlite3.Error) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
