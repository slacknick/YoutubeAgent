"""Coletor simulado com cenarios ficticios de mercado para videos infantis."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
import logging

from kids_agents.agents.youtube_researcher.collectors.base import (
    BaseCollector,
    CollectionResult,
    SearchObservation,
)
from kids_agents.agents.youtube_researcher.schemas import Channel, ResearchQuery, Video
from kids_agents.core.exceptions import CollectionError

logger = logging.getLogger(__name__)


def build_default_mock_channels() -> tuple[Channel, ...]:
    """Cria canais totalmente ficticios cobrindo diferentes niveis de concorrencia."""
    return (
        Channel(
            channel_id="MOCK-CH-001",
            name="Tiny Lantern Studio [FICTICIO]",
            country="US",
            language="en-US",
            subscriber_count=180_000,
            video_count=64,
            description="Canal ficticio de animacoes educativas e musicas (2-5 anos).",
            is_synthetic=True,
            source="mock",
        ),
        Channel(
            channel_id="MOCK-CH-002",
            name="Pebble Meadow Songs [FICTICIO]",
            country="US",
            language="en-US",
            subscriber_count=92_000,
            video_count=41,
            description="Canal ficticio focado em rotinas e musicas pre-escolares.",
            is_synthetic=True,
            source="mock",
        ),
        Channel(
            channel_id="MOCK-CH-003",
            name="Cozy Cloud Tales [FICTICIO]",
            country="US",
            language="en-US",
            subscriber_count=None,  # Intencionalmente indisponivel para testar dados ausentes.
            video_count=28,
            description="Canal ficticio de historias calmas com contagem de inscritos ausente.",
            is_synthetic=True,
            source="mock",
        ),
        Channel(
            channel_id="MOCK-CH-004",
            name="Rainbow Block Kids [FICTICIO]",
            country="US",
            language="en-US",
            subscriber_count=310_000,
            video_count=112,
            description="Canal ficticio grande atuando em temas populares saturados.",
            is_synthetic=True,
            source="mock",
        ),
        Channel(
            channel_id="MOCK-CH-005",
            name="Sunny Sprout Cartoons [FICTICIO]",
            country="US",
            language="en-US",
            subscriber_count=250_000,
            video_count=95,
            description="Canal ficticio concorrente em musicas de cores e formas.",
            is_synthetic=True,
            source="mock",
        ),
        Channel(
            channel_id="MOCK-CH-006",
            name="Paper Boat Animation [FICTICIO]",
            country="US",
            language="en-US",
            subscriber_count=140_000,
            video_count=53,
            description="Canal ficticio concorrente em animacoes infantis clasicas.",
            is_synthetic=True,
            source="mock",
        ),
        Channel(
            channel_id="MOCK-CH-007",
            name="Quiet Leaf Nursery [FICTICIO]",
            country="US",
            language="en-US",
            subscriber_count=45_000,
            video_count=19,
            description="Canal ficticio menor atuando em emocoes e atencao plena infantil.",
            is_synthetic=True,
            source="mock",
        ),
    )


def build_default_mock_videos() -> tuple[Video, ...]:
    """Cria uma base ficticia ilustrando 5 cenarios distintos de mercado.

    Cenarios representados:
      1. ``colors_and_shapes``: tema popular com concorrencia muito alta (4 canais).
      2. ``morning_routine``: tema com forte potencial de serie (episodios consistentes).
      3. ``emotions_mindfulness``: demanda moderada e pouca concorrencia (lacuna).
      4. ``space_dino_party``: video viral isolado que nao representa tendencia.
      5. ``alphabet_train``: tema com dados insuficientes (sem visualizacoes).
    """
    return (
        # --- Cenario 1: Tema popular com concorrencia muito alta ---
        Video(
            video_id="MOCK-VID-001",
            channel_id="MOCK-CH-001",
            title="Colors and Shapes Picnic Song | Preschool Animation [FICTICIO]",
            published_at=datetime(2026, 11, 20, 14, 0, tzinfo=timezone.utc),
            view_count=420_000,
            like_count=3_100,
            comment_count=None,
            duration_seconds=195,
            tags=("kids animation", "preschool song", "colors", "shapes"),
            category="animation_song",
            theme="colors_and_shapes",
            language="en-US",
            description="Animacao ficticia de cores e formas (alta concorrencia).",
            is_synthetic=True,
            source="mock",
        ),
        Video(
            video_id="MOCK-VID-002",
            channel_id="MOCK-CH-004",
            title="Learn Colors with Toy Trucks | Kids Song [FICTICIO]",
            published_at=datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc),
            view_count=380_000,
            like_count=2_900,
            comment_count=None,
            duration_seconds=185,
            tags=("colors", "preschool", "animation", "song"),
            category="animation_song",
            theme="colors_and_shapes",
            language="en-US",
            description="Video ficticio de grande concorrente sobre cores e formas.",
            is_synthetic=True,
            source="mock",
        ),
        Video(
            video_id="MOCK-VID-003",
            channel_id="MOCK-CH-005",
            title="Shape Parade Dance Party | Toddler Animation [FICTICIO]",
            published_at=datetime(2026, 12, 5, 16, 0, tzinfo=timezone.utc),
            view_count=290_000,
            like_count=2_150,
            comment_count=None,
            duration_seconds=175,
            tags=("shapes", "colors", "preschool song", "animation"),
            category="animation_song",
            theme="colors_and_shapes",
            language="en-US",
            description="Outro video ficticio popular em tema saturado.",
            is_synthetic=True,
            source="mock",
        ),
        Video(
            video_id="MOCK-VID-004",
            channel_id="MOCK-CH-006",
            title="Magic Paint Colors Song | Kids Story Animation [FICTICIO]",
            published_at=datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc),
            view_count=325_000,
            like_count=2_400,
            comment_count=None,
            duration_seconds=200,
            tags=("colors", "shapes", "story", "preschool", "animation"),
            category="animation_song",
            theme="colors_and_shapes",
            language="en-US",
            description="Quarto canal ficticio disputando o tema cores e formas.",
            is_synthetic=True,
            source="mock",
        ),
        # --- Cenario 2: Tema com potencial de serie ---
        Video(
            video_id="MOCK-VID-005",
            channel_id="MOCK-CH-002",
            title="Morning Routine Ep 1: Brush Your Teeth Song | Preschool [FICTICIO]",
            published_at=datetime(2026, 12, 11, 13, 30, tzinfo=timezone.utc),
            view_count=120_000,
            like_count=1_250,
            comment_count=None,
            duration_seconds=162,
            tags=("routine", "episode", "series", "preschool song", "daily habit"),
            category="series_song",
            theme="morning_routine",
            language="en-US",
            description="Episodio ficticio 1 de serie de rotina matinal.",
            is_synthetic=True,
            source="mock",
        ),
        Video(
            video_id="MOCK-VID-006",
            channel_id="MOCK-CH-002",
            title="Morning Routine Ep 2: Wash Your Hands Song | Preschool [FICTICIO]",
            published_at=datetime(2026, 12, 6, 13, 30, tzinfo=timezone.utc),
            view_count=165_000,
            like_count=1_620,
            comment_count=None,
            duration_seconds=158,
            tags=("routine", "episode", "series", "preschool song", "daily habit"),
            category="series_song",
            theme="morning_routine",
            language="en-US",
            description="Episodio ficticio 2 de serie de rotina matinal.",
            is_synthetic=True,
            source="mock",
        ),
        Video(
            video_id="MOCK-VID-007",
            channel_id="MOCK-CH-001",
            title="Morning Routine Ep 3: Tidy Up Toys Animation | Kids [FICTICIO]",
            published_at=datetime(2026, 11, 29, 14, 0, tzinfo=timezone.utc),
            view_count=220_000,
            like_count=2_100,
            comment_count=None,
            duration_seconds=170,
            tags=("routine", "episode", "series", "animation", "preschool"),
            category="series_song",
            theme="morning_routine",
            language="en-US",
            description="Episodio ficticio 3 com desempenho muito consistente.",
            is_synthetic=True,
            source="mock",
        ),
        # --- Cenario 3: Demanda moderada e pouca concorrencia (lacuna) ---
        Video(
            video_id="MOCK-VID-008",
            channel_id="MOCK-CH-007",
            title="Belly Breathing Bear | Calm Feelings Story for Preschool [FICTICIO]",
            published_at=datetime(2026, 12, 3, 19, 0, tzinfo=timezone.utc),
            view_count=48_000,
            like_count=710,
            comment_count=None,
            duration_seconds=240,
            tags=("feelings", "mindfulness", "calm story", "preschool", "habits"),
            category="story",
            theme="emotions_mindfulness",
            language="en-US",
            description="Historia calma ficticia sobre respiracao e emocoes (pouca concorrencia).",
            is_synthetic=True,
            source="mock",
        ),
        Video(
            video_id="MOCK-VID-009",
            channel_id="MOCK-CH-007",
            title="Listening to Big Feelings | Quiet Time Song for Kids [FICTICIO]",
            published_at=datetime(2026, 11, 25, 19, 0, tzinfo=timezone.utc),
            view_count=62_000,
            like_count=890,
            comment_count=None,
            duration_seconds=220,
            tags=("feelings", "mindfulness", "song", "preschool", "animation"),
            category="story",
            theme="emotions_mindfulness",
            language="en-US",
            description="Segundo video ficticio consistente com pouca concorrencia no nicho.",
            is_synthetic=True,
            source="mock",
        ),
        # --- Cenario 4: Video viral isolado que nao representa tendencia ---
        Video(
            video_id="MOCK-VID-010",
            channel_id="MOCK-CH-004",
            title="Space Dino Dance Explosion | Viral Kids Song [FICTICIO]",
            published_at=datetime(2026, 12, 16, 17, 0, tzinfo=timezone.utc),
            view_count=950_000,
            like_count=8_500,
            comment_count=None,
            duration_seconds=145,
            tags=("dinosaur", "space", "song", "animation", "preschool"),
            category="music",
            theme="space_dino_party",
            language="en-US",
            description="Pico viral ficticio isolado sem sustentacao nos demais videos do tema.",
            is_synthetic=True,
            source="mock",
        ),
        Video(
            video_id="MOCK-VID-011",
            channel_id="MOCK-CH-006",
            title="Space Dino Picnic Adventure | Kids Animation [FICTICIO]",
            published_at=datetime(2026, 10, 7, 17, 0, tzinfo=timezone.utc),
            view_count=5_200,
            like_count=48,
            comment_count=None,
            duration_seconds=190,
            tags=("dinosaur", "space", "animation", "preschool"),
            category="animation",
            theme="space_dino_party",
            language="en-US",
            description="Video ficticio de baixa tracao no mesmo tema do pico viral.",
            is_synthetic=True,
            source="mock",
        ),
        Video(
            video_id="MOCK-VID-012",
            channel_id="MOCK-CH-005",
            title="Sleepy Space Dino Story | Preschool [FICTICIO]",
            published_at=datetime(2026, 9, 22, 17, 0, tzinfo=timezone.utc),
            view_count=6_300,
            like_count=55,
            comment_count=None,
            duration_seconds=210,
            tags=("dinosaur", "space", "story", "preschool"),
            category="story",
            theme="space_dino_party",
            language="en-US",
            description="Outro video ficticio fraco no tema, evidenciando falta de tendencia.",
            is_synthetic=True,
            source="mock",
        ),
        # --- Cenario 5: Dados insuficientes (sem visualizacoes / sem inscritos) ---
        Video(
            video_id="MOCK-VID-013",
            channel_id="MOCK-CH-003",
            title="Alphabet Train Adventure | Original Kids Story [FICTICIO]",
            published_at=datetime(2026, 11, 28, 16, 0, tzinfo=timezone.utc),
            view_count=None,  # Intencionalmente indisponivel.
            like_count=None,
            comment_count=None,
            duration_seconds=260,
            tags=("alphabet", "story", "preschool", "animation"),
            category="story",
            theme="alphabet_train",
            language="en-US",
            description="Historia ficticia com metricas de visualizacao ausentes.",
            is_synthetic=True,
            source="mock",
        ),
        Video(
            video_id="MOCK-VID-014",
            channel_id="MOCK-CH-003",
            title="Alphabet Train Night Lullaby | Kids Song [FICTICIO]",
            published_at=datetime(2026, 12, 8, 16, 0, tzinfo=timezone.utc),
            view_count=None,  # Intencionalmente indisponivel.
            like_count=None,
            comment_count=None,
            duration_seconds=240,
            tags=("alphabet", "song", "preschool", "animation"),
            category="story",
            theme="alphabet_train",
            language="en-US",
            description="Segundo video ficticio sem dados para validar classificacao insufficient_data.",
            is_synthetic=True,
            source="mock",
        ),
    )


class MockCollector(BaseCollector):
    """Fornece dados ficticios em memoria para desenvolvimento e validacao local."""

    def __init__(
        self,
        channels: tuple[Channel, ...] | None = None,
        videos: tuple[Video, ...] | None = None,
    ) -> None:
        self._channels = build_default_mock_channels() if channels is None else tuple(channels)
        self._videos = build_default_mock_videos() if videos is None else tuple(videos)

    @property
    def source_name(self) -> str:
        return "mock"

    @property
    def is_synthetic(self) -> bool:
        return True

    def _matches_query(self, video: Video, channel: Channel | None, query: ResearchQuery) -> bool:
        if channel and channel.country and channel.country.upper() != query.country:
            return False
        if video.language and video.language.lower() != query.language.lower():
            return False

        searchable_parts = [
            video.title,
            video.description or "",
            video.category or "",
            video.theme or "",
            " ".join(video.tags),
        ]
        haystack = " ".join(searchable_parts).lower()
        return any(keyword.lower() in haystack for keyword in query.keywords)

    def collect(self, query: ResearchQuery) -> CollectionResult:
        """Filtra a base ficticia conforme os criterios de ``query``."""
        try:
            channel_by_id = {channel.channel_id: channel for channel in self._channels}
            selected: dict[str, Video] = {}
            observations: list[SearchObservation] = []
            collected_at = datetime.now(timezone.utc)
            for keyword in query.keywords:
                keyword_query = ResearchQuery(
                    keywords=(keyword,), country=query.country, language=query.language,
                    target_age_min=query.target_age_min, target_age_max=query.target_age_max,
                    max_results=query.max_results, segment=query.segment, order=query.order,
                    published_after=query.published_after, published_before=query.published_before,
                )
                matches = [v for v in self._videos if self._matches_query(v, channel_by_id.get(v.channel_id), keyword_query)][:query.max_results]
                observations.extend(
                    SearchObservation(keyword, video.video_id, position, collected_at)
                    for position, video in enumerate(matches, start=1)
                )
                for video in matches:
                    prior = selected.get(video.video_id)
                    keywords = tuple(dict.fromkeys((*(prior.matched_keywords if prior else ()), keyword)))
                    selected[video.video_id] = replace(video, matched_keywords=keywords)
            matched_videos = list(selected.values())

            used_channel_ids = {video.channel_id for video in matched_videos}
            matched_channels = tuple(
                channel
                for channel in self._channels
                if channel.channel_id in used_channel_ids
            )
        except Exception as exc:
            raise CollectionError(f"Falha ao coletar dados ficticios: {exc}") from exc

        logger.info(
            "Coleta ficticia concluida: %d videos e %d canais encontrados (fonte=%s).",
            len(matched_videos),
            len(matched_channels),
            self.source_name,
        )
        return CollectionResult(
            channels=matched_channels,
            videos=tuple(matched_videos),
            source=self.source_name,
            is_synthetic=True,
            collected_at=collected_at,
            collected_at_min=collected_at,
            collected_at_max=collected_at,
            fresh_video_ids=tuple(video.video_id for video in matched_videos),
            fresh_channel_ids=tuple(channel.channel_id for channel in matched_channels),
            fresh_video_collected_at=tuple((video.video_id, collected_at) for video in matched_videos),
            fresh_channel_collected_at=tuple((channel.channel_id, collected_at) for channel in matched_channels),
            search_results=tuple(observations),
        )
