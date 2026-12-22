"""Testes historicos SQLite sem chamadas a servicos externos."""

from datetime import datetime, timezone
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import unittest
from contextlib import closing
from importlib.resources import files
from unittest.mock import patch

from kids_agents.agents.youtube_researcher.analyzers import HeuristicAnalyzer
from kids_agents.agents.youtube_researcher.collectors import BaseCollector, CollectionResult, MockCollector
from kids_agents.agents.youtube_researcher.persistence import SQLiteHistoryStore
from kids_agents.agents.youtube_researcher.pipeline import YouTubeResearcherPipeline
from kids_agents.agents.youtube_researcher.reporters import MarkdownReporter
from kids_agents.agents.youtube_researcher.schemas import ResearchQuery
from kids_agents.core.exceptions import PersistenceError


class TestSQLiteHistoryStore(unittest.TestCase):
    def test_pipeline_persists_deduplicated_history_and_is_idempotent(self) -> None:
        with TemporaryDirectory() as tmp_dir:
            store = SQLiteHistoryStore(Path(tmp_dir) / "nested" / "history.db")
            query = ResearchQuery(keywords=("animation", "song"), max_results=5)
            collector = MockCollector()
            collection = collector.collect(query)
            result = YouTubeResearcherPipeline(
                collector, HeuristicAnalyzer(reference_time=datetime(2026, 12, 22, tzinfo=timezone.utc)),
                MarkdownReporter(), history_store=store,
            ).run(query)

            with closing(sqlite3.connect(store.path)) as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0], 2)
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM research_runs WHERE status='completed'").fetchone()[0], 1)
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM videos").fetchone()[0], len(collection.videos))
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM video_snapshots").fetchone()[0], len(collection.videos))
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM channel_snapshots").fetchone()[0], len(collection.channels))
                counts_before = connection.execute("SELECT (SELECT COUNT(*) FROM video_snapshots), (SELECT COUNT(*) FROM topic_scores)").fetchone()

            original_views = collection.videos[0].view_count
            updated_first = replace(collection.videos[0], view_count=999999999)
            changed_collection = replace(collection, videos=(updated_first, *collection.videos[1:]))
            store.complete_run(result.run_id, query, changed_collection, result.report, datetime.now(timezone.utc))
            with closing(sqlite3.connect(store.path)) as connection:
                counts_after = connection.execute("SELECT (SELECT COUNT(*) FROM video_snapshots), (SELECT COUNT(*) FROM topic_scores)").fetchone()
                null_metric_count = connection.execute("SELECT COUNT(*) FROM video_snapshots WHERE comment_count IS NULL").fetchone()[0]
                stored_views = connection.execute("SELECT view_count FROM video_snapshots WHERE video_id=?", (collection.videos[0].video_id,)).fetchone()[0]
            self.assertEqual(counts_before, counts_after)
            self.assertGreater(null_metric_count, 0)
            self.assertEqual(stored_views, original_views)
            self.assertTrue(store.list_runs())
            self.assertTrue(store.video_history(collection.videos[0].video_id))
            self.assertTrue(store.topic_history(result.report.theme_opportunities[0].theme))

    def test_failed_run_is_recorded_and_foreign_keys_are_enforced(self) -> None:
        with TemporaryDirectory() as tmp_dir:
            store = SQLiteHistoryStore(Path(tmp_dir) / "history.db")
            query = ResearchQuery(keywords=("anything",))
            started = datetime.now(timezone.utc)
            run_id = store.start_run(query, "mock", started)
            store.fail_run(run_id, datetime.now(timezone.utc), "simulated error")
            self.assertEqual(store.list_runs()[0]["status"], "failed")
            with closing(sqlite3.connect(store.path)) as connection:
                connection.execute("PRAGMA foreign_keys=ON")
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute(
                        "INSERT INTO video_snapshots(video_id,run_id,collected_at) VALUES ('absent','absent','2026-01-01T00:00:00+00:00')"
                    )

    def test_transaction_rolls_back_partial_completion(self) -> None:
        with TemporaryDirectory() as tmp_dir:
            store = SQLiteHistoryStore(Path(tmp_dir) / "history.db")
            query = ResearchQuery(keywords=("animation",))
            run_id = store.start_run(query, "mock", datetime.now(timezone.utc))
            collection = MockCollector().collect(query)
            report = HeuristicAnalyzer().analyze(query, collection)
            # Fail during snapshot insertion after catalog inserts have begun.
            broken = type(collection)(
                channels=collection.channels, videos=collection.videos, source=collection.source,
                is_synthetic=collection.is_synthetic, collected_at=collection.collected_at,
                fresh_video_ids=("missing-video",), fresh_channel_ids=(),
            )
            with self.assertRaises(KeyError):
                store.complete_run(run_id, query, broken, report, datetime.now(timezone.utc))
            with closing(sqlite3.connect(store.path)) as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM videos").fetchone()[0], 0)
                self.assertEqual(connection.execute("SELECT status FROM research_runs WHERE run_id=?", (run_id,)).fetchone()[0], "running")

    def test_cached_data_preserves_original_snapshot_timestamp_and_marks_cache(self) -> None:
        with TemporaryDirectory() as tmp_dir:
            store = SQLiteHistoryStore(Path(tmp_dir) / "history.db")
            query = ResearchQuery(keywords=("animation",))
            original = MockCollector().collect(query)
            cached = replace(
                original, cache_hits=len(original.videos) + len(original.channels),
                cache_status="cache", fresh_video_ids=(), fresh_channel_ids=(),
                fresh_video_collected_at=(), fresh_channel_collected_at=(),
                cached_video_collected_at=original.fresh_video_collected_at,
                cached_channel_collected_at=original.fresh_channel_collected_at,
                search_results=tuple(replace(item, from_cache=True) for item in original.search_results),
            )
            report = HeuristicAnalyzer().analyze(query, cached)
            run_id = store.start_run(query, "mock", datetime.now(timezone.utc))
            store.complete_run(run_id, query, cached, report, datetime.now(timezone.utc))
            with closing(sqlite3.connect(store.path)) as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM video_snapshots").fetchone()[0], len(original.videos))
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM channel_snapshots").fetchone()[0], len(original.channels))
                self.assertEqual(connection.execute("SELECT MIN(from_cache) FROM video_snapshots").fetchone()[0], 1)
                self.assertEqual(connection.execute("SELECT MIN(collected_at) FROM video_snapshots").fetchone()[0], original.collected_at.isoformat())
                self.assertEqual(connection.execute("SELECT MIN(from_cache) FROM search_results").fetchone()[0], 1)

    def test_migrates_existing_version_one_database_without_losing_rows(self) -> None:
        with TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "legacy.db"
            sql = files("kids_agents.agents.youtube_researcher.persistence").joinpath("migrations/001_initial.sql").read_text(encoding="utf-8")
            sql = sql.replace(
                "    from_cache INTEGER NOT NULL DEFAULT 0,\n    UNIQUE(run_id, video_id),\n    UNIQUE(video_id, collected_at)",
                "    UNIQUE(run_id, video_id)",
            ).replace(
                "    from_cache INTEGER NOT NULL DEFAULT 0,\n    UNIQUE(run_id, channel_id),\n    UNIQUE(channel_id, collected_at)",
                "    UNIQUE(run_id, channel_id)",
            )
            with closing(sqlite3.connect(path)) as connection:
                connection.execute("PRAGMA foreign_keys=ON")
                connection.executescript(sql)
                connection.execute("CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)")
                connection.execute("INSERT INTO schema_migrations VALUES (1, '2026-12-21T00:00:00+00:00')")
                connection.execute(
                    "INSERT INTO research_runs(run_id,started_at,finished_at,status,region,language,query_json,source,is_synthetic,search_calls_used,general_quota_used,cache_hits,cache_status) VALUES ('legacy','2026-12-21T00:00:00+00:00','2026-12-21T00:01:00+00:00','completed','US','en-US','{}','mock',1,3,2,0,'none')"
                )
                connection.execute("INSERT INTO channels(channel_id,name,source,is_synthetic) VALUES ('ch','Channel','mock',1)")
                connection.execute("INSERT INTO videos(video_id,channel_id,title,published_at,source,is_synthetic) VALUES ('vid','ch','Video','2026-12-20T00:00:00+00:00','mock',1)")
                connection.execute("INSERT INTO video_snapshots(video_id,run_id,collected_at,view_count) VALUES ('vid','legacy','2026-12-21T00:00:00+00:00',123)")
                connection.commit()

            SQLiteHistoryStore(path)
            with closing(sqlite3.connect(path)) as connection:
                self.assertEqual(connection.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall(), [(1,), (2,)])
                self.assertIn("from_cache", {row[1] for row in connection.execute("PRAGMA table_info(video_snapshots)")})
                self.assertIn("from_cache", {row[1] for row in connection.execute("PRAGMA table_info(channel_snapshots)")})
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM research_runs").fetchone()[0], 1)
                self.assertEqual(connection.execute("SELECT view_count,from_cache FROM video_snapshots").fetchone(), (123, 0))
                self.assertEqual(connection.execute("SELECT search_calls_used,general_quota_used FROM research_runs WHERE run_id='legacy'").fetchone(), (3, 2))

    def test_persistence_failure_marks_run_failed_and_records_quota(self) -> None:
        with TemporaryDirectory() as tmp_dir:
            store = SQLiteHistoryStore(Path(tmp_dir) / "history.db")
            query = ResearchQuery(keywords=("animation",))
            base = MockCollector().collect(query)
            collection = replace(base, search_calls_used=3, general_quota_used=2)

            class FixedCollector(BaseCollector):
                @property
                def source_name(self) -> str:
                    return "mock"

                @property
                def is_synthetic(self) -> bool:
                    return True

                def collect(self, requested: ResearchQuery) -> CollectionResult:
                    return collection

            pipeline = YouTubeResearcherPipeline(
                FixedCollector(), HeuristicAnalyzer(), MarkdownReporter(), history_store=store
            )
            with patch.object(store, "complete_run", side_effect=sqlite3.OperationalError("simulated schema failure")):
                with self.assertRaises(PersistenceError):
                    pipeline.run(query)
            run = store.list_runs()[0]
            self.assertEqual(run["status"], "failed")
            self.assertEqual(run["search_calls_used"], 3)
            self.assertEqual(run["general_quota_used"], 2)


if __name__ == "__main__":
    unittest.main()
