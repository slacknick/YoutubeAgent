"""Testes do YouTubeDataCollector usando respostas HTTP simuladas (zero quota real)."""

from datetime import datetime, timezone
import io
import traceback
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
import unittest
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse

from kids_agents.agents.youtube_researcher.analyzers import HeuristicAnalyzer
from kids_agents.agents.youtube_researcher.collectors import (
    DualBucketQuotaTracker,
    YouTubeDataCollector,
    YouTubeDiskCache,
    parse_iso8601_duration,
    sanitize_secret,
)
from kids_agents.agents.youtube_researcher.reporters import MarkdownReporter
from kids_agents.agents.youtube_researcher.schemas import ResearchQuery
from kids_agents.core.exceptions import (
    CollectionError,
    ConfigurationError,
    QuotaExceededError,
)

FAKE_API_KEY = "AIzaSyFAKE_KEY_FOR_UNIT_TESTS_ONLY_12345"


def _make_video_item(
    video_id: str,
    channel_id: str,
    title: str,
    *,
    published_at: str = "2026-12-10T14:00:00Z",
    views: str | None = "120000",
    likes: str | None = "1500",
    comments: str | None = None,
    duration: str = "PT3M15S",
    category_id: str = "1",
) -> dict[str, Any]:
    stats: dict[str, Any] = {}
    if views is not None:
        stats["viewCount"] = views
    if likes is not None:
        stats["likeCount"] = likes
    if comments is not None:
        stats["commentCount"] = comments
    return {
        "id": video_id,
        "snippet": {
            "channelId": channel_id,
            "title": title,
            "description": f"Descricao simulada de {title}.",
            "publishedAt": published_at,
            "categoryId": category_id,
            "defaultAudioLanguage": "en-US",
            "tags": ["kids", "preschool"],
        },
        "contentDetails": {"duration": duration},
        "statistics": stats,
    }


def _make_channel_item(
    channel_id: str,
    title: str,
    *,
    subscribers: str | None = "80000",
    hidden_subs: bool = False,
    total_views: str = "9500000",
    video_count: str = "52",
) -> dict[str, Any]:
    stats: dict[str, Any] = {
        "hiddenSubscriberCount": hidden_subs,
        "viewCount": total_views,
        "videoCount": video_count,
    }
    if subscribers is not None and not hidden_subs:
        stats["subscriberCount"] = subscribers
    return {
        "id": channel_id,
        "snippet": {
            "title": title,
            "description": "Canal simulado.",
            "country": "US",
            "defaultLanguage": "en",
        },
        "statistics": stats,
    }


