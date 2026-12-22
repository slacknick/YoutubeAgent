"""Controle persistente de cotas granulares da YouTube Data API v3.

A API utiliza dois buckets independentes:
- ``search``: ``search.list`` (1 chamada por requisicao; padrao oficial 100/dia).
- ``general``: ``videos.list`` e ``channels.list`` (1 unidade cada; padrao oficial 10.000/dia).

O reset diario oficial ocorre a meia-noite no horario do Pacifico
(``America/Los_Angeles``). Usa ``zoneinfo`` quando disponivel (ex.: Debian 13) e
um fallback exato para a regra americana de horario de verao (PST/PDT) em
ambientes sem base IANA ``tzdata`` instalada (como Windows padrao).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone, tzinfo
import json
import logging
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from kids_agents.core.exceptions import QuotaExceededError

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _nth_sunday(year: int, month: int, n: int) -> date:
    first = date(year, month, 1)
    days_until_sunday = (6 - first.weekday()) % 7
    return first + timedelta(days=days_until_sunday + (n - 1) * 7)


class _UsPacificFallbackTZ(tzinfo):
    """Regra oficial US Pacific (PST=UTC-8, PDT=UTC-7) sem dependencias externas."""

    def _is_dst(self, dt: datetime | None) -> bool:
        if dt is None:
            return False
        year = dt.year
        # Inicio PDT: 2o domingo de marco as 02:00 PST (10:00 UTC).
        dst_start = datetime(
            year, 3, _nth_sunday(year, 3, 2).day, 2, 0
        )
        # Fim PDT: 1o domingo de novembro as 02:00 PDT (09:00 UTC).
        dst_end = datetime(
            year, 11, _nth_sunday(year, 11, 1).day, 2, 0
        )
        naive = dt.replace(tzinfo=None)
        return dst_start <= naive < dst_end

    def utcoffset(self, dt: datetime | None) -> timedelta:
        return timedelta(hours=-7 if self._is_dst(dt) else -8)

    def dst(self, dt: datetime | None) -> timedelta:
        return timedelta(hours=1 if self._is_dst(dt) else 0)

    def tzname(self, dt: datetime | None) -> str:
        return "PDT" if self._is_dst(dt) else "PST"


def get_pacific_tz() -> tzinfo:
    """Retorna o fuso ``America/Los_Angeles`` via ``zoneinfo`` ou fallback exato."""
    try:
        return ZoneInfo("America/Los_Angeles")
    except ZoneInfoNotFoundError:
        logger.debug(
            "Base tzdata indisponivel para America/Los_Angeles; usando fallback PST/PDT."
        )
        return _UsPacificFallbackTZ()


@dataclass(frozen=True, slots=True)
class QuotaSnapshot:
    """Retrato atual do consumo nos dois buckets independentes de quota."""

    pacific_date: str
    search_calls_today: int
    general_units_today: int
    search_calls_this_run: int
    general_units_this_run: int
    search_daily_limit: int
    search_run_limit: int
    general_daily_limit: int
    general_run_limit: int


class DualBucketQuotaTracker:
    """Controla limites por execucao e diarios (persistidos) para os buckets ``search`` e ``general``."""

    def __init__(
        self,
        state_path: Path,
        *,
        search_max_calls_per_run: int = 20,
        search_daily_call_limit: int = 80,
        general_max_quota_per_run: int = 500,
        general_daily_quota_limit: int = 2_000,
        clock: Callable[[], datetime] | None = None,
        pacific_tz: tzinfo | None = None,
    ) -> None:
        if search_max_calls_per_run <= 0 or search_daily_call_limit <= 0:
            raise ValueError("Limites do bucket 'search' devem ser maiores que zero.")
        if general_max_quota_per_run <= 0 or general_daily_quota_limit <= 0:
            raise ValueError("Limites do bucket 'general' devem ser maiores que zero.")

        self._state_path = Path(state_path)
        self._search_max_calls_per_run = search_max_calls_per_run
        self._search_daily_call_limit = search_daily_call_limit
        self._general_max_quota_per_run = general_max_quota_per_run
        self._general_daily_quota_limit = general_daily_quota_limit
        self._clock = _utc_now if clock is None else clock
        self._pacific_tz = get_pacific_tz() if pacific_tz is None else pacific_tz

        self._search_calls_this_run = 0
        self._general_units_this_run = 0

    @property
    def search_calls_this_run(self) -> int:
        """Quantidade de chamadas ``search.list`` realizadas nesta execucao."""
        return self._search_calls_this_run

    @property
    def general_units_this_run(self) -> int:
        """Quantidade de unidades consumidas no bucket geral nesta execucao."""
        return self._general_units_this_run

    def reset_run_counters(self) -> None:
        """Zera os contadores da execucao atual sem alterar o historico diario."""
        self._search_calls_this_run = 0
        self._general_units_this_run = 0

    def _current_pacific_date(self) -> str:
        now_utc = self._clock().astimezone(timezone.utc)
        return now_utc.astimezone(self._pacific_tz).date().isoformat()

    def _load_daily_state(self) -> tuple[str, int, int]:
        today_pt = self._current_pacific_date()
        if not self._state_path.exists():
            return today_pt, 0, 0

        try:
            data = json.loads(self._state_path.read_text(encoding="utf-8"))
            stored_date = str(data.get("pacific_date", ""))
            if stored_date != today_pt:
                logger.info(
                    "Reset diario de quota detectado (%s -> %s, horario do Pacifico).",
                    stored_date or "desconhecido",
                    today_pt,
                )
                return today_pt, 0, 0
            search_today = max(0, int(data.get("search_calls_today", 0)))
            general_today = max(0, int(data.get("general_units_today", 0)))
            return today_pt, search_today, general_today
        except (OSError, ValueError, TypeError) as exc:
            logger.warning(
                "Estado de quota invalido em '%s' (%s); reiniciando contadores do dia.",
                self._state_path,
                exc,
            )
            return today_pt, 0, 0

    def _save_daily_state(self, pacific_date: str, search_today: int, general_today: int) -> None:
        payload = {
            "pacific_date": pacific_date,
            "search_calls_today": search_today,
            "general_units_today": general_today,
            "updated_at_utc": self._clock().astimezone(timezone.utc).isoformat(),
        }
        try:
            self._state_path.parent.mkdir(parents=True, exist_ok=True)
            self._state_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except OSError as exc:
            logger.warning("Nao foi possivel persistir estado de quota em '%s': %s", self._state_path, exc)

    def snapshot(self) -> QuotaSnapshot:
        """Retorna os contadores atuais ja considerando eventual reset diario PT."""
        pacific_date, search_today, general_today = self._load_daily_state()
        return QuotaSnapshot(
            pacific_date=pacific_date,
            search_calls_today=search_today,
            general_units_today=general_today,
            search_calls_this_run=self._search_calls_this_run,
            general_units_this_run=self._general_units_this_run,
            search_daily_limit=self._search_daily_call_limit,
            search_run_limit=self._search_max_calls_per_run,
            general_daily_limit=self._general_daily_quota_limit,
            general_run_limit=self._general_max_quota_per_run,
        )

    def consume_search_call(self, units: int = 1) -> None:
        """Reserva e contabiliza chamadas no bucket independente ``search.list``."""
        if units <= 0:
            raise ValueError("units deve ser maior que zero.")

        pacific_date, search_today, general_today = self._load_daily_state()
        if self._search_calls_this_run + units > self._search_max_calls_per_run:
            raise QuotaExceededError(
                f"Limite por execucao do bucket 'search' excedido "
                f"({self._search_calls_this_run}+{units} > {self._search_max_calls_per_run})."
            )
        if search_today + units > self._search_daily_call_limit:
            raise QuotaExceededError(
                f"Limite diario do bucket 'search' excedido para {pacific_date} PT "
                f"({search_today}+{units} > {self._search_daily_call_limit})."
            )

        self._search_calls_this_run += units
        search_today += units
        self._save_daily_state(pacific_date, search_today, general_today)

    def consume_general_quota(self, units: int = 1) -> None:
        """Reserva e contabiliza unidades no bucket geral (videos.list / channels.list)."""
        if units <= 0:
            raise ValueError("units deve ser maior que zero.")

        pacific_date, search_today, general_today = self._load_daily_state()
        if self._general_units_this_run + units > self._general_max_quota_per_run:
            raise QuotaExceededError(
                f"Limite por execucao do bucket 'general' excedido "
                f"({self._general_units_this_run}+{units} > {self._general_max_quota_per_run})."
            )
        if general_today + units > self._general_daily_quota_limit:
            raise QuotaExceededError(
                f"Limite diario do bucket 'general' excedido para {pacific_date} PT "
                f"({general_today}+{units} > {self._general_daily_quota_limit})."
            )

        self._general_units_this_run += units
        general_today += units
        self._save_daily_state(pacific_date, search_today, general_today)
