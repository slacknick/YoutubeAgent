"""Geradores de relatorio do agente YouTube Researcher."""

from kids_agents.agents.youtube_researcher.reporters.base import BaseReporter
from kids_agents.agents.youtube_researcher.reporters.markdown_reporter import (
    MarkdownReporter,
)

__all__ = ["BaseReporter", "MarkdownReporter"]
