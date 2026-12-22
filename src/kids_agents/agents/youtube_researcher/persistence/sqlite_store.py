"""Implementacao SQLite da persistencia historica."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
from contextlib import contextmanager
from importlib.resources import files
from uuid import uuid4

from kids_agents.agents.youtube_researcher.collectors.base import CollectionResult
from kids_agents.agents.youtube_researcher.schemas import ResearchQuery, ResearchReport

SCHEMA_VERSION = 2
ANALYSIS_FORMULA_VERSION = "heuristic_v1"


def _iso(value: datetime | None) -> str | None:
    return value.astimezone(timezone.utc).isoformat() if value else None


class SQLiteHistoryStore:
    """Store SQLite com migracoes transacionais e consultas de historico."""

    def __init__(self, path: str | Path = "data/youtube_research.db") -> None:
        self.path = Path(path)
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._migrate()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(str(self.path), timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @contextmanager
    def _connection(self):
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _migrate(self) -> None:
        migration_dir = files("kids_agents.agents.youtube_researcher.persistence").joinpath("migrations")
        with self._connection() as connection:
            connection.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)")
            current = connection.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations").fetchone()[0]
            if current > SCHEMA_VERSION:
                raise RuntimeError(
                    f"Banco usa schema mais novo ({current}) que esta versao do codigo ({SCHEMA_VERSION})."
                )
            for version in range(current + 1, SCHEMA_VERSION + 1):
                candidates = [
                    path for path in migration_dir.iterdir()
                    if path.name.startswith(f"{version:03d}_") and path.name.endswith(".sql")
                ]
                if len(candidates) != 1:
                    raise RuntimeError(f"Esperada uma migração SQL para versão {version}; encontradas {len(candidates)}.")
                sql = candidates[0].read_text(encoding="utf-8")
                for statement in sql.split(";"):
                    statement = statement.strip()
                    if not statement:
                        continue
                    column_add = re.fullmatch(
                        r"ALTER\s+TABLE\s+(\w+)\s+ADD\s+COLUMN\s+(\w+)\s+(.+)",
                        statement,
                        flags=re.IGNORECASE | re.DOTALL,
                    )
                    if column_add:
                        table_name, column_name, column_definition = column_add.groups()
                        existing = {
                            row["name"]
                            for row in connection.execute(f"PRAGMA table_info({table_name})")
                        }
                        if column_name not in existing:
                            connection.execute(
                                f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_definition}"
                            )
                    else:
                        unique_index = re.fullmatch(
                            r"CREATE\s+UNIQUE\s+INDEX\s+IF\s+NOT\s+EXISTS\s+(\w+)\s+ON\s+(\w+)\s*\(([^)]+)\)",
                            statement,
                            flags=re.IGNORECASE | re.DOTALL,
                        )
                        if unique_index:
                            index_name, table_name, columns = unique_index.groups()
                            desired_columns = tuple(part.strip() for part in columns.split(","))
                            equivalent_exists = False
                            for index in connection.execute(f"PRAGMA index_list({table_name})"):
                                if index["unique"]:
                                    index_columns = tuple(
                                        row["name"]
                                        for row in connection.execute(f"PRAGMA index_info({index['name']})")
                                    )
                                    if index_columns == desired_columns:
                                        equivalent_exists = True
                                        break
                            if not equivalent_exists:
                                connection.execute(statement)
                        else:
                            connection.execute(statement)
                connection.execute("INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)", (version, _iso(datetime.now(timezone.utc))))

    @staticmethod
    def _query_payload(query: ResearchQuery) -> str:
        return json.dumps({
            "keywords": query.keywords, "country": query.country, "language": query.language,
            "target_age_min": query.target_age_min, "target_age_max": query.target_age_max,
            "max_results": query.max_results, "segment": query.segment, "order": query.order,
            "published_after": _iso(query.published_after), "published_before": _iso(query.published_before),
        }, ensure_ascii=False, sort_keys=True)

    def start_run(self, query: ResearchQuery, source: str, started_at: datetime) -> str:
        run_id = str(uuid4())
        with self._connection() as connection:
            connection.execute(
                "INSERT INTO research_runs(run_id, started_at, status, region, language, query_json, source, is_synthetic) VALUES (?, ?, 'running', ?, ?, ?, ?, ?)",
                (run_id, _iso(started_at), query.country, query.language, self._query_payload(query), source, int(source == "mock")),
            )
        return run_id

    def fail_run(
        self, run_id: str, finished_at: datetime, error: str,
        collection: CollectionResult | None = None,
    ) -> None:
        with self._connection() as connection:
            if collection is None:
                connection.execute(
                    "UPDATE research_runs SET status='failed', finished_at=?, error_message=? WHERE run_id=? AND status='running'",
                    (_iso(finished_at), error[:1000], run_id),
                )
            else:
                connection.execute(
                    "UPDATE research_runs SET status='failed', finished_at=?, error_message=?, search_calls_used=?, general_quota_used=?, cache_hits=?, cache_status=? WHERE run_id=? AND status='running'",
                    (_iso(finished_at), error[:1000], collection.search_calls_used, collection.general_quota_used, collection.cache_hits, collection.cache_status, run_id),
                )

    def complete_run(self, run_id: str, query: ResearchQuery, collection: CollectionResult, report: ResearchReport, finished_at: datetime) -> None:
        with self._connection() as connection:
            with connection:
                run = connection.execute("SELECT status FROM research_runs WHERE run_id=?", (run_id,)).fetchone()
                if run is None:
                    raise ValueError(f"Execucao historica inexistente: {run_id}")
                if run["status"] == "completed":
                    return
                if run["status"] != "running":
                    raise ValueError(f"Execucao historica nao pode ser concluida (status={run['status']}).")

                for channel in collection.channels:
                    connection.execute(
                        "INSERT OR IGNORE INTO channels(channel_id,name,created_at,country,language,description,source,is_synthetic) VALUES (?,?,?,?,?,?,?,?)",
                        (channel.channel_id, channel.name, _iso(channel.created_at), channel.country, channel.language, channel.description, channel.source, int(channel.is_synthetic)),
                    )
                known_channel_ids = {channel.channel_id for channel in collection.channels}
                for video in collection.videos:
                    if video.channel_id not in known_channel_ids:
                        connection.execute(
                            "INSERT OR IGNORE INTO channels(channel_id,name,source,is_synthetic) VALUES (?,?,?,?)",
                            (video.channel_id, video.channel_id, video.source, int(video.is_synthetic)),
                        )
                    connection.execute(
                        "INSERT OR IGNORE INTO videos(video_id,channel_id,title,published_at,duration_seconds,tags_json,category,category_id,language,description,source,is_synthetic) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (video.video_id, video.channel_id, video.title, _iso(video.published_at), video.duration_seconds, json.dumps(video.tags, ensure_ascii=False), video.category, video.category_id, video.language, video.description, video.source, int(video.is_synthetic)),
                    )

                keyword_ids: dict[str, int] = {}
                topic_keywords: dict[str, tuple[str, ...]] = {}
                for item in report.theme_opportunities:
                    aliases = list(dict.fromkeys(
                        keyword
                        for analysis in report.analyses
                        if item.theme in analysis.theme_keys
                        for keyword in analysis.video.matched_keywords
                    ))
                    topic_keywords[item.theme] = tuple(dict.fromkeys((item.theme, *aliases)))
                names = list(dict.fromkeys((
                    *query.keywords,
                    *(name for names_for_topic in topic_keywords.values() for name in names_for_topic),
                )))
                for name in names:
                    connection.execute("INSERT OR IGNORE INTO keywords(keyword) VALUES (?)", (name,))
                    keyword_ids[name] = connection.execute("SELECT keyword_id FROM keywords WHERE keyword=?", (name,)).fetchone()[0]

                for result in collection.search_results:
                    if connection.execute("SELECT 1 FROM videos WHERE video_id=?", (result.video_id,)).fetchone():
                        connection.execute(
                            "INSERT OR IGNORE INTO search_results(run_id,keyword_id,video_id,position,searched_at,from_cache) VALUES (?,?,?,?,?,?)",
                            (run_id, keyword_ids[result.keyword], result.video_id, result.position, _iso(result.searched_at), int(result.from_cache)),
                        )

                video_by_id = {video.video_id: video for video in collection.videos}
                video_times = dict(collection.fresh_video_collected_at)
                cached_video_times = dict(collection.cached_video_collected_at)
                for video_id in (*collection.fresh_video_ids, *cached_video_times.keys()):
                    video = video_by_id[video_id]
                    from_cache = video_id in cached_video_times and video_id not in video_times
                    collected_at = (cached_video_times if from_cache else video_times).get(video_id, collection.collected_at or finished_at)
                    connection.execute(
                        "INSERT OR IGNORE INTO video_snapshots(video_id,run_id,collected_at,view_count,like_count,comment_count,from_cache) VALUES (?,?,?,?,?,?,?)",
                        (video_id, run_id, _iso(collected_at), video.view_count, video.like_count, video.comment_count, int(from_cache)),
                    )
                channel_by_id = {channel.channel_id: channel for channel in collection.channels}
                channel_times = dict(collection.fresh_channel_collected_at)
                cached_channel_times = dict(collection.cached_channel_collected_at)
                for channel_id in (*collection.fresh_channel_ids, *cached_channel_times.keys()):
                    channel = channel_by_id[channel_id]
                    from_cache = channel_id in cached_channel_times and channel_id not in channel_times
                    collected_at = (cached_channel_times if from_cache else channel_times).get(channel_id, collection.collected_at or finished_at)
                    connection.execute(
                        "INSERT OR IGNORE INTO channel_snapshots(channel_id,run_id,collected_at,subscriber_count,total_view_count,video_count,from_cache) VALUES (?,?,?,?,?,?,?)",
                        (channel_id, run_id, _iso(collected_at), channel.subscriber_count, channel.total_view_count, channel.video_count, int(from_cache)),
                    )

                for item in report.theme_opportunities:
                    score = item.opportunity
                    components = {
                        "theme_demand": score.theme_demand_score,
                        "differentiation": score.differentiation_score,
                        "series_potential": score.series_potential_score,
                        "relative_performance": score.relative_performance_score,
                        "weights": score.weights_used.as_dict(),
                    }
                    for topic_keyword in topic_keywords[item.theme]:
                        connection.execute(
                            "INSERT OR IGNORE INTO topic_scores(run_id,keyword_id,opportunity_score,classification,components_json,coverage,formula_version) VALUES (?,?,?,?,?,?,?)",
                            (run_id, keyword_ids[topic_keyword], score.overall_score, score.primary_classification.value, json.dumps(components, ensure_ascii=False, sort_keys=True), score.available_weight_coverage, ANALYSIS_FORMULA_VERSION),
                        )
                connection.execute(
                    "UPDATE research_runs SET status='completed', finished_at=?, search_calls_used=?, general_quota_used=?, cache_hits=?, cache_status=? WHERE run_id=? AND status='running'",
                    (_iso(finished_at), collection.search_calls_used, collection.general_quota_used, collection.cache_hits, collection.cache_status, run_id),
                )

    def list_runs(self, limit: int = 20) -> list[dict[str, object]]:
        with self._connection() as connection:
            return [dict(row) for row in connection.execute("SELECT run_id,started_at,finished_at,status,region,language,source,search_calls_used,general_quota_used,cache_hits FROM research_runs ORDER BY started_at DESC LIMIT ?", (limit,))]

    def video_history(self, video_id: str) -> list[dict[str, object]]:
        with self._connection() as connection:
            return [dict(row) for row in connection.execute("SELECT s.collected_at,s.view_count,s.like_count,s.comment_count,r.run_id,r.source FROM video_snapshots s JOIN research_runs r USING(run_id) WHERE s.video_id=? ORDER BY s.collected_at", (video_id,))]

    def topic_history(self, keyword: str) -> list[dict[str, object]]:
        with self._connection() as connection:
            return [dict(row) for row in connection.execute("SELECT r.started_at,t.opportunity_score,t.classification,t.components_json,t.coverage,t.formula_version FROM topic_scores t JOIN keywords k USING(keyword_id) JOIN research_runs r USING(run_id) WHERE k.keyword=? ORDER BY r.started_at", (keyword,))]
