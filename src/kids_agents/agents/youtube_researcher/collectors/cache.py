"""Cache local em disco (JSON) com TTL configuravel por endpoint."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def build_cache_key(*parts: object) -> str:
    """Gera uma chave SHA-256 estavel e independente da ordem de dicionarios."""
    serialized = json.dumps(parts, sort_keys=True, ensure_ascii=True, default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class CacheEntry:
    """Entrada recuperada do cache com instante original de coleta."""

    payload: dict[str, Any]
    collected_at: datetime
    expires_at: datetime


class YouTubeDiskCache:
    """Cache JSON simples em disco, separado por endpoint (search, videos, channels)."""

    def __init__(
        self,
        cache_dir: Path,
        *,
        search_ttl_seconds: int = 86_400,
        videos_ttl_seconds: int = 43_200,
        channels_ttl_seconds: int = 259_200,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._cache_dir = Path(cache_dir)
        self._ttls = {
            "search": search_ttl_seconds,
            "videos": videos_ttl_seconds,
            "channels": channels_ttl_seconds,
        }
        self._clock = _utc_now if clock is None else clock

    @property
    def cache_dir(self) -> Path:
        """Diretorio raiz utilizado para persistencia do cache."""
        return self._cache_dir

    def ttl_for(self, endpoint: str) -> int:
        """Retorna o TTL em segundos configurado para o endpoint."""
        if endpoint not in self._ttls:
            raise ValueError(f"Endpoint de cache desconhecido: {endpoint!r}.")
        return self._ttls[endpoint]

    def _entry_path(self, endpoint: str, key: str) -> Path:
        digest = key if len(key) == 64 and all(c in "0123456789abcdef" for c in key) else build_cache_key(endpoint, key)
        return self._cache_dir / endpoint / f"{digest}.json"

    def get(self, endpoint: str, key: str) -> CacheEntry | None:
        """Recupera uma entrada valida do cache ou ``None`` se ausente/expirada."""
        if self.ttl_for(endpoint) <= 0:
            return None

        path = self._entry_path(endpoint, key)
        if not path.exists():
            return None

        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            collected_at = datetime.fromisoformat(raw["collected_at"]).astimezone(timezone.utc)
            expires_at = datetime.fromisoformat(raw["expires_at"]).astimezone(timezone.utc)
            payload = raw["payload"]
            if not isinstance(payload, dict):
                raise ValueError("Payload do cache deve ser um objeto JSON.")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            logger.warning("Entrada de cache invalida ignorada (%s): %s", path.name, exc)
            return None

        now = self._clock().astimezone(timezone.utc)
        if now >= expires_at:
            logger.debug("Entrada de cache expirada (%s/%s).", endpoint, path.name)
            return None

        return CacheEntry(payload=payload, collected_at=collected_at, expires_at=expires_at)

    def set(
        self,
        endpoint: str,
        key: str,
        payload: dict[str, Any],
        *,
        collected_at: datetime | None = None,
    ) -> None:
        """Grava uma resposta da API no cache respeitando o TTL do endpoint."""
        ttl = self.ttl_for(endpoint)
        if ttl <= 0:
            return

        collected = (self._clock() if collected_at is None else collected_at).astimezone(timezone.utc)
        expires_at = collected + timedelta(seconds=ttl)
        path = self._entry_path(endpoint, key)

        document = {
            "endpoint": endpoint,
            "source": "youtube_data_api_v3",
            "collected_at": collected.isoformat(),
            "expires_at": expires_at.isoformat(),
            "payload": payload,
        }

        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as exc:
            logger.warning("Nao foi possivel gravar cache em '%s': %s", path, exc)
