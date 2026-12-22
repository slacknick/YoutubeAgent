"""Testes de integracao do pipeline e da CLI do YouTube Researcher."""

from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from kids_agents.agents.youtube_researcher.analyzers import BaseAnalyzer, HeuristicAnalyzer
from kids_agents.agents.youtube_researcher.cli import main as cli_main
from kids_agents.agents.youtube_researcher.collectors import (
    BaseCollector,
    CollectionResult,
    MockCollector,
)
from kids_agents.agents.youtube_researcher.pipeline import YouTubeResearcherPipeline
from kids_agents.agents.youtube_researcher.reporters import BaseReporter, MarkdownReporter
from kids_agents.agents.youtube_researcher.schemas import ResearchQuery, ResearchReport
from kids_agents.core.exceptions import (
    AnalysisError,
    CollectionError,
    ReportGenerationError,
)


class _FailingCollector(BaseCollector):
    @property
    def source_name(self) -> str:
        return "failing"

    @property
    def is_synthetic(self) -> bool:
        return True

    def collect(self, query: ResearchQuery) -> CollectionResult:
        raise RuntimeError("boom collector")


class _FailingAnalyzer(BaseAnalyzer):
    def analyze(self, query: ResearchQuery, collection: CollectionResult) -> ResearchReport:
        raise RuntimeError("boom analyzer")


class _FailingReporter(BaseReporter):
    def render(self, report: ResearchReport) -> str:
        raise RuntimeError("boom reporter")


class TestPipelineAndCLI(unittest.TestCase):
    def test_pipeline_end_to_end_saves_report(self) -> None:
        ref_time = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
        pipeline = YouTubeResearcherPipeline(
            collector=MockCollector(),
            analyzer=HeuristicAnalyzer(reference_time=ref_time),
            reporter=MarkdownReporter(),
        )
        query = ResearchQuery(keywords=("animation", "song", "story"), max_results=10)

        with TemporaryDirectory() as tmp_dir:
            output_file = Path(tmp_dir) / "report.md"
            result = pipeline.run(query, output_path=output_file)

            self.assertEqual(result.output_path, output_file)
            self.assertTrue(output_file.exists())
            self.assertGreater(result.report.total_videos, 0)
            self.assertTrue(result.report.is_synthetic)
            self.assertIn("DADOS FICTICIOS", result.rendered_report)
            self.assertEqual(
                output_file.read_text(encoding="utf-8"), result.rendered_report
            )

    def test_pipeline_wraps_unexpected_stage_errors(self) -> None:
        query = ResearchQuery(keywords=("animation",))
        ref_time = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)

        with self.assertRaises(CollectionError):
            YouTubeResearcherPipeline(
                collector=_FailingCollector(),
                analyzer=HeuristicAnalyzer(reference_time=ref_time),
                reporter=MarkdownReporter(),
            ).run(query)

        with self.assertRaises(AnalysisError):
            YouTubeResearcherPipeline(
                collector=MockCollector(),
                analyzer=_FailingAnalyzer(),
                reporter=MarkdownReporter(),
            ).run(query)

        with self.assertRaises(ReportGenerationError):
            YouTubeResearcherPipeline(
                collector=MockCollector(),
                analyzer=HeuristicAnalyzer(reference_time=ref_time),
                reporter=_FailingReporter(),
            ).run(query)

    def test_cli_generates_report_file(self) -> None:
        with TemporaryDirectory() as tmp_dir:
            output_file = Path(tmp_dir) / "cli_report.md"
            database_file = Path(tmp_dir) / "history.db"
            exit_code = cli_main(
                ["--keywords", "animation", "song", "--max-results", "3", "--output", str(output_file), "--database", str(database_file)]
            )
            self.assertEqual(exit_code, 0)
            self.assertTrue(output_file.exists())
            content = output_file.read_text(encoding="utf-8")
            self.assertIn("YouTube Researcher", content)
            self.assertIn("DADOS FICTICIOS", content)


if __name__ == "__main__":
    unittest.main()
