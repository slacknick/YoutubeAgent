"""Testes para BaseCollector e MockCollector."""

import unittest

from kids_agents.agents.youtube_researcher.collectors import BaseCollector, MockCollector
from kids_agents.agents.youtube_researcher.schemas import ResearchQuery


class TestCollectors(unittest.TestCase):
    def test_base_collector_is_abstract(self) -> None:
        with self.assertRaises(TypeError):
            BaseCollector()  # type: ignore[abstract]

    def test_mock_collector_marks_data_as_synthetic(self) -> None:
        collector = MockCollector()
        query = ResearchQuery(keywords=("animation", "song", "story"), max_results=25)
        result = collector.collect(query)

        self.assertEqual(result.source, "mock")
        self.assertTrue(result.is_synthetic)
        self.assertGreater(len(result.videos), 0)
        self.assertGreater(len(result.channels), 0)
        self.assertTrue(all(video.is_synthetic for video in result.videos))
        self.assertTrue(all(channel.is_synthetic for channel in result.channels))
        self.assertTrue(all("[FICTICIO]" in video.title for video in result.videos))

    def test_mock_collector_includes_all_market_scenarios(self) -> None:
        collector = MockCollector()
        result = collector.collect(
            ResearchQuery(keywords=("animation", "song", "story", "preschool"), max_results=25)
        )
        themes = {video.theme for video in result.videos}
        self.assertTrue(
            {
                "colors_and_shapes",
                "morning_routine",
                "emotions_mindfulness",
                "space_dino_party",
                "alphabet_train",
            }.issubset(themes)
        )

    def test_mock_collector_preserves_missing_metrics(self) -> None:
        collector = MockCollector()
        query = ResearchQuery(keywords=("alphabet",), max_results=10)
        result = collector.collect(query)

        channel_subs = [channel.subscriber_count for channel in result.channels]
        video_views = [video.view_count for video in result.videos]
        self.assertIn(None, channel_subs)
        self.assertIn(None, video_views)

    def test_mock_collector_filters_and_limits_results(self) -> None:
        collector = MockCollector()
        limited = collector.collect(
            ResearchQuery(keywords=("preschool",), max_results=2)
        )
        self.assertEqual(len(limited.videos), 2)

        no_match = collector.collect(
            ResearchQuery(keywords=("quantum physics",), max_results=5)
        )
        self.assertEqual(len(no_match.videos), 0)
        self.assertEqual(len(no_match.channels), 0)

        wrong_country = collector.collect(
            ResearchQuery(keywords=("animation",), country="BR", max_results=5)
        )
        self.assertEqual(len(wrong_country.videos), 0)

    def test_mock_limit_is_per_keyword_deduplicates_and_keeps_keyword_links(self) -> None:
        result = MockCollector().collect(
            ResearchQuery(keywords=("song", "animation"), max_results=2)
        )
        self.assertLessEqual(len(result.videos), 4)
        self.assertEqual(len({v.video_id for v in result.videos}), len(result.videos))
        overlap = next(v for v in result.videos if len(v.matched_keywords) > 1)
        self.assertEqual(overlap.matched_keywords, ("song", "animation"))


if __name__ == "__main__":
    unittest.main()
