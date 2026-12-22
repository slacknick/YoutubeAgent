"""Carregamento e validacao de configuracoes via variaveis de ambiente."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import os
from pathlib import Path

from kids_agents.core.exceptions import ConfigurationError
from kids_agents.core.logging_config import VALID_LOG_LEVELS

DEFAULT_ENV = "development"
DEFAULT_LOG_LEVEL = "INFO"
DEFAULT_COUNTRY = "US"
DEFAULT_LANGUAGE = "en-US"
DEFAULT_AGE_MIN = 2
DEFAULT_AGE_MAX = 5
DEFAULT_SEGMENT = "original_kids_animation_songs_stories"
DEFAULT_REPORTS_DIR = Path("data/reports")

DEFAULT_YOUTUBE_CACHE_DIR = Path("data/cache/youtube")
DEFAULT_SEARCH_CACHE_TTL_SECONDS = 86_400
DEFAULT_VIDEOS_CACHE_TTL_SECONDS = 43_200
DEFAULT_CHANNELS_CACHE_TTL_SECONDS = 259_200
DEFAULT_YOUTUBE_REQUEST_TIMEOUT_SECONDS = 15

DEFAULT_SEARCH_MAX_CALLS_PER_RUN = 20
DEFAULT_SEARCH_DAILY_CALL_LIMIT = 80
DEFAULT_YOUTUBE_MAX_GENERAL_QUOTA_PER_RUN = 500
DEFAULT_YOUTUBE_DAILY_GENERAL_QUOTA_LIMIT = 2_000
DEFAULT_YOUTUBE_QUOTA_STATE_PATH = Path("data/cache/youtube/quota_state.json")
DEFAULT_YOUTUBE_RESEARCH_DB_PATH = Path("data/youtube_research.db")


@dataclass(frozen=True, slots=True)
class AppConfig:
    """Configuracoes imutaveis da aplicacao carregadas do ambiente.

    Credenciais futuras permanecem opcionais e nunca possuem valores padrao
    embutidos no codigo.
    """

    app_env: str = DEFAULT_ENV
    log_level: str = DEFAULT_LOG_LEVEL
    target_country: str = DEFAULT_COUNTRY
    target_language: str = DEFAULT_LANGUAGE
    target_age_min: int = DEFAULT_AGE_MIN
    target_age_max: int = DEFAULT_AGE_MAX
    target_segment: str = DEFAULT_SEGMENT
    reports_dir: Path = DEFAULT_REPORTS_DIR
    youtube_api_key: str | None = None
    ai_api_key: str | None = None
    youtube_cache_dir: Path = DEFAULT_YOUTUBE_CACHE_DIR
    youtube_search_cache_ttl_seconds: int = DEFAULT_SEARCH_CACHE_TTL_SECONDS
    youtube_videos_cache_ttl_seconds: int = DEFAULT_VIDEOS_CACHE_TTL_SECONDS
    youtube_channels_cache_ttl_seconds: int = DEFAULT_CHANNELS_CACHE_TTL_SECONDS
    youtube_request_timeout_seconds: int = DEFAULT_YOUTUBE_REQUEST_TIMEOUT_SECONDS
    search_max_calls_per_run: int = DEFAULT_SEARCH_MAX_CALLS_PER_RUN
    search_daily_call_limit: int = DEFAULT_SEARCH_DAILY_CALL_LIMIT
    youtube_max_general_quota_per_run: int = DEFAULT_YOUTUBE_MAX_GENERAL_QUOTA_PER_RUN
    youtube_daily_general_quota_limit: int = DEFAULT_YOUTUBE_DAILY_GENERAL_QUOTA_LIMIT
    youtube_quota_state_path: Path = DEFAULT_YOUTUBE_QUOTA_STATE_PATH
    youtube_research_db_path: Path = DEFAULT_YOUTUBE_RESEARCH_DB_PATH

    def __post_init__(self) -> None:
        if not self.app_env.strip():
            raise ConfigurationError("APP_ENV nao pode ser vazio.")

        normalized_log_level = self.log_level.strip().upper()
        if normalized_log_level not in VALID_LOG_LEVELS:
            allowed = ", ".join(sorted(VALID_LOG_LEVELS))
            raise ConfigurationError(
                f"LOG_LEVEL invalido: {self.log_level!r}. Valores permitidos: {allowed}."
            )
        object.__setattr__(self, "log_level", normalized_log_level)

        if len(self.target_country.strip()) != 2:
            raise ConfigurationError(
                f"TARGET_COUNTRY deve ser um codigo ISO de 2 letras; recebido: {self.target_country!r}."
            )
        object.__setattr__(self, "target_country", self.target_country.strip().upper())

        if not self.target_language.strip():
            raise ConfigurationError("TARGET_LANGUAGE nao pode ser vazio.")
        object.__setattr__(self, "target_language", self.target_language.strip())

        if self.target_age_min < 0 or self.target_age_max < self.target_age_min:
            raise ConfigurationError(
                "Faixa etaria invalida: TARGET_AGE_MIN deve ser >= 0 e <= TARGET_AGE_MAX."
            )

        if not self.target_segment.strip():
            raise ConfigurationError("TARGET_SEGMENT nao pode ser vazio.")
        object.__setattr__(self, "target_segment", self.target_segment.strip())

        for field_name, value in (
            ("YOUTUBE_SEARCH_CACHE_TTL_SECONDS", self.youtube_search_cache_ttl_seconds),
            ("YOUTUBE_VIDEOS_CACHE_TTL_SECONDS", self.youtube_videos_cache_ttl_seconds),
            ("YOUTUBE_CHANNELS_CACHE_TTL_SECONDS", self.youtube_channels_cache_ttl_seconds),
        ):
            if value < 0:
                raise ConfigurationError(f"{field_name} nao pode ser negativo; recebido: {value}.")

        for field_name, value in (
            ("YOUTUBE_REQUEST_TIMEOUT_SECONDS", self.youtube_request_timeout_seconds),
            ("SEARCH_MAX_CALLS_PER_RUN", self.search_max_calls_per_run),
            ("SEARCH_DAILY_CALL_LIMIT", self.search_daily_call_limit),
            ("YOUTUBE_MAX_GENERAL_QUOTA_PER_RUN", self.youtube_max_general_quota_per_run),
            ("YOUTUBE_DAILY_GENERAL_QUOTA_LIMIT", self.youtube_daily_general_quota_limit),
        ):
            if value <= 0:
                raise ConfigurationError(f"{field_name} deve ser maior que zero; recebido: {value}.")

        object.__setattr__(self, "reports_dir", Path(self.reports_dir))
        object.__setattr__(self, "youtube_cache_dir", Path(self.youtube_cache_dir))
        object.__setattr__(self, "youtube_quota_state_path", Path(self.youtube_quota_state_path))
        object.__setattr__(self, "youtube_research_db_path", Path(self.youtube_research_db_path))

    @property
    def has_youtube_api_key(self) -> bool:
        """Indica se uma chave da YouTube Data API foi configurada."""
        return bool(self.youtube_api_key)

    @property
    def has_ai_api_key(self) -> bool:
        """Indica se uma chave futura de API de IA foi configurada."""
        return bool(self.ai_api_key)

    def __repr__(self) -> str:
        """Evita expor credenciais em logs ou tracebacks."""
        return (
            f"AppConfig(app_env={self.app_env!r}, log_level={self.log_level!r}, "
            f"target_country={self.target_country!r}, target_language={self.target_language!r}, "
            f"target_age_min={self.target_age_min}, target_age_max={self.target_age_max}, "
            f"target_segment={self.target_segment!r}, reports_dir={self.reports_dir!r}, "
            f"youtube_api_key={'<set>' if self.youtube_api_key else None}, "
            f"ai_api_key={'<set>' if self.ai_api_key else None}, "
            f"search_max_calls_per_run={self.search_max_calls_per_run}, "
            f"search_daily_call_limit={self.search_daily_call_limit}, "
            f"youtube_max_general_quota_per_run={self.youtube_max_general_quota_per_run}, "
            f"youtube_daily_general_quota_limit={self.youtube_daily_general_quota_limit})"
        )


def _get_optional_secret(environ: Mapping[str, str], name: str) -> str | None:
    raw = environ.get(name)
    if raw is None:
        return None
    stripped = raw.strip()
    return stripped or None


def _get_int(environ: Mapping[str, str], name: str, default: int) -> int:
    raw = environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError as exc:
        raise ConfigurationError(
            f"Variavel {name} deve ser um numero inteiro; recebido: {raw!r}."
        ) from exc


def _get_path(environ: Mapping[str, str], name: str, default: Path) -> Path:
    raw = environ.get(name, "").strip()
    return Path(raw) if raw else default


def load_config(environ: Mapping[str, str] | None = None) -> AppConfig:
    """Carrega ``AppConfig`` a partir de variaveis de ambiente.

    Args:
        environ: Mapeamento opcional usado no lugar de ``os.environ`` (util em testes).

    Returns:
        Instancia validada de ``AppConfig``.

    Raises:
        ConfigurationError: Se alguma variavel possuir valor invalido.
    """
    env = os.environ if environ is None else environ

    return AppConfig(
        app_env=env.get("APP_ENV", DEFAULT_ENV).strip() or DEFAULT_ENV,
        log_level=env.get("LOG_LEVEL", DEFAULT_LOG_LEVEL).strip() or DEFAULT_LOG_LEVEL,
        target_country=env.get("TARGET_COUNTRY", DEFAULT_COUNTRY).strip() or DEFAULT_COUNTRY,
        target_language=env.get("TARGET_LANGUAGE", DEFAULT_LANGUAGE).strip() or DEFAULT_LANGUAGE,
        target_age_min=_get_int(env, "TARGET_AGE_MIN", DEFAULT_AGE_MIN),
        target_age_max=_get_int(env, "TARGET_AGE_MAX", DEFAULT_AGE_MAX),
        target_segment=env.get("TARGET_SEGMENT", DEFAULT_SEGMENT).strip() or DEFAULT_SEGMENT,
        reports_dir=_get_path(env, "REPORTS_DIR", DEFAULT_REPORTS_DIR),
        youtube_api_key=_get_optional_secret(env, "YOUTUBE_API_KEY"),
        ai_api_key=_get_optional_secret(env, "AI_API_KEY"),
        youtube_cache_dir=_get_path(env, "YOUTUBE_CACHE_DIR", DEFAULT_YOUTUBE_CACHE_DIR),
        youtube_search_cache_ttl_seconds=_get_int(
            env, "YOUTUBE_SEARCH_CACHE_TTL_SECONDS", DEFAULT_SEARCH_CACHE_TTL_SECONDS
        ),
        youtube_videos_cache_ttl_seconds=_get_int(
            env, "YOUTUBE_VIDEOS_CACHE_TTL_SECONDS", DEFAULT_VIDEOS_CACHE_TTL_SECONDS
        ),
        youtube_channels_cache_ttl_seconds=_get_int(
            env, "YOUTUBE_CHANNELS_CACHE_TTL_SECONDS", DEFAULT_CHANNELS_CACHE_TTL_SECONDS
        ),
        youtube_request_timeout_seconds=_get_int(
            env, "YOUTUBE_REQUEST_TIMEOUT_SECONDS", DEFAULT_YOUTUBE_REQUEST_TIMEOUT_SECONDS
        ),
        search_max_calls_per_run=_get_int(
            env, "SEARCH_MAX_CALLS_PER_RUN", DEFAULT_SEARCH_MAX_CALLS_PER_RUN
        ),
        search_daily_call_limit=_get_int(
            env, "SEARCH_DAILY_CALL_LIMIT", DEFAULT_SEARCH_DAILY_CALL_LIMIT
        ),
        youtube_max_general_quota_per_run=_get_int(
            env,
            "YOUTUBE_MAX_GENERAL_QUOTA_PER_RUN",
            DEFAULT_YOUTUBE_MAX_GENERAL_QUOTA_PER_RUN,
        ),
        youtube_daily_general_quota_limit=_get_int(
            env,
            "YOUTUBE_DAILY_GENERAL_QUOTA_LIMIT",
            DEFAULT_YOUTUBE_DAILY_GENERAL_QUOTA_LIMIT,
        ),
        youtube_quota_state_path=_get_path(
            env, "YOUTUBE_QUOTA_STATE_PATH", DEFAULT_YOUTUBE_QUOTA_STATE_PATH
        ),
        youtube_research_db_path=_get_path(
            env, "YOUTUBE_RESEARCH_DB_PATH", DEFAULT_YOUTUBE_RESEARCH_DB_PATH
        ),
    )