class TestYouTubeDataCollector(unittest.TestCase):
    def setUp(self) -> None:
        self.fixed_now = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)

    def test_requires_api_key_and_sanitizes_secrets(self) -> None:
        with self.assertRaises(ConfigurationError):
            YouTubeDataCollector("")

        leaked = f"GET https://www.googleapis.com/youtube/v3/search?q=kids&key={FAKE_API_KEY}"
        sanitized = sanitize_secret(leaked, FAKE_API_KEY)
        self.assertNotIn(FAKE_API_KEY, sanitized)
        self.assertIn("key=<REDACTED>", sanitized)

        self.assertEqual(parse_iso8601_duration("PT3M15S"), 195)
        self.assertEqual(parse_iso8601_duration("PT1H2M3S"), 3723)
        self.assertIsNone(parse_iso8601_duration("INVALID"))

    def test_pagination_deduplication_multi_themes_and_cache(self) -> None:
        calls: list[tuple[str, dict[str, list[str]]]] = []
        # 52 videos para 'animation' (exige 2 paginas se max_results=52)
        anim_page_1 = [f"VID-{i:03d}" for i in range(1, 51)]
        anim_page_2 = ["VID-051", "VID-052"]
        # 'song' encontra VID-001 e VID-002 (sobreposicao -> deduplicacao + multiplos temas!)
        song_page_1 = ["VID-001", "VID-002", "VID-053"]

        def fake_http_get(url: str, timeout: int) -> dict[str, Any]:
            parsed = urlparse(url)
            endpoint = parsed.path.rsplit("/", maxsplit=1)[-1]
            params = parse_qs(parsed.query)
            calls.append((endpoint, params))

            if endpoint == "search":
                self.assertEqual(params["regionCode"], ["US"])
                self.assertEqual(params["relevanceLanguage"], ["en"])
                self.assertEqual(params["order"], ["viewCount"])
                self.assertEqual(params["publishedAfter"], ["2026-11-01T00:00:00Z"])
                self.assertEqual(params["publishedBefore"], ["2026-12-20T00:00:00Z"])
                q = params["q"][0]
                token = params.get("pageToken", [None])[0]
                if q == "animation" and token is None:
                    return {
                        "nextPageToken": "PAGE_2",
                        "items": [{"id": {"videoId": vid}} for vid in anim_page_1],
                    }
                if q == "animation" and token == "PAGE_2":
                    return {"items": [{"id": {"videoId": vid}} for vid in anim_page_2]}
                if q == "song":
                    return {"items": [{"id": {"videoId": vid}} for vid in song_page_1]}
                return {"items": []}

            if endpoint == "videos":
                ids = params["id"][0].split(",")
                items = []
                for vid in ids:
                    if vid == "VID-001":
                        items.append(
                            _make_video_item(vid, "CH-1", "Shared Hit", likes=None, comments=None, category_id="10")
                        )
                    elif vid == "VID-002":
                        items.append(
                            _make_video_item(vid, "CH-2", "Hidden Subs Video", comments=None, category_id="27")
                        )
                    else:
                        items.append(_make_video_item(vid, "CH-1", f"Video {vid}"))
                return {"items": items}

            if endpoint == "channels":
                ids = params["id"][0].split(",")
                items = []
                for ch_id in ids:
                    if ch_id == "CH-2":
                        items.append(_make_channel_item(ch_id, "Hidden Subs Channel", hidden_subs=True))
                    else:
                        items.append(_make_channel_item(ch_id, f"Channel {ch_id}"))
                return {"items": items}

            raise AssertionError(f"Endpoint inesperado: {endpoint}")

        with TemporaryDirectory() as tmp_dir:
            cache = YouTubeDiskCache(Path(tmp_dir) / "cache", clock=lambda: self.fixed_now)
            quota = DualBucketQuotaTracker(
                Path(tmp_dir) / "quota.json",
                search_max_calls_per_run=20,
                search_daily_call_limit=80,
                general_max_quota_per_run=500,
                general_daily_quota_limit=2000,
                clock=lambda: self.fixed_now,
            )
            collector = YouTubeDataCollector(
                FAKE_API_KEY,
                cache=cache,
                quota_tracker=quota,
                http_get=fake_http_get,
                clock=lambda: self.fixed_now,
            )
            query = ResearchQuery(
                keywords=("animation", "song"),
                country="US",
                language="en-US",
                max_results=52,
                order="viewCount",
                published_after=datetime(2026, 11, 1, 0, 0, tzinfo=timezone.utc),
                published_before=datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc),
            )

            # 1a execucao (cache frio): 3 search (2 anim + 1 song), 2 videos (50 + 3), 1 channels (2)
            result = collector.collect(query)
            self.assertFalse(result.is_synthetic)
            self.assertEqual(result.source, "youtube_data_api_v3")
            self.assertEqual(result.collected_at, self.fixed_now)
            self.assertEqual(result.search_calls_used, 3)
            self.assertEqual(result.general_quota_used, 3)
            self.assertEqual(result.cache_hits, 0)
            self.assertEqual(len(result.fresh_video_ids), 53)
            self.assertEqual(len(result.fresh_channel_ids), 2)
            self.assertEqual(len(result.search_results), 55)
            self.assertEqual(result.cache_status, "none")
            self.assertEqual(result.collected_at_min, self.fixed_now)
            self.assertEqual(result.collected_at_max, self.fixed_now)
            self.assertEqual(len(result.videos), 53)  # deduplicado (52 + 3 - 2 = 53)
            self.assertEqual(len(result.channels), 2)

            vid_by_id = {v.video_id: v for v in result.videos}
            self.assertEqual(vid_by_id["VID-001"].matched_keywords, ("animation", "song"))
            self.assertEqual(vid_by_id["VID-001"].category_id, "10")
            self.assertIsNone(vid_by_id["VID-001"].like_count)
            self.assertIsNone(vid_by_id["VID-001"].comment_count)
            self.assertEqual(vid_by_id["VID-053"].matched_keywords, ("song",))

            ch_by_id = {c.channel_id: c for c in result.channels}
            self.assertIsNone(ch_by_id["CH-2"].subscriber_count)
            self.assertEqual(ch_by_id["CH-1"].total_view_count, 9_500_000)

            # Analise nao duplica videos mesmo com multiplos temas associados!
            report = HeuristicAnalyzer(reference_time=self.fixed_now).analyze(query, result)
            self.assertEqual(report.total_videos, 53)
            theme_map = {t.theme: t for t in report.theme_opportunities}
            self.assertEqual(theme_map["animation"].video_count, 52)
            self.assertEqual(theme_map["song"].video_count, 3)

            markdown = MarkdownReporter().render(report)
            self.assertIn("FONTE REAL — AMOSTRA PESQUISADA", markdown)
            self.assertIn("relevanceLanguage=en", markdown)
            self.assertIn("order`):** `viewCount`", markdown)
            self.assertIn("nao representa todo o mercado americano", markdown)
            self.assertIn("media acumulada desde a publicacao", markdown)
            self.assertIn("Views totais do canal: 9.500.000", markdown)
            self.assertIn("N/D", markdown)

            # 2a execucao (cache quente): 0 chamadas HTTP, 0 quota!
            calls_before = len(calls)
            result_cached = collector.collect(query)
            self.assertEqual(len(calls), calls_before)
            self.assertEqual(result_cached.search_calls_used, 0)
            self.assertEqual(result_cached.general_quota_used, 0)
            self.assertGreater(result_cached.cache_hits, 0)
            self.assertEqual(result_cached.fresh_video_ids, ())
            self.assertEqual(result_cached.fresh_channel_ids, ())
            self.assertTrue(all(item.from_cache for item in result_cached.search_results))
            self.assertEqual(result_cached.cache_status, "cache")
            self.assertEqual(result_cached.collected_at_min, self.fixed_now)
            self.assertEqual(result_cached.collected_at_max, self.fixed_now)
            self.assertEqual(len(result_cached.videos), 53)

    def test_http_errors_sanitize_api_key_and_detect_quota_exceeded(self) -> None:
        def quota_http_error(url: str, timeout: int) -> dict[str, Any]:
            body = io.BytesIO(
                b'{"error":{"errors":[{"reason":"quotaExceeded"}]}}'
            )
            raise HTTPError(url, 403, "Forbidden", hdrs=None, fp=body)  # type: ignore[arg-type]

        collector = YouTubeDataCollector(FAKE_API_KEY, http_get=quota_http_error)
        with self.assertRaises(QuotaExceededError) as ctx:
            collector.collect(ResearchQuery(keywords=("animation",), max_results=5))
        self.assertNotIn(FAKE_API_KEY, str(ctx.exception))

        def generic_http_error(url: str, timeout: int) -> dict[str, Any]:
            body = io.BytesIO(b"{}")
            raise HTTPError(url, 500, "Server Error", hdrs=None, fp=body)  # type: ignore[arg-type]

        collector_err = YouTubeDataCollector(FAKE_API_KEY, http_get=generic_http_error)
        with self.assertRaises(CollectionError) as err_ctx:
            collector_err.collect(ResearchQuery(keywords=("animation",), max_results=5))
        self.assertNotIn(FAKE_API_KEY, str(err_ctx.exception))
        self.assertIsNone(err_ctx.exception.__cause__)
        self.assertNotIn(FAKE_API_KEY, repr(err_ctx.exception))
        self.assertNotIn(FAKE_API_KEY, repr(err_ctx.exception.__context__))
        self.assertNotIn(FAKE_API_KEY, "".join(traceback.format_exception(err_ctx.exception)))

    def test_no_cache_skips_reads_and_writes_but_keeps_quota(self) -> None:
        class CacheSpy:
            calls = 0
            def get(self, *args: Any) -> None:
                self.calls += 1
                return None
            def set(self, *args: Any, **kwargs: Any) -> None:
                self.calls += 1

        with TemporaryDirectory() as tmp_dir:
            cache = CacheSpy()
            quota = DualBucketQuotaTracker(Path(tmp_dir) / "quota.json", clock=lambda: self.fixed_now)
            collector = YouTubeDataCollector(
                FAKE_API_KEY, cache=cache, quota_tracker=quota, use_cache=False,
                http_get=lambda url, timeout: {"items": []}, clock=lambda: self.fixed_now,
            )
            result = collector.collect(ResearchQuery(keywords=("animation",), max_results=1))
            self.assertEqual(cache.calls, 0)
            self.assertEqual(result.search_calls_used, 1)
            self.assertEqual(quota.search_calls_this_run, 1)


if __name__ == "__main__":
    unittest.main()
