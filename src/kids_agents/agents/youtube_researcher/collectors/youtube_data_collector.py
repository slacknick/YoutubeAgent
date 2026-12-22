"""Coletor real para a YouTube Data API v3 usando apenas biblioteca padrao."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
import json
import logging
import re
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from kids_agents.agents.youtube_researcher.collectors.base import (
    BaseCollector,
    CollectionResult,
    SearchObservation,
)
from kids_agents.agents.youtube_researcher.collectors.cache import (
    YouTubeDiskCache,
    build_cache_key,
)
from kids_agents.agents.youtube_researcher.collectors.quota import (
    DualBucketQuotaTracker,
)
from kids_agents.agents.youtube_researcher.schemas import Channel, ResearchQuery, Video
from kids_agents.core.exceptions import (
    CollectionError,
    ConfigurationError,
    QuotaExceededError,
)

logger = logging.getLogger(__name__)

YOUTUBE_API_BASE_URL = "https://www.googleapis.com/youtube/v3"
SOURCE_NAME = "youtube_data_api_v3"
MAX_BATCH_SIZE = 50
MAX_SEARCH_PAGE_SIZE = 50

_ISO_DURATION_RE = re.compile(
    r"^P(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+)S)?)?$"
)
_KEY_PARAM_RE = re.compile(r"([?&]key=)[^&\s]+", re.IGNORECASE)

HttpGetFn = Callable[[str, int], dict[str, Any]]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def sanitize_secret(text: str, api_key: str | None = None) -> str:
    """Remove qualquer ocorrencia da chave de API de URLs, logs ou mensagens de erro."""
    cleaned = _KEY_PARAM_RE.sub(r"\1<REDACTED>", text)
    if api_key:
        cleaned = cleaned.replace(api_key, "<REDACTED>")
    return cleaned


def _extract_relevance_language(language: str) -> str:
    """Deriva codigo ISO 639-1 exigido por ``relevanceLanguage`` (ex.: en-US -> en)."""
    return language.split("-", maxsplit=1)[0].strip().lower()


def _format_rfc3339_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_rfc3339(raw: str | None) -> datetime:
    if not raw:
        raise ValueError("Data de publicacao ausente no retorno da API.")
    normalized = raw.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _parse_optional_int(raw: object) -> int | None:
    if raw is None or raw == "":
        return None
    try:
        value = int(str(raw).strip())
        return value if value >= 0 else None
    except ValueError:
        return None


def parse_iso8601_duration(raw: str | None) -> int | None:
    """Converte duracao ISO 8601 (ex.: ``PT3M15S``) em segundos inteiros."""
    if not raw:
        return None
    match = _ISO_DURATION_RE.match(raw.strip().upper())
    if not match:
        return None
    days = int(match.group("days") or 0)
    hours = int(match.group("hours") or 0)
    minutes = int(match.group("minutes") or 0)
    seconds = int(match.group("seconds") or 0)
    return days * 86_400 + hours * 3_600 + minutes * 60 + seconds


def _extract_quota_error_reason(body_text: str) -> str | None:
    try:
        parsed = json.loads(body_text)
        errors = parsed.get("error", {}).get("errors", [])
        if errors and isinstance(errors, list):
            reason = errors[0].get("reason")
            return str(reason) if reason else None
    except (json.JSONDecodeError, AttributeError, TypeError):
        return None
    return None


def _default_urllib_get(url: str, timeout_seconds: int) -> dict[str, Any]:
    request = Request(url, headers={"Accept": "application/json"}, method="GET")
    with urlopen(request, timeout=timeout_seconds) as response:
        body = response.read().decode("utf-8")
        data = json.loads(body)
        if not isinstance(data, dict):
            raise ValueError("Resposta JSON da API nao e um objeto.")
        return data


def _chunked(items: list[str], size: int) -> list[list[str]]:
    return [items[index : index + size] for index in range(0, len(items), size)]


class YouTubeDataCollector(BaseCollector):
    """Coleta canais e videos reais via YouTube Data API v3 com cache e cotas granulares."""

    def __init__(
        self,
        api_key: str,
        *,
        cache: YouTubeDiskCache | None = None,
        quota_tracker: DualBucketQuotaTracker | None = None,
        timeout_seconds: int = 15,
        use_cache: bool = True,
        http_get: HttpGetFn | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        cleaned_key = api_key.strip() if api_key else ""
        if not cleaned_key:
            raise ConfigurationError(
                "YOUTUBE_API_KEY e obrigatoria para utilizar YouTubeDataCollector."
            )
        if timeout_seconds <= 0:
            raise ConfigurationError("timeout_seconds deve ser maior que zero.")

        self._api_key = cleaned_key
        self._cache = cache
        self._quota = quota_tracker
        self._timeout_seconds = timeout_seconds
        self._use_cache = use_cache
        self._http_get = _default_urllib_get if http_get is None else http_get
        self._clock = _utc_now if clock is None else clock

    @property
    def source_name(self) -> str:
        return SOURCE_NAME

    @property
    def is_synthetic(self) -> bool:
        return False

    def _build_url(self, endpoint: str, params: dict[str, str]) -> str:
        query_params = dict(params)
        query_params["key"] = self._api_key
        return f"{YOUTUBE_API_BASE_URL}/{endpoint}?{urlencode(query_params)}"

    def _request_json(self, endpoint: str, params: dict[str, str], *, bucket: str) -> dict[str, Any]:
        if self._quota is not None:
            if bucket == "search":
                self._quota.consume_search_call(1)
            elif bucket == "general":
                self._quota.consume_general_quota(1)
            else:
                raise ValueError(f"Bucket de quota invalido: {bucket!r}.")

        url = self._build_url(endpoint, params)
        safe_params = {k: v for k, v in params.items() if k != "key"}
        logger.debug("Requisicao YouTube API v3: endpoint=%s bucket=%s params=%s", endpoint, bucket, safe_params)

        try:
            return self._http_get(url, self._timeout_seconds)
        except HTTPError as exc:
            # The suppressed context is still reachable via __context__; scrub
            # URL-bearing attributes before retaining it for Python's exception state.
            if hasattr(exc, "url"):
                exc.url = sanitize_secret(str(exc.url), self._api_key)
            body_text = ""
            try:
                body_text = exc.read().decode("utf-8", errors="replace")
            except Exception:
                body_text = ""
            finally:
                try:
                    exc.close()
                except Exception:
                    pass
            reason = _extract_quota_error_reason(body_text)
            safe_detail = sanitize_secret(str(exc), self._api_key)
            if exc.code == 403 and reason in {"quotaExceeded", "dailyLimitExceeded"}:
                raise QuotaExceededError(
                    f"Quota excedida na YouTube Data API v3 ({endpoint}, motivo={reason})."
                ) from None
            raise CollectionError(
                f"Erro HTTP {exc.code} ao consultar '{endpoint}': {safe_detail}"
                + (f" (motivo={reason})" if reason else "")
            ) from None
        except (URLError, TimeoutError, json.JSONDecodeError, ValueError) as exc:
            if isinstance(exc, URLError):
                if isinstance(exc.reason, str):
                    exc.reason = sanitize_secret(exc.reason, self._api_key)
                if getattr(exc, "filename", None):
                    exc.filename = sanitize_secret(str(exc.filename), self._api_key)
            safe_detail = sanitize_secret(str(exc), self._api_key)
            raise CollectionError(
                f"Falha ao consultar '{endpoint}' na YouTube Data API v3: {safe_detail}"
            ) from None
        except QuotaExceededError:
            raise
        except Exception as exc:
            safe_detail = sanitize_secret(str(exc), self._api_key)
            raise CollectionError(
                f"Erro inesperado ao consultar '{endpoint}': {safe_detail}"
            ) from None

    def _search_keyword(
        self,
        keyword: str,
        query: ResearchQuery,
        *,
        relevance_language: str,
        collected_times: list[datetime],
        fresh_request_count: list[int],
    ) -> tuple[list[str], int, list[SearchObservation]]:
        video_ids: list[str] = []
        observations: list[SearchObservation] = []
        cache_hits = 0
        page_token: str | None = None

        while len(video_ids) < query.max_results:
            remaining = query.max_results - len(video_ids)
            page_size = min(MAX_SEARCH_PAGE_SIZE, remaining)

            params: dict[str, str] = {
                "part": "snippet",
                "type": "video",
                "q": keyword,
                "regionCode": query.country,
                "relevanceLanguage": relevance_language,
                "order": query.order,
                "maxResults": str(page_size),
            }
            if query.published_after is not None:
                params["publishedAfter"] = _format_rfc3339_utc(query.published_after)
            if query.published_before is not None:
                params["publishedBefore"] = _format_rfc3339_utc(query.published_before)
            if page_token is not None:
                params["pageToken"] = page_token

            cache_key = build_cache_key("search", params)
            payload: dict[str, Any] | None = None
            from_cache = False
            observed_at: datetime
            if self._use_cache and self._cache is not None:
                cached = self._cache.get("search", cache_key)
                if cached is not None:
                    payload = cached.payload
                    collected_times.append(cached.collected_at)
                    observed_at = cached.collected_at
                    from_cache = True
                    cache_hits += 1

            if payload is None:
                payload = self._request_json("search", params, bucket="search")
                fresh_request_count[0] += 1
                now_utc = self._clock().astimezone(timezone.utc)
                observed_at = now_utc
                collected_times.append(now_utc)
                if self._use_cache and self._cache is not None:
                    self._cache.set("search", cache_key, payload, collected_at=now_utc)

            items = payload.get("items", [])
            if not isinstance(items, list) or not items:
                break

            for item in items:
                if not isinstance(item, dict):
                    continue
                vid_id = item.get("id", {}).get("videoId")
                if vid_id and isinstance(vid_id, str):
                    video_ids.append(vid_id.strip())
                    observations.append(SearchObservation(keyword, vid_id.strip(), len(video_ids), observed_at, from_cache))
                    if len(video_ids) >= query.max_results:
                        break

            next_token = payload.get("nextPageToken")
            if not next_token or not isinstance(next_token, str):
                break
            page_token = next_token

        return video_ids, cache_hits, observations

    def _fetch_videos(
        self,
        video_ids: list[str],
        *,
        collected_times: list[datetime],
        fresh_request_count: list[int],
    ) -> tuple[dict[str, dict[str, Any]], int, tuple[tuple[str, datetime], ...], tuple[tuple[str, datetime], ...]]:
        items_by_id: dict[str, dict[str, Any]] = {}
        missing_ids: list[str] = []
        cache_hits = 0
        fresh_times: list[tuple[str, datetime]] = []
        cached_times: list[tuple[str, datetime]] = []

        for vid_id in video_ids:
            if self._use_cache and self._cache is not None:
                cached = self._cache.get("videos", vid_id)
                if cached is not None:
                    items_by_id[vid_id] = cached.payload
                    collected_times.append(cached.collected_at)
                    cached_times.append((vid_id, cached.collected_at))
                    cache_hits += 1
                    continue
            missing_ids.append(vid_id)

        for batch in _chunked(missing_ids, MAX_BATCH_SIZE):
            params = {
                "part": "snippet,contentDetails,statistics",
                "id": ",".join(batch),
            }
            payload = self._request_json("videos", params, bucket="general")
            fresh_request_count[0] += 1
            now_utc = self._clock().astimezone(timezone.utc)
            collected_times.append(now_utc)
            for item in payload.get("items", []):
                if not isinstance(item, dict):
                    continue
                vid_id = item.get("id")
                if not vid_id or not isinstance(vid_id, str):
                    continue
                items_by_id[vid_id] = item
                fresh_times.append((vid_id, now_utc))
                if self._use_cache and self._cache is not None:
                    self._cache.set("videos", vid_id, item, collected_at=now_utc)

        return items_by_id, cache_hits, tuple(fresh_times), tuple(cached_times)

    def _fetch_channels(
        self,
        channel_ids: list[str],
        *,
        collected_times: list[datetime],
        fresh_request_count: list[int],
    ) -> tuple[dict[str, dict[str, Any]], int, tuple[tuple[str, datetime], ...], tuple[tuple[str, datetime], ...]]:
        items_by_id: dict[str, dict[str, Any]] = {}
        missing_ids: list[str] = []
        cache_hits = 0
        fresh_times: list[tuple[str, datetime]] = []
        cached_times: list[tuple[str, datetime]] = []

        for ch_id in channel_ids:
            if self._use_cache and self._cache is not None:
                cached = self._cache.get("channels", ch_id)
                if cached is not None:
                    items_by_id[ch_id] = cached.payload
                    collected_times.append(cached.collected_at)
                    cached_times.append((ch_id, cached.collected_at))
                    cache_hits += 1
                    continue
            missing_ids.append(ch_id)

        for batch in _chunked(missing_ids, MAX_BATCH_SIZE):
            params = {
                "part": "snippet,statistics",
                "id": ",".join(batch),
            }
            payload = self._request_json("channels", params, bucket="general")
            fresh_request_count[0] += 1
            now_utc = self._clock().astimezone(timezone.utc)
            collected_times.append(now_utc)
            for item in payload.get("items", []):
                if not isinstance(item, dict):
                    continue
                ch_id = item.get("id")
                if not ch_id or not isinstance(ch_id, str):
                    continue
                items_by_id[ch_id] = item
                fresh_times.append((ch_id, now_utc))
                if self._use_cache and self._cache is not None:
                    self._cache.set("channels", ch_id, item, collected_at=now_utc)

        return items_by_id, cache_hits, tuple(fresh_times), tuple(cached_times)

    def _map_video(
        self,
        raw: dict[str, Any],
        matched_keywords: tuple[str, ...],
        default_language: str,
    ) -> Video:
        snippet = raw.get("snippet", {}) or {}
        statistics = raw.get("statistics", {}) or {}
        content_details = raw.get("contentDetails", {}) or {}

        tags_raw = snippet.get("tags", ())
        tags = tuple(str(t) for t in tags_raw) if isinstance(tags_raw, list) else ()

        primary_theme = matched_keywords[0].lower() if matched_keywords else None
        language = snippet.get("defaultAudioLanguage") or snippet.get("defaultLanguage") or default_language

        return Video(
            video_id=str(raw["id"]),
            channel_id=str(snippet["channelId"]),
            title=str(snippet["title"]),
            published_at=_parse_rfc3339(snippet.get("publishedAt")),
            view_count=_parse_optional_int(statistics.get("viewCount")),
            like_count=_parse_optional_int(statistics.get("likeCount")),
            comment_count=_parse_optional_int(statistics.get("commentCount")),
            duration_seconds=parse_iso8601_duration(content_details.get("duration")),
            tags=tags,
            category=None,
            category_id=str(snippet["categoryId"]) if snippet.get("categoryId") else None,
            theme=primary_theme,
            matched_keywords=matched_keywords,
            language=str(language) if language else None,
            description=str(snippet.get("description")) if snippet.get("description") is not None else None,
            is_synthetic=False,
            source=SOURCE_NAME,
        )

    def _map_channel(self, raw: dict[str, Any]) -> Channel:
        snippet = raw.get("snippet", {}) or {}
        statistics = raw.get("statistics", {}) or {}

        hidden_subs = bool(statistics.get("hiddenSubscriberCount", False))
        subscriber_count = None if hidden_subs else _parse_optional_int(statistics.get("subscriberCount"))

        return Channel(
            channel_id=str(raw["id"]),
            name=str(snippet.get("title") or raw["id"]),
            country=str(snippet["country"]) if snippet.get("country") else None,
            language=str(snippet["defaultLanguage"]) if snippet.get("defaultLanguage") else None,
            subscriber_count=subscriber_count,
            total_view_count=_parse_optional_int(statistics.get("viewCount")),
            video_count=_parse_optional_int(statistics.get("videoCount")),
            description=str(snippet.get("description")) if snippet.get("description") is not None else None,
            is_synthetic=False,
            source=SOURCE_NAME,
            created_at=_parse_rfc3339(snippet.get("publishedAt")) if snippet.get("publishedAt") else None,
        )

    def collect(self, query: ResearchQuery) -> CollectionResult:
        """Executa pesquisa na YouTube Data API v3 com paginacao, deduplicacao, cache e quota."""
        relevance_language = _extract_relevance_language(query.language)
        collected_times: list[datetime] = []
        total_cache_hits = 0
        search_results: list[SearchObservation] = []
        fresh_request_count = [0]

        search_before = self._quota.search_calls_this_run if self._quota else 0
        general_before = self._quota.general_units_this_run if self._quota else 0

        # Preserva ordem de descoberta e todas as keywords que retornaram cada video_id.
        keywords_by_video_id: dict[str, list[str]] = {}
        for keyword in query.keywords:
            found_ids, hits, observations = self._search_keyword(
                keyword,
                query,
                relevance_language=relevance_language,
                collected_times=collected_times,
                fresh_request_count=fresh_request_count,
            )
            total_cache_hits += hits
            search_results.extend(observations)
            for vid_id in found_ids:
                bucket = keywords_by_video_id.setdefault(vid_id, [])
                if keyword.lower() not in {k.lower() for k in bucket}:
                    bucket.append(keyword)

        unique_video_ids = list(keywords_by_video_id.keys())
        videos: list[Video] = []
        channels: list[Channel] = []
        fresh_video_times: tuple[tuple[str, datetime], ...] = ()
        fresh_channel_times: tuple[tuple[str, datetime], ...] = ()
        cached_video_times: tuple[tuple[str, datetime], ...] = ()
        cached_channel_times: tuple[tuple[str, datetime], ...] = ()

        if unique_video_ids:
            raw_videos, vid_hits, fresh_video_times, cached_video_times = self._fetch_videos(
                unique_video_ids, collected_times=collected_times,
                fresh_request_count=fresh_request_count,
            )
            total_cache_hits += vid_hits

            for vid_id in unique_video_ids:
                raw_video = raw_videos.get(vid_id)
                if raw_video is None:
                    continue
                matched = tuple(keywords_by_video_id[vid_id])
                videos.append(self._map_video(raw_video, matched, query.language))

            unique_channel_ids = list(dict.fromkeys(video.channel_id for video in videos))
            if unique_channel_ids:
                raw_channels, ch_hits, fresh_channel_times, cached_channel_times = self._fetch_channels(
                    unique_channel_ids, collected_times=collected_times,
                    fresh_request_count=fresh_request_count,
                )
                total_cache_hits += ch_hits
                for ch_id in unique_channel_ids:
                    raw_channel = raw_channels.get(ch_id)
                    if raw_channel is not None:
                        channels.append(self._map_channel(raw_channel))

        search_used = (
            self._quota.search_calls_this_run - search_before if self._quota else 0
        )
        general_used = (
            self._quota.general_units_this_run - general_before if self._quota else 0
        )
        effective_collected_at = (
            max(collected_times) if collected_times else self._clock().astimezone(timezone.utc)
        )
        fresh_requests = fresh_request_count[0]
        cache_status = "none" if total_cache_hits == 0 else ("cache" if fresh_requests == 0 else "mixed")

        sampling_notes = (
            f"Pesquisa executada via YouTube Data API v3 (order={query.order}, regionCode={query.country}, relevanceLanguage={relevance_language}).",
            "regionCode influencia o ranking regional da busca e nao indica a localizacao do criador do video.",
            "Os dados representam apenas a amostra retornada para as keywords e limites configurados, nao todo o mercado americano.",
            "Keywords que encontraram o video sao usadas como associacao tematica inicial (nao equivalem a classificacao semantica definitiva).",
            "A YouTube Data API v3 nao fornece historico diario de visualizacoes; views_per_day representa apenas a media acumulada desde a publicacao.",
        )

        logger.info(
            "Coleta YouTube API concluida: %d videos unicos, %d canais, search_calls=%d, general_quota=%d, cache_hits=%d.",
            len(videos),
            len(channels),
            search_used,
            general_used,
            total_cache_hits,
        )

        return CollectionResult(
            channels=tuple(channels),
            videos=tuple(videos),
            source=SOURCE_NAME,
            is_synthetic=False,
            collected_at=effective_collected_at,
            collected_at_min=min(collected_times) if collected_times else None,
            collected_at_max=max(collected_times) if collected_times else None,
            cache_status=cache_status,
            fresh_requests_count=fresh_requests,
            fresh_video_ids=tuple(video_id for video_id, _ in fresh_video_times),
            fresh_channel_ids=tuple(channel_id for channel_id, _ in fresh_channel_times),
            fresh_video_collected_at=fresh_video_times,
            fresh_channel_collected_at=fresh_channel_times,
            cached_video_collected_at=cached_video_times,
            cached_channel_collected_at=cached_channel_times,
            search_results=tuple(search_results),
            search_calls_used=search_used,
            general_quota_used=general_used,
            cache_hits=total_cache_hits,
            is_sample=True,
            sampling_notes=sampling_notes,
        )
