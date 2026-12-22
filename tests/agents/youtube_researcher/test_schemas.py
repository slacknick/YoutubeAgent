"""Testes para os modelos de dados definidos em schemas.py."""

from datetime import datetime, timezone
import unittest

from kids_agents.agents.youtube_researcher.schemas import (
    Channel,
    MarketClassification,
    OpportunityLevel,
    OpportunityScore,
    OpportunityWeights,
    ResearchQuery,
    Video,
    VideoAnalysis,
)


class TestSchemas(unittest.TestCase):
    def test_research_query_normalization_and_validation(self) -> None:
        query = ResearchQuery(
            keywords=("  animation  ", " ", "song"),
            country="us",
            max_results=5,
        )
        self.assertEqual(query.keywords, ("animation", "song"))
        self.assertEqual(query.country, "US")

        with self.assertRaises(ValueError):
            ResearchQuery(keywords=("  ",))
        with self.assertRaises(ValueError):
            ResearchQuery(keywords=("kids",), max_results=0)
        with self.assertRaises(ValueError):
            ResearchQuery(keywords=("kids",), target_age_min=5, target_age_max=2)
        with self.assertRaises(ValueError):
            ResearchQuery(keywords=("kids",), order="rating")
        with self.assertRaises(ValueError):
            ResearchQuery(
                keywords=("kids",),
                published_after=datetime(2026, 12, 10, 0, 0, tzinfo=timezone.utc),
                published_before=datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc),
            )
        deduped = ResearchQuery(
            keywords=("Animation", "animation", " song "),
            order="date",
        )
        self.assertEqual(deduped.keywords, ("Animation", "song"))
        self.assertEqual(deduped.order, "date")

    def test_channel_and_video_validation(self) -> None:
        channel = Channel(channel_id="CH-1", name="Test Channel", subscriber_count=None)
        self.assertIsNone(channel.subscriber_count)

        with self.assertRaises(ValueError):
            Channel(channel_id="CH-1", name="Test", subscriber_count=-1)

        with self.assertRaises(ValueError):
            Video(
                video_id="VID-1",
                channel_id="CH-1",
                title="No TZ",
                published_at=datetime(2026, 12, 1, 10, 0),  # naive
            )

        with self.assertRaises(ValueError):
            Video(
                video_id="VID-1",
                channel_id="CH-1",
                title="Negative views",
                published_at=datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc),
                view_count=-10,
            )

        video = Video(
            video_id="VID-2",
            channel_id="CH-1",
            title="Themed",
            published_at=datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc),
            theme="  Morning_Routine ",
        )
        self.assertEqual(video.theme, "morning_routine")

    def test_video_analysis_validation(self) -> None:
        video = Video(
            video_id="VID-1",
            channel_id="CH-1",
            title="Valid",
            published_at=datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc),
        )
        with self.assertRaises(ValueError):
            VideoAnalysis(
                video=video,
                channel=None,
                view_count=None,
                age_days=-1,
                views_per_day=None,
                views_to_subscribers_ratio=None,
                recency_score=75.0,
                popularity_score=None,
                relative_performance_score=None,
                opportunity_level=OpportunityLevel.INSUFFICIENT_DATA,
                opportunity_score=None,
            )

    def test_opportunity_weights_and_score_validation(self) -> None:
        weights = OpportunityWeights(
            theme_demand=0.4,
            differentiation=0.3,
            series_potential=0.2,
            relative_performance=0.1,
        )
        self.assertAlmostEqual(weights.total, 1.0)
        self.assertEqual(weights.as_dict()["theme_demand"], 0.4)

        with self.assertRaises(ValueError):
            OpportunityWeights(theme_demand=-0.1)
        with self.assertRaises(ValueError):
            OpportunityWeights(0.0, 0.0, 0.0, 0.0)

        with self.assertRaises(ValueError):
            OpportunityScore(
                overall_score=105.0,
                theme_demand_score=50.0,
                differentiation_score=None,
                series_potential_score=None,
                relative_performance_score=None,
                weights_used=weights,
                available_weight_coverage=0.4,
                primary_classification=MarketClassification.INSUFFICIENT_DATA,
                classifications=(MarketClassification.INSUFFICIENT_DATA,),
            )

        with self.assertRaises(ValueError):
            OpportunityScore(
                overall_score=None,
                theme_demand_score=None,
                differentiation_score=None,
                series_potential_score=None,
                relative_performance_score=None,
                weights_used=weights,
                available_weight_coverage=1.2,
                primary_classification=MarketClassification.INSUFFICIENT_DATA,
                classifications=(MarketClassification.INSUFFICIENT_DATA,),
            )


if __name__ == "__main__":
    unittest.main()
