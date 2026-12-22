"""Gerador de relatorios em formato Markdown para o YouTube Researcher."""

from __future__ import annotations

import logging
from pathlib import Path

from kids_agents.agents.youtube_researcher.reporters.base import BaseReporter
from kids_agents.agents.youtube_researcher.schemas import ResearchReport
from kids_agents.core.exceptions import ReportGenerationError

logger = logging.getLogger(__name__)


def _format_int(value: int | None) -> str:
    if value is None:
        return "N/D"
    return f"{value:,}".replace(",", ".")


def _format_float(value: float | None, decimals: int = 2, suffix: str = "") -> str:
    if value is None:
        return "N/D"
    formatted = f"{value:,.{decimals}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{formatted}{suffix}"


def _escape_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


class MarkdownReporter(BaseReporter):
    """Renderiza e opcionalmente persiste relatorios em Markdown legivel."""

    def render(self, report: ResearchReport) -> str:
        """Gera o conteudo Markdown completo a partir de ``ResearchReport``."""
        try:
            lines: list[str] = [
                "# Relatorio de Pesquisa — YouTube Researcher",
                "",
            ]

            if report.is_synthetic:
                lines.extend(
                    [
                        "> **AVISO IMPORTANTE — DADOS FICTICIOS (SIMULADOS):** Este relatorio foi gerado com "
                        f"dados simulados (`source={report.data_source}`) apenas para "
                        "desenvolvimento e validacao tecnica. Nenhuma metrica ou classificacao "
                        "abaixo representa dados reais de canais ou videos do YouTube.",
                        "",
                    ]
                )
            else:
                lines.extend(
                    [
                        "> **FONTE REAL — AMOSTRA PESQUISADA:** Este relatorio contem dados reais "
                        f"coletados de `{report.data_source}`. As metricas refletem apenas a "
                        "amostra retornada para os parametros configurados e NAO representam todo "
                        "o mercado americano do YouTube.",
                        "",
                    ]
                )

            relevance_lang = report.query.language.split("-", maxsplit=1)[0].lower()
            collected_str = (
                report.collected_at.strftime("%Y-%m-%d %H:%M:%S UTC")
                if report.collected_at is not None
                else "N/D"
            )
            collected_min = report.collected_at_min or report.collected_at
            collected_max = report.collected_at_max or report.collected_at
            pub_window = (
                f"{report.query.published_after.strftime('%Y-%m-%dT%H:%M:%SZ') if report.query.published_after else 'N/D'} "
                f"ate {report.query.published_before.strftime('%Y-%m-%dT%H:%M:%SZ') if report.query.published_before else 'N/D'}"
            )

            lines.extend(
                [
                    "## Parametros da Pesquisa",
                    "",
                    f"- **Relatorio gerado em (UTC):** {report.generated_at.strftime('%Y-%m-%d %H:%M:%S UTC')}",
                    f"- **Dados coletados em (UTC):** {collected_str}",
                    f"- **Intervalo de coleta dos dados (UTC):** "
                    f"{collected_min.strftime('%Y-%m-%d %H:%M:%S UTC') if collected_min else 'N/D'} "
                    f"até {collected_max.strftime('%Y-%m-%d %H:%M:%S UTC') if collected_max else 'N/D'}",
                    f"- **Cache:** { {'none': 'não utilizado', 'cache': 'todos os dados vieram do cache', 'mixed': 'dados cacheados e recém-coletados'}.get(report.cache_status, 'N/D')}",
                    f"- **Fonte de dados:** `{report.data_source}` "
                    f"({'ficticia/simulada' if report.is_synthetic else 'real'})",
                    f"- **Mercado-alvo:** `regionCode={report.query.country}` | "
                    f"Idioma interno: `{report.query.language}` (`relevanceLanguage={relevance_lang}`) | "
                    f"Faixa etaria: {report.query.target_age_min}–{report.query.target_age_max} anos",
                    f"- **Ordenacao (`order`):** `{report.query.order}` | "
                    f"Limite por keyword (`max_results`): {report.query.max_results}",
                    f"- **Janela de publicacao:** {pub_window}",
                    f"- **Segmento:** `{report.query.segment}`",
                    f"- **Palavras-chave:** {', '.join(f'`{kw}`' for kw in report.query.keywords)}",
                    f"- **Tamanho da amostra:** {report.total_videos} videos unicos, "
                    f"{report.total_channels} canais distintos, {report.total_themes} temas associados",
                    f"- **Consumo da execucao:** search_calls={report.search_calls_used} | "
                    f"general_quota={report.general_quota_used} | cache_hits={report.cache_hits}",
                    "",
                    "## Resumo Executivo",
                    "",
                ]
            )
            if report.cache_status == "mixed":
                lines.append(
                    "- **Aviso de proveniência:** parte dos dados foi reutilizada do cache e parte foi coletada nesta execução."
                )

            for note in report.summary_notes:
                lines.append(f"- {note}")
            if report.is_sample:
                lines.append(
                    "- **Escopo amostral:** esta pesquisa nao representa todo o mercado americano; "
                    "regionCode nao indica a localizacao do criador do video."
                )
            lines.append(
                "- **Nota sobre `views_per_day`:** trata-se da media acumulada desde a publicacao "
                "(nao crescimento diario observado)."
            )

            if report.sampling_notes:
                lines.extend(["", "### Notas da Coleta", ""])
                for note in report.sampling_notes:
                    lines.append(f"- {note}")

            lines.extend(["", "## Oportunidades de Mercado (por Tema)", ""])

            if not report.theme_opportunities:
                lines.append("Nenhum tema avaliado para os criterios informados.")
            else:
                lines.extend(
                    [
                        "| Tema | Classificacao | OpportunityScore | Videos/Canais | Demanda | Diferenciacao | Series | Consistencia | HHI | Recorrencia | Pico isolado? |",
                        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
                    ]
                )
                for item in report.theme_opportunities:
                    opp = item.opportunity
                    lines.append(
                        "| "
                        + " | ".join(
                            [
                                f"`{_escape_cell(item.theme)}`",
                                f"`{opp.primary_classification.value}`",
                                _format_float(opp.overall_score, decimals=1),
                                f"{item.valid_video_count}/{item.unique_channel_count}",
                                _format_float(opp.theme_demand_score, decimals=1),
                                _format_float(opp.differentiation_score, decimals=1),
                                _format_float(opp.series_potential_score, decimals=1),
                                _format_float(item.theme_consistency_score, decimals=1),
                                _format_float(item.competitor_concentration, decimals=3),
                                _format_float(item.theme_recurrence_score, decimals=1),
                                "sim" if item.is_isolated_spike else "nao",
                            ]
                        )
                        + " |"
                    )

                lines.extend(["", "### Detalhamento por Tema", ""])
                for index, item in enumerate(report.theme_opportunities, start=1):
                    opp = item.opportunity
                    all_labels = ", ".join(f"`{label.value}`" for label in opp.classifications)
                    lines.extend(
                        [
                            f"#### {index}. `{item.theme}` — `{opp.primary_classification.value}`",
                            "",
                            f"- **Classificacoes aplicaveis:** {all_labels}",
                            f"- **OpportunityScore:** {_format_float(opp.overall_score, decimals=1)} "
                            f"(cobertura de pesos: {_format_float(opp.available_weight_coverage * 100, decimals=0, suffix='%')})",
                            f"- **Amostra:** {item.video_count} videos coletados ({item.valid_video_count} com visualizacoes) "
                            f"em {item.unique_channel_count} canal(is) distinto(s)",
                            f"- **Dimensoes separadas:** "
                            f"demanda={_format_float(opp.theme_demand_score, decimals=1)} | "
                            f"diferenciacao={_format_float(opp.differentiation_score, decimals=1)} | "
                            f"series={_format_float(opp.series_potential_score, decimals=1)} | "
                            f"desempenho_relativo={_format_float(opp.relative_performance_score, decimals=1)}",
                            f"- **Indicadores:** "
                            f"mediana_views/dia={_format_float(item.median_views_per_day, decimals=2)} | "
                            f"mediana_views/inscritos={_format_float(item.median_views_to_subscribers_ratio, decimals=2, suffix='x')} | "
                            f"recencia_media={_format_float(item.avg_recency_score, decimals=1)} | "
                            f"consistencia={_format_float(item.theme_consistency_score, decimals=1)} | "
                            f"HHI={_format_float(item.competitor_concentration, decimals=3)} | "
                            f"recorrencia={_format_float(item.theme_recurrence_score, decimals=1)}",
                            f"- **Pico viral isolado detectado:** {'sim' if item.is_isolated_spike else 'nao'}",
                        ]
                    )
                    if opp.criteria_notes:
                        lines.append("- **Criterios do escore:**")
                        for note in opp.criteria_notes:
                            lines.append(f"  - {note}")
                    if item.rationale:
                        lines.append("- **Justificativa:**")
                        for reason in item.rationale:
                            lines.append(f"  - {reason}")
                    if item.limitations:
                        lines.append("- **Limitacoes deste tema:**")
                        for lim in item.limitations:
                            lines.append(f"  - {lim}")
                    lines.append("")

            lines.extend(["## Analise Individual de Videos", ""])

            if not report.analyses:
                lines.append("Nenhum video encontrado para os criterios informados.")
            else:
                lines.extend(
                    [
                        "| Video | Tema | Canal | Visualizacoes | Idade (d) | Media/dia | Views/Inscritos | Popularidade | Desemp. Relativo | Recencia | Potencial |",
                        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
                    ]
                )
                for item in report.analyses:
                    channel_name = item.channel.name if item.channel is not None else "N/D"
                    lines.append(
                        "| "
                        + " | ".join(
                            [
                                _escape_cell(item.video.title),
                                f"`{_escape_cell(', '.join(item.theme_keys))}`",
                                _escape_cell(channel_name),
                                _format_int(item.view_count),
                                str(item.age_days),
                                _format_float(item.views_per_day, decimals=2),
                                _format_float(item.views_to_subscribers_ratio, decimals=2, suffix="x"),
                                _format_float(item.popularity_score, decimals=1),
                                _format_float(item.relative_performance_score, decimals=1),
                                _format_float(item.recency_score, decimals=1),
                                item.opportunity_level.value,
                            ]
                        )
                        + " |"
                    )

                lines.extend(["", "### Detalhamento por Video", ""])
                for index, item in enumerate(report.analyses, start=1):
                    channel_name = item.channel.name if item.channel is not None else "N/D"
                    subs = _format_int(item.channel.subscriber_count if item.channel else None)
                    ch_total_views = _format_int(item.channel.total_view_count if item.channel else None)
                    ch_videos = _format_int(item.channel.video_count if item.channel else None)
                    likes = _format_int(item.video.like_count)
                    comments = _format_int(item.video.comment_count)
                    themes_label = ", ".join(f"`{t}`" for t in item.theme_keys)
                    cat_id = f"`{item.video.category_id}`" if item.video.category_id else "N/D"
                    lines.extend(
                        [
                            f"#### {index}. {item.video.title}",
                            "",
                            f"- **ID do video:** `{item.video.video_id}` | **Associacoes tematicas:** {themes_label} | **categoryId:** {cat_id}",
                            f"- **Canal:** {channel_name} (`{item.video.channel_id}`) — Inscritos: {subs} | Views totais do canal: {ch_total_views} | Videos do canal: {ch_videos}",
                            f"- **Publicado em (UTC):** {item.video.published_at.strftime('%Y-%m-%d %H:%M UTC')}",
                            f"- **Visualizacoes:** {_format_int(item.view_count)} | "
                            f"Curtidas: {likes} | Comentarios: {comments}",
                            f"- **Idade:** {item.age_days} dias | "
                            f"Media acumulada/dia (`views_per_day`): {_format_float(item.views_per_day, decimals=2)} | "
                            f"Recencia: {_format_float(item.recency_score, decimals=1)}",
                            f"- **Popularidade:** {_format_float(item.popularity_score, decimals=1)} | "
                            f"**Desempenho relativo:** {_format_float(item.relative_performance_score, decimals=1)} "
                            f"({_format_float(item.views_to_subscribers_ratio, decimals=2, suffix='x')})",
                            f"- **Classificacao preliminar do video:** `{item.opportunity_level.value}` "
                            f"(escore individual: {_format_float(item.opportunity_score, decimals=1)})",
                        ]
                    )
                    if item.rationale:
                        lines.append("- **Observacoes:**")
                        for reason in item.rationale:
                            lines.append(f"  - {reason}")
                    lines.append("")

            if report.methodology_notes:
                lines.extend(["## Notas Metodologicas", ""])
                for note in report.methodology_notes:
                    lines.append(f"- {note}")
                lines.append("")

            if report.indicator_limitations:
                lines.extend(["## Limitacoes dos Indicadores", ""])
                for limitation in report.indicator_limitations:
                    lines.append(f"- {limitation}")
                lines.append("")

            return "\n".join(lines).rstrip() + "\n"
        except Exception as exc:
            raise ReportGenerationError(f"Falha ao renderizar relatorio Markdown: {exc}") from exc

    def save(self, report: ResearchReport, output_path: Path) -> Path:
        """Renderiza e salva o relatorio Markdown em ``output_path``."""
        content = self.render(report)
        try:
            target = Path(output_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        except OSError as exc:
            raise ReportGenerationError(
                f"Falha ao gravar relatorio em '{output_path}': {exc}"
            ) from exc

        logger.info("Relatorio Markdown salvo em: %s", target)
        return target
