"""Testes do cache local em disco e do controle de cotas granulares (2 buckets)."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from kids_agents.agents.youtube_researcher.collectors.cache import (
    YouTubeDiskCache,
    build_cache_key,
)
from kids_agents.agents.youtube_researcher.collectors.quota import (
    DualBucketQuotaTracker,
    _UsPacificFallbackTZ,
)
from kids_agents.core.exceptions import QuotaExceededError


class _MutableClock:
    def __init__(self, initial: datetime) -> None:
        self.current = initial

    def __call__(self) -> datetime:
        return self.current

    def advance(self, **kwargs: int) -> None:
        self.current = self.current + timedelta(**kwargs)


class TestYouTubeDiskCache(unittest.TestCase):
    def test_cache_hit_miss_and_expiration_per_endpoint(self) -> None:
        clock = _MutableClock(datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc))
        with TemporaryDirectory() as tmp_dir:
            cache = YouTubeDiskCache(
                Path(tmp_dir),
                search_ttl_seconds=86_400,     # 24h
                videos_ttl_seconds=43_200,     # 12h
                channels_ttl_seconds=259_200,  # 72h
                clock=clock,
            )
            key = build_cache_key("sample")
            self.assertIsNone(cache.get("search", key))

            cache.set("search", key, {"items": [{"id": "s1"}]})
            cache.set("videos", "VID-1", {"id": "VID-1"})
            cache.set("channels", "CH-1", {"id": "CH-1"})

            # Antes de 12h: todos validos.
            clock.advance(hours=11)
            self.assertIsNotNone(cache.get("videos", "VID-1"))
            self.assertIsNotNone(cache.get("search", key))
            self.assertIsNotNone(cache.get("channels", "CH-1"))

            # Apos 13h: videos expirou; search e channels seguem validos.
            clock.advance(hours=2)
            self.assertIsNone(cache.get("videos", "VID-1"))
            self.assertIsNotNone(cache.get("search", key))
            self.assertIsNotNone(cache.get("channels", "CH-1"))

            # Apos 25h: search expirou; channels segue valido.
            clock.advance(hours=12)
            self.assertIsNone(cache.get("search", key))
            self.assertIsNotNone(cache.get("channels", "CH-1"))

            # Apos 73h: channels expirou.
            clock.advance(hours=48)
            self.assertIsNone(cache.get("channels", "CH-1"))

    def test_cache_ignores_corrupted_file(self) -> None:
        with TemporaryDirectory() as tmp_dir:
            cache = YouTubeDiskCache(Path(tmp_dir))
            bad_file = Path(tmp_dir) / "videos" / f"{build_cache_key('videos', 'BAD')}.json"
            bad_file.parent.mkdir(parents=True, exist_ok=True)
            bad_file.write_text("{json invalido", encoding="utf-8")
            self.assertIsNone(cache.get("videos", "BAD"))


class TestDualBucketQuotaTracker(unittest.TestCase):
    def test_buckets_are_independent_and_persisted(self) -> None:
        clock = _MutableClock(datetime(2026, 12, 21, 15, 0, tzinfo=timezone.utc))
        with TemporaryDirectory() as tmp_dir:
            state_path = Path(tmp_dir) / "quota_state.json"
            tracker = DualBucketQuotaTracker(
                state_path,
                search_max_calls_per_run=2,
                search_daily_call_limit=3,
                general_max_quota_per_run=4,
                general_daily_quota_limit=5,
                clock=clock,
            )

            # Esgotar o bucket 'search' nao pode bloquear o bucket 'general'.
            tracker.consume_search_call(1)
            tracker.consume_search_call(1)
            with self.assertRaises(QuotaExceededError):
                tracker.consume_search_call(1)

            tracker.consume_general_quota(1)
            tracker.consume_general_quota(1)
            snap = tracker.snapshot()
            self.assertEqual(snap.search_calls_today, 2)
            self.assertEqual(snap.general_units_today, 2)

            # Nova instancia (nova execucao) carrega contadores diarios persistidos.
            tracker_run_2 = DualBucketQuotaTracker(
                state_path,
                search_max_calls_per_run=5,
                search_daily_call_limit=3,
                general_max_quota_per_run=5,
                general_daily_quota_limit=5,
                clock=clock,
            )
            tracker_run_2.consume_search_call(1)  # 3/3 diario
            with self.assertRaises(QuotaExceededError):
                tracker_run_2.consume_search_call(1)  # 4/3 diario -> bloqueia

            # Bucket geral ainda tem 3 unidades disponiveis no dia.
            tracker_run_2.consume_general_quota(3)  # 5/5 diario
            with self.assertRaises(QuotaExceededError):
                tracker_run_2.consume_general_quota(1)

    def test_daily_reset_at_pacific_midnight_winter_pst(self) -> None:
        pt_tz = _UsPacificFallbackTZ()
        # 2026-12-21 23:55 PST == 2026-12-22 07:55 UTC
        clock = _MutableClock(datetime(2026, 12, 22, 7, 55, tzinfo=timezone.utc))
        with TemporaryDirectory() as tmp_dir:
            state_path = Path(tmp_dir) / "quota_state.json"
            tracker = DualBucketQuotaTracker(
                state_path,
                search_max_calls_per_run=10,
                search_daily_call_limit=1,
                general_max_quota_per_run=10,
                general_daily_quota_limit=1,
                clock=clock,
                pacific_tz=pt_tz,
            )
            tracker.consume_search_call(1)
            tracker.consume_general_quota(1)
            self.assertEqual(tracker.snapshot().pacific_date, "2026-12-21")

            with self.assertRaises(QuotaExceededError):
                tracker.consume_search_call(1)

            # Avanca 10 minutos -> 2026-12-22 00:05 PST (virou o dia no Pacifico!)
            clock.advance(minutes=10)
            snap = tracker.snapshot()
            self.assertEqual(snap.pacific_date, "2026-12-22")
            self.assertEqual(snap.search_calls_today, 0)
            self.assertEqual(snap.general_units_today, 0)
            tracker.consume_search_call(1)

    def test_daily_reset_at_pacific_midnight_summer_pdt(self) -> None:
        pt_tz = _UsPacificFallbackTZ()
        # 2026-07-10 23:50 PDT (UTC-7) == 2026-07-11 06:50 UTC
        clock = _MutableClock(datetime(2026, 7, 11, 6, 50, tzinfo=timezone.utc))
        with TemporaryDirectory() as tmp_dir:
            tracker = DualBucketQuotaTracker(
                Path(tmp_dir) / "quota_state.json",
                search_max_calls_per_run=10,
                search_daily_call_limit=1,
                clock=clock,
                pacific_tz=pt_tz,
            )
            tracker.consume_search_call(1)
            self.assertEqual(tracker.snapshot().pacific_date, "2026-07-10")

            # Avanca 20 minutos -> 2026-07-11 00:10 PDT (novo dia!)
            clock.advance(minutes=20)
            self.assertEqual(tracker.snapshot().pacific_date, "2026-07-11")
            self.assertEqual(tracker.snapshot().search_calls_today, 0)


if __name__ == "__main__":
    unittest.main()
