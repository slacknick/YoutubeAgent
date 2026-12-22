"""Testes historicos SQLite sem chamadas a servicos externos."""

from datetime import datetime, timezone
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import unittest
from contextlib import closing

from kids_agents.agents.youtube_researcher.analyzers import HeuristicAnalyzer
from kids_agents.agents.youtube_researcher.collectors import MockCollector
from kids_agents.agents.youtube_researcher.persistence import SQLiteHistoryStore
from kids_agents.agents.youtube_researcher.pipeline import YouTubeResearcherPipeline
from kids_agents.agents.youtube_researcher.reporters import MarkdownReporter
from kids_agents.agents.youtube_researcher.schemas import ResearchQuery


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
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0], 1)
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


if __name__ == "__main__":
    unittest.main()
