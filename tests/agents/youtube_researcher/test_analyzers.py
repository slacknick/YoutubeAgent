"""Testes para BaseAnalyzer e HeuristicAnalyzer (video e mercado por tema)."""

from datetime import datetime, timezone
import unittest

from kids_agents.agents.youtube_researcher.analyzers import BaseAnalyzer, HeuristicAnalyzer
from kids_agents.agents.youtube_researcher.collectors import CollectionResult, MockCollector
from kids_agents.agents.youtube_researcher.schemas import (
    Channel,
    MarketClassification,
    OpportunityLevel,
    OpportunityWeights,
    ResearchQuery,
    Video,
)
from kids_agents.core.exceptions import AnalysisError


class TestAnalyzers(unittest.TestCase):
    def setUp(self) -> None:
        self.ref_time = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
        self.query = ResearchQuery(
            keywords=("animation", "song", "story", "preschool"),
            max_results=25,
        )

    def test_base_analyzer_is_abstract(self) -> None:
        with self.assertRaises(TypeError):
            BaseAnalyzer()  # type: ignore[abstract]

    def test_video_dimensions_are_separated_and_missing_is_not_zero(self) -> None:
        channel = Channel(
            channel_id="CH-1",
            name="Channel One",
            subscriber_count=100_000,
            is_synthetic=True,
            source="mock",
        )
        strong_video = Video(
            video_id="VID-STRONG",
            channel_id="CH-1",
            title="Strong Animation",
            published_at=datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc),  # 10 dias
            view_count=200_000,
            theme="demo_theme",
            is_synthetic=True,
            source="mock",
        )
        brand_new_video = Video(
            video_id="VID-NEW",
            channel_id="CH-1",
            title="New Video",
            published_at=datetime(2026, 12, 21, 6, 0, tzinfo=timezone.utc),  # 0 dias (<24h)
            view_count=500,
            theme="demo_theme",
            is_synthetic=True,
            source="mock",
        )
        missing_views_video = Video(
            video_id="VID-MISSING",
            channel_id="CH-MISSING",
            title="Missing Metrics",
            published_at=datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc),
            view_count=None,
            theme="missing_theme",
            is_synthetic=True,
            source="mock",
        )

        collection = CollectionResult(
            channels=(channel,),
            videos=(missing_views_video, brand_new_video, strong_video),
            source="mock",
            is_synthetic=True,
        )
        report = HeuristicAnalyzer(reference_time=self.ref_time).analyze(
            self.query, collection
        )

        first = report.analyses[0]
        self.assertEqual(first.video.video_id, "VID-STRONG")
        self.assertEqual(first.age_days, 10)
        self.assertEqual(first.views_per_day, 20_000.0)
        self.assertEqual(first.views_to_subscribers_ratio, 2.0)
        self.assertIsNotNone(first.popularity_score)
        self.assertEqual(first.relative_performance_score, 100.0)
        self.assertEqual(first.opportunity_level, OpportunityLevel.HIGH)

        second = report.analyses[1]
        self.assertEqual(second.video.video_id, "VID-NEW")
        self.assertEqual(second.age_days, 0)
        self.assertEqual(second.views_per_day, 500.0)
        self.assertTrue(any("menos de 24h" in r for r in second.rationale))

        last = report.analyses[2]
        self.assertEqual(last.video.video_id, "VID-MISSING")
        self.assertIsNone(last.views_per_day)
        self.assertIsNone(last.popularity_score)
        self.assertIsNone(last.relative_performance_score)
        self.assertEqual(last.opportunity_level, OpportunityLevel.INSUFFICIENT_DATA)
        self.assertIsNone(last.opportunity_score)

    def test_market_scenarios_with_mock_collector(self) -> None:
        collection = MockCollector().collect(self.query)
        report = HeuristicAnalyzer(reference_time=self.ref_time).analyze(
            self.query, collection
        )
        by_theme = {item.theme: item for item in report.theme_opportunities}

        # 1. Tema popular com concorrencia muito alta -> high_demand e baixa diferenciacao.
        colors = by_theme["colors_and_shapes"]
        self.assertEqual(colors.opportunity.primary_classification, MarketClassification.HIGH_DEMAND)
        self.assertEqual(colors.unique_channel_count, 4)
        self.assertEqual(colors.competitor_concentration, 0.25)
        self.assertIsNotNone(colors.opportunity.differentiation_score)
        self.assertLess(colors.opportunity.differentiation_score, 40.0)
        self.assertFalse(colors.is_isolated_spike)

        # 2. Tema com potencial de serie -> series_potential com consistencia e recorrencia altas.
        routine = by_theme["morning_routine"]
        self.assertEqual(
            routine.opportunity.primary_classification, MarketClassification.SERIES_POTENTIAL
        )
        self.assertIsNotNone(routine.theme_consistency_score)
        self.assertGreaterEqual(routine.theme_consistency_score, 65.0)
        self.assertIsNotNone(routine.theme_recurrence_score)
        self.assertGreaterEqual(routine.theme_recurrence_score, 65.0)
        self.assertIsNotNone(routine.opportunity.series_potential_score)
        self.assertFalse(routine.is_isolated_spike)

        # 3. Tema com demanda moderada e pouca concorrencia -> market_gap.
        emotions = by_theme["emotions_mindfulness"]
        self.assertEqual(
            emotions.opportunity.primary_classification, MarketClassification.MARKET_GAP
        )
        self.assertEqual(emotions.unique_channel_count, 1)
        self.assertEqual(emotions.competitor_concentration, 1.0)
        self.assertGreaterEqual(emotions.opportunity.differentiation_score, 65.0)
        self.assertFalse(emotions.is_isolated_spike)

        # 4. Video viral isolado -> sinalizado como spike e classificado como insufficient_data.
        dino = by_theme["space_dino_party"]
        self.assertTrue(dino.is_isolated_spike)
        self.assertEqual(
            dino.opportunity.primary_classification, MarketClassification.INSUFFICIENT_DATA
        )
        self.assertIsNone(dino.opportunity.differentiation_score)
        self.assertNotIn(MarketClassification.SERIES_POTENTIAL, dino.opportunity.classifications)
        self.assertNotIn(MarketClassification.MARKET_GAP, dino.opportunity.classifications)

        # 5. Tema sem visualizacoes -> insufficient_data e escores None (nao zero).
        alphabet = by_theme["alphabet_train"]
        self.assertEqual(
            alphabet.opportunity.primary_classification, MarketClassification.INSUFFICIENT_DATA
        )
        self.assertIsNone(alphabet.opportunity.overall_score)
        self.assertIsNone(alphabet.opportunity.theme_demand_score)
        self.assertIsNone(alphabet.opportunity.differentiation_score)
        self.assertIsNone(alphabet.opportunity.series_potential_score)
        self.assertIsNone(alphabet.opportunity.relative_performance_score)
        self.assertEqual(alphabet.opportunity.available_weight_coverage, 0.0)

        # Limitacoes devem estar documentadas no relatorio.
        self.assertGreater(len(report.indicator_limitations), 0)

    def test_custom_weights_and_missing_subscriber_coverage(self) -> None:
        custom_weights = OpportunityWeights(
            theme_demand=0.50,
            differentiation=0.10,
            series_potential=0.10,
            relative_performance=0.30,
        )
        channel = Channel(
            channel_id="CH-NOSUBS",
            name="No Subs",
            subscriber_count=None,
            is_synthetic=True,
            source="mock",
        )
        videos = (
            Video(
                video_id="VID-1",
                channel_id="CH-NOSUBS",
                title="Calm Story Ep 1",
                published_at=datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc),
                view_count=50_000,
                theme="calm_story",
                is_synthetic=True,
                source="mock",
            ),
            Video(
                video_id="VID-2",
                channel_id="CH-NOSUBS",
                title="Calm Story Ep 2",
                published_at=datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc),
                view_count=75_000,
                theme="calm_story",
                is_synthetic=True,
                source="mock",
            ),
        )
        collection = CollectionResult(
            channels=(channel,), videos=videos, source="mock", is_synthetic=True
        )
        report = HeuristicAnalyzer(
            reference_time=self.ref_time,
            weights=custom_weights,
            min_data_coverage=0.50,
        ).analyze(self.query, collection)

        theme_opp = report.theme_opportunities[0]
        self.assertIsNone(theme_opp.opportunity.relative_performance_score)
        self.assertAlmostEqual(theme_opp.opportunity.available_weight_coverage, 0.70, places=3)
        self.assertEqual(theme_opp.opportunity.weights_used, custom_weights)
        self.assertIsNotNone(theme_opp.opportunity.overall_score)

        # Quando a cobertura minima exige mais do que o disponivel, overall_score deve ser None.
        strict_report = HeuristicAnalyzer(
            reference_time=self.ref_time,
            weights=custom_weights,
            min_data_coverage=0.90,
        ).analyze(self.query, collection)
        strict_theme = strict_report.theme_opportunities[0]
        self.assertIsNone(strict_theme.opportunity.overall_score)
        self.assertEqual(
            strict_theme.opportunity.primary_classification,
            MarketClassification.INSUFFICIENT_DATA,
        )

    def test_single_video_theme_does_not_infer_competition_or_series(self) -> None:
        video = Video(
            video_id="VID-SOLO",
            channel_id="CH-1",
            title="Solo Test",
            published_at=datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc),
            view_count=20_000,
            theme="solo_theme",
        )
        collection = CollectionResult(
            channels=(), videos=(video,), source="mock", is_synthetic=True
        )
        report = HeuristicAnalyzer(reference_time=self.ref_time).analyze(
            self.query, collection
        )
        solo = report.theme_opportunities[0]
        self.assertIsNone(solo.theme_consistency_score)
        self.assertIsNone(solo.competitor_concentration)
        self.assertIsNone(solo.opportunity.differentiation_score)
        self.assertIsNone(solo.opportunity.series_potential_score)
        self.assertEqual(
            solo.opportunity.primary_classification, MarketClassification.INSUFFICIENT_DATA
        )

    def test_rejects_invalid_analyzer_params_and_future_video(self) -> None:
        with self.assertRaises(AnalysisError):
            HeuristicAnalyzer(reference_time=datetime(2026, 12, 21, 12, 0))
        with self.assertRaises(AnalysisError):
            HeuristicAnalyzer(reference_time=self.ref_time, min_data_coverage=0.0)

        future_video = Video(
            video_id="VID-FUTURE",
            channel_id="CH-1",
            title="Future",
            published_at=datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc),
            view_count=100,
        )
        collection = CollectionResult(
            channels=(), videos=(future_video,), source="mock", is_synthetic=True
        )
        with self.assertRaises(AnalysisError):
            HeuristicAnalyzer(reference_time=self.ref_time).analyze(
                self.query, collection
            )


if __name__ == "__main__":
    unittest.main()
