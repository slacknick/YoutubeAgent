"""Testes para BaseReporter e MarkdownReporter."""

from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from kids_agents.agents.youtube_researcher.analyzers import HeuristicAnalyzer
from kids_agents.agents.youtube_researcher.collectors import MockCollector
from kids_agents.agents.youtube_researcher.reporters import BaseReporter, MarkdownReporter
from kids_agents.agents.youtube_researcher.schemas import (
    Channel,
    MarketClassification,
    OpportunityLevel,
    OpportunityScore,
    OpportunityWeights,
    ResearchQuery,
    ResearchReport,
    ThemeOpportunity,
    Video,
    VideoAnalysis,
)


class TestReporters(unittest.TestCase):
    def setUp(self) -> None:
        self.query = ResearchQuery(
            keywords=("animation", "song", "story", "preschool"),
            max_results=25,
        )
        self.now = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)

    def test_base_reporter_is_abstract(self) -> None:
        with self.assertRaises(TypeError):
            BaseReporter()  # type: ignore[abstract]

    def test_markdown_reporter_warns_synthetic_and_renders_nd(self) -> None:
        channel = Channel(
            channel_id="MOCK-CH-1",
            name="Studio | Demo",
            subscriber_count=None,
            is_synthetic=True,
            source="mock",
        )
        video = Video(
            video_id="MOCK-VID-1",
            channel_id="MOCK-CH-1",
            title="Lullaby | Song",
            published_at=datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc),
            view_count=None,
            theme="sleep",
            is_synthetic=True,
            source="mock",
        )
        analysis = VideoAnalysis(
            video=video,
            channel=channel,
            view_count=None,
            age_days=20,
            views_per_day=None,
            views_to_subscribers_ratio=None,
            recency_score=75.0,
            popularity_score=None,
            relative_performance_score=None,
            opportunity_level=OpportunityLevel.INSUFFICIENT_DATA,
            opportunity_score=None,
            theme_key="sleep",
            rationale=("Metricas ausentes.",),
        )
        theme_opp = ThemeOpportunity(
            theme="sleep",
            video_count=1,
            valid_video_count=0,
            unique_channel_count=0,
            median_views_per_day=None,
            median_views_to_subscribers_ratio=None,
            avg_recency_score=None,
            theme_consistency_score=None,
            competitor_concentration=None,
            theme_recurrence_score=None,
            is_isolated_spike=False,
            opportunity=OpportunityScore(
                overall_score=None,
                theme_demand_score=None,
                differentiation_score=None,
                series_potential_score=None,
                relative_performance_score=None,
                weights_used=OpportunityWeights(),
                available_weight_coverage=0.0,
                primary_classification=MarketClassification.INSUFFICIENT_DATA,
                classifications=(MarketClassification.INSUFFICIENT_DATA,),
            ),
        )
        report = ResearchReport(
            query=self.query,
            generated_at=self.now,
            data_source="mock",
            is_synthetic=True,
            channels=(channel,),
            analyses=(analysis,),
            theme_opportunities=(theme_opp,),
            summary_notes=("Resumo de teste.",),
            methodology_notes=("Nota metodologica.",),
            indicator_limitations=("Limitacao de teste.",),
        )

        reporter = MarkdownReporter()
        markdown = reporter.render(report)

        self.assertIn("DADOS FICTICIOS", markdown)
        self.assertIn("## Oportunidades de Mercado (por Tema)", markdown)
        self.assertIn("`insufficient_data`", markdown)
        self.assertIn("Lullaby \\| Song", markdown)
        self.assertIn("Studio \\| Demo", markdown)
        self.assertIn("N/D", markdown)
        self.assertIn("## Limitacoes dos Indicadores", markdown)

        with TemporaryDirectory() as tmp_dir:
            target = Path(tmp_dir) / "nested" / "report.md"
            saved = reporter.save(report, target)
            self.assertTrue(saved.exists())
            self.assertEqual(saved.read_text(encoding="utf-8"), markdown)

    def test_markdown_reporter_renders_full_mock_scenarios(self) -> None:
        collection = MockCollector().collect(self.query)
        report = HeuristicAnalyzer(reference_time=self.now).analyze(self.query, collection)
        markdown = MarkdownReporter().render(report)

        for label in ("high_demand", "market_gap", "series_potential", "insufficient_data"):
            self.assertIn(f"`{label}`", markdown)
        self.assertIn("Pico viral isolado detectado", markdown)

    def test_markdown_reporter_handles_empty_results(self) -> None:
        report = ResearchReport(
            query=self.query,
            generated_at=self.now,
            data_source="mock",
            is_synthetic=True,
            channels=(),
            analyses=(),
        )
        markdown = MarkdownReporter().render(report)
        self.assertIn("Nenhum tema avaliado", markdown)
        self.assertIn("Nenhum video encontrado", markdown)


if __name__ == "__main__":
    unittest.main()
