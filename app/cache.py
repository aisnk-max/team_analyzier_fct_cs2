from __future__ import annotations

import asyncio
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
DB_PATH = DATA_DIR / "cache.db"


class SQLiteCache:
    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = db_path
        self._initialized = False

    def _connect(self) -> sqlite3.Connection:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        return sqlite3.connect(self.db_path)

    def _ensure_initialized_sync(self) -> None:
        if self._initialized:
            return

        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS api_cache (
                    cache_key TEXT PRIMARY KEY,
                    response_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_api_cache_expires_at ON api_cache (expires_at)"
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS api_request_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    endpoint TEXT NOT NULL,
                    method TEXT NOT NULL,
                    status_code INTEGER,
                    cache_hit INTEGER NOT NULL,
                    force_refresh INTEGER NOT NULL,
                    response_time_ms REAL,
                    error_message TEXT
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_api_request_log_created_at ON api_request_log (created_at)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_api_request_log_endpoint_created ON api_request_log (endpoint, created_at)"
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS team_analysis_cache (
                    cache_key TEXT NOT NULL,
                    endpoint_type TEXT NOT NULL,
                    response_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    metadata_json TEXT,
                    PRIMARY KEY (cache_key, endpoint_type)
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_team_analysis_cache_expires_at ON team_analysis_cache (expires_at)"
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS match_cache (
                    match_id TEXT PRIMARY KEY,
                    match_details_json TEXT,
                    match_stats_json TEXT,
                    parsed_summary_json TEXT,
                    details_fetched_at TEXT,
                    stats_fetched_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    details_available INTEGER NOT NULL DEFAULT 0,
                    stats_available INTEGER NOT NULL DEFAULT 0,
                    stats_missing INTEGER NOT NULL DEFAULT 0,
                    last_error TEXT
                )
                """
            )

        self._initialized = True

    async def get(self, cache_key: str) -> Optional[Dict[str, Any]]:
        return await asyncio.to_thread(self._get_sync, cache_key)

    def _get_sync(self, cache_key: str) -> Optional[Dict[str, Any]]:
        self._ensure_initialized_sync()
        now = datetime.now(timezone.utc)

        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT response_json, expires_at
                FROM api_cache
                WHERE cache_key = ?
                """,
                (cache_key,),
            ).fetchone()

            if not row:
                return None

            response_json, expires_at = row
            expires_at_dt = datetime.fromisoformat(expires_at)

            if expires_at_dt <= now:
                connection.execute("DELETE FROM api_cache WHERE cache_key = ?", (cache_key,))
                return None

            return json.loads(response_json)

    async def set(self, cache_key: str, response: Dict[str, Any], ttl_seconds: int) -> None:
        await asyncio.to_thread(self._set_sync, cache_key, response, ttl_seconds)

    def _set_sync(self, cache_key: str, response: Dict[str, Any], ttl_seconds: int) -> None:
        self._ensure_initialized_sync()
        created_at = datetime.now(timezone.utc)
        expires_at = created_at + timedelta(seconds=ttl_seconds)

        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO api_cache (cache_key, response_json, created_at, expires_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    response_json = excluded.response_json,
                    created_at = excluded.created_at,
                    expires_at = excluded.expires_at
                """,
                (
                    cache_key,
                    json.dumps(response),
                    created_at.isoformat(),
                    expires_at.isoformat(),
                ),
            )


cache = SQLiteCache()


class APIRequestLog:
    def __init__(self, sqlite_cache: SQLiteCache = cache) -> None:
        self.sqlite_cache = sqlite_cache

    async def log(
        self,
        endpoint: str,
        method: str = "GET",
        status_code: Optional[int] = None,
        cache_hit: bool = False,
        force_refresh: bool = False,
        response_time_ms: Optional[float] = None,
        error_message: Optional[str] = None,
    ) -> None:
        await asyncio.to_thread(
            self._log_sync,
            endpoint,
            method,
            status_code,
            cache_hit,
            force_refresh,
            response_time_ms,
            error_message,
        )

    def _log_sync(
        self,
        endpoint: str,
        method: str,
        status_code: Optional[int],
        cache_hit: bool,
        force_refresh: bool,
        response_time_ms: Optional[float],
        error_message: Optional[str],
    ) -> None:
        self.sqlite_cache._ensure_initialized_sync()
        created_at = datetime.now(timezone.utc).isoformat()

        with self.sqlite_cache._connect() as connection:
            connection.execute(
                """
                INSERT INTO api_request_log (
                    created_at,
                    endpoint,
                    method,
                    status_code,
                    cache_hit,
                    force_refresh,
                    response_time_ms,
                    error_message
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    created_at,
                    endpoint,
                    method,
                    status_code,
                    1 if cache_hit else 0,
                    1 if force_refresh else 0,
                    response_time_ms,
                    error_message,
                ),
            )

    async def usage_summary(self) -> Dict[str, Any]:
        return await asyncio.to_thread(self._usage_summary_sync)

    def _count_since(
        self,
        connection: sqlite3.Connection,
        since: datetime,
        where: str = "",
        params: tuple[Any, ...] = (),
    ) -> int:
        query = "SELECT COUNT(*) FROM api_request_log WHERE created_at >= ?"
        if where:
            query += f" AND {where}"
        row = connection.execute(query, (since.isoformat(), *params)).fetchone()
        return int(row[0] if row else 0)

    def _usage_summary_sync(self) -> Dict[str, Any]:
        self.sqlite_cache._ensure_initialized_sync()
        now = datetime.now(timezone.utc)
        last_hour = now - timedelta(hours=1)

        with self.sqlite_cache._connect() as connection:
            requests_last_5_min = self._count_since(connection, now - timedelta(minutes=5))
            requests_last_15_min = self._count_since(connection, now - timedelta(minutes=15))
            requests_last_1_hour = self._count_since(connection, last_hour)
            requests_last_24_hours = self._count_since(connection, now - timedelta(hours=24))
            real_faceit_requests_last_1_hour = self._count_since(connection, last_hour, "cache_hit = 0")
            cache_hits_last_1_hour = self._count_since(connection, last_hour, "cache_hit = 1")
            rate_limited_count_last_1_hour = self._count_since(
                connection,
                last_hour,
                "status_code = 429",
            )
            last_429_row = connection.execute(
                """
                SELECT created_at
                FROM api_request_log
                WHERE status_code = 429
                ORDER BY created_at DESC
                LIMIT 1
                """
            ).fetchone()
            top_rows = connection.execute(
                """
                SELECT endpoint, COUNT(*) AS request_count
                FROM api_request_log
                WHERE created_at >= ?
                GROUP BY endpoint
                ORDER BY request_count DESC
                LIMIT 10
                """,
                (last_hour.isoformat(),),
            ).fetchall()

        total_last_hour = real_faceit_requests_last_1_hour + cache_hits_last_1_hour
        cache_hit_rate = (
            round((cache_hits_last_1_hour / total_last_hour) * 100, 2)
            if total_last_hour
            else 0
        )

        return {
            "requests_last_5_min": requests_last_5_min,
            "requests_last_15_min": requests_last_15_min,
            "requests_last_1_hour": requests_last_1_hour,
            "requests_last_24_hours": requests_last_24_hours,
            "real_faceit_requests_last_1_hour": real_faceit_requests_last_1_hour,
            "cache_hits_last_1_hour": cache_hits_last_1_hour,
            "cache_hit_rate_last_1_hour": cache_hit_rate,
            "rate_limited_count_last_1_hour": rate_limited_count_last_1_hour,
            "last_429_at": last_429_row[0] if last_429_row else None,
            "top_endpoints_last_1_hour": [
                {"endpoint": endpoint, "request_count": request_count}
                for endpoint, request_count in top_rows
            ],
        }

    async def recent(self, limit: int = 100) -> List[Dict[str, Any]]:
        return await asyncio.to_thread(self._recent_sync, limit)

    def _recent_sync(self, limit: int) -> List[Dict[str, Any]]:
        self.sqlite_cache._ensure_initialized_sync()

        with self.sqlite_cache._connect() as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                """
                SELECT
                    id,
                    created_at,
                    endpoint,
                    method,
                    status_code,
                    cache_hit,
                    force_refresh,
                    response_time_ms,
                    error_message
                FROM api_request_log
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        return [
            {
                **dict(row),
                "cache_hit": bool(row["cache_hit"]),
                "force_refresh": bool(row["force_refresh"]),
            }
            for row in rows
        ]

    async def real_requests_last_hour(self) -> int:
        return await asyncio.to_thread(self._real_requests_last_hour_sync)

    def _real_requests_last_hour_sync(self) -> int:
        self.sqlite_cache._ensure_initialized_sync()
        since = datetime.now(timezone.utc) - timedelta(hours=1)

        with self.sqlite_cache._connect() as connection:
            return self._count_since(connection, since, "cache_hit = 0")

    async def last_429_at(self) -> Optional[datetime]:
        return await asyncio.to_thread(self._last_429_at_sync)

    def _last_429_at_sync(self) -> Optional[datetime]:
        self.sqlite_cache._ensure_initialized_sync()

        with self.sqlite_cache._connect() as connection:
            row = connection.execute(
                """
                SELECT created_at
                FROM api_request_log
                WHERE status_code = 429
                ORDER BY created_at DESC
                LIMIT 1
                """
            ).fetchone()

        return datetime.fromisoformat(row[0]) if row else None


api_request_log = APIRequestLog()


class TeamAnalysisCache:
    def __init__(self, sqlite_cache: SQLiteCache = cache) -> None:
        self.sqlite_cache = sqlite_cache

    async def get(self, cache_key: str, endpoint_type: str) -> Optional[Dict[str, Any]]:
        return await asyncio.to_thread(self._get_sync, cache_key, endpoint_type)

    def _get_sync(self, cache_key: str, endpoint_type: str) -> Optional[Dict[str, Any]]:
        self.sqlite_cache._ensure_initialized_sync()
        now = datetime.now(timezone.utc)

        with self.sqlite_cache._connect() as connection:
            row = connection.execute(
                """
                SELECT response_json, created_at, expires_at, metadata_json
                FROM team_analysis_cache
                WHERE cache_key = ? AND endpoint_type = ?
                """,
                (cache_key, endpoint_type),
            ).fetchone()

            if not row:
                return None

            response_json, created_at, expires_at, metadata_json = row
            expires_at_dt = datetime.fromisoformat(expires_at)

            if expires_at_dt <= now:
                connection.execute(
                    "DELETE FROM team_analysis_cache WHERE cache_key = ? AND endpoint_type = ?",
                    (cache_key, endpoint_type),
                )
                return None

            created_at_dt = datetime.fromisoformat(created_at)
            return {
                "response": json.loads(response_json),
                "created_at": created_at,
                "expires_at": expires_at,
                "age_seconds": max(0, int((now - created_at_dt).total_seconds())),
                "metadata": json.loads(metadata_json) if metadata_json else {},
            }

    async def set(
        self,
        cache_key: str,
        endpoint_type: str,
        response: Dict[str, Any],
        ttl_seconds: int,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        await asyncio.to_thread(self._set_sync, cache_key, endpoint_type, response, ttl_seconds, metadata or {})

    def _set_sync(
        self,
        cache_key: str,
        endpoint_type: str,
        response: Dict[str, Any],
        ttl_seconds: int,
        metadata: Dict[str, Any],
    ) -> None:
        self.sqlite_cache._ensure_initialized_sync()
        created_at = datetime.now(timezone.utc)
        expires_at = created_at + timedelta(seconds=ttl_seconds)

        with self.sqlite_cache._connect() as connection:
            connection.execute(
                """
                INSERT INTO team_analysis_cache (
                    cache_key,
                    endpoint_type,
                    response_json,
                    created_at,
                    expires_at,
                    metadata_json
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(cache_key, endpoint_type) DO UPDATE SET
                    response_json = excluded.response_json,
                    created_at = excluded.created_at,
                    expires_at = excluded.expires_at,
                    metadata_json = excluded.metadata_json
                """,
                (
                    cache_key,
                    endpoint_type,
                    json.dumps(response),
                    created_at.isoformat(),
                    expires_at.isoformat(),
                    json.dumps(metadata),
                ),
            )


team_analysis_cache = TeamAnalysisCache()


class MatchCache:
    def __init__(self, sqlite_cache: SQLiteCache = cache) -> None:
        self.sqlite_cache = sqlite_cache

    async def get(self, match_id: str) -> Optional[Dict[str, Any]]:
        return await asyncio.to_thread(self._get_sync, match_id)

    def _get_sync(self, match_id: str) -> Optional[Dict[str, Any]]:
        self.sqlite_cache._ensure_initialized_sync()

        with self.sqlite_cache._connect() as connection:
            connection.row_factory = sqlite3.Row
            row = connection.execute(
                """
                SELECT *
                FROM match_cache
                WHERE match_id = ?
                """,
                (match_id,),
            ).fetchone()

        if not row:
            return None

        payload = dict(row)
        for json_key in ("match_details_json", "match_stats_json", "parsed_summary_json"):
            payload[json_key] = json.loads(payload[json_key]) if payload.get(json_key) else None
        for bool_key in ("details_available", "stats_available", "stats_missing"):
            payload[bool_key] = bool(payload[bool_key])
        return payload

    async def set_details(self, match_id: str, details: Dict[str, Any]) -> None:
        await asyncio.to_thread(self._set_details_sync, match_id, details)

    def _set_details_sync(self, match_id: str, details: Dict[str, Any]) -> None:
        self.sqlite_cache._ensure_initialized_sync()
        now = datetime.now(timezone.utc).isoformat()

        with self.sqlite_cache._connect() as connection:
            connection.execute(
                """
                INSERT INTO match_cache (
                    match_id,
                    match_details_json,
                    details_fetched_at,
                    created_at,
                    updated_at,
                    details_available,
                    last_error
                )
                VALUES (?, ?, ?, ?, ?, 1, NULL)
                ON CONFLICT(match_id) DO UPDATE SET
                    match_details_json = excluded.match_details_json,
                    details_fetched_at = excluded.details_fetched_at,
                    updated_at = excluded.updated_at,
                    details_available = 1,
                    last_error = NULL
                """,
                (match_id, json.dumps(details), now, now, now),
            )

    async def set_stats(self, match_id: str, stats: Dict[str, Any]) -> None:
        await asyncio.to_thread(self._set_stats_sync, match_id, stats)

    def _set_stats_sync(self, match_id: str, stats: Dict[str, Any]) -> None:
        self.sqlite_cache._ensure_initialized_sync()
        now = datetime.now(timezone.utc).isoformat()

        with self.sqlite_cache._connect() as connection:
            connection.execute(
                """
                INSERT INTO match_cache (
                    match_id,
                    match_stats_json,
                    stats_fetched_at,
                    created_at,
                    updated_at,
                    stats_available,
                    stats_missing,
                    last_error
                )
                VALUES (?, ?, ?, ?, ?, 1, 0, NULL)
                ON CONFLICT(match_id) DO UPDATE SET
                    match_stats_json = excluded.match_stats_json,
                    stats_fetched_at = excluded.stats_fetched_at,
                    updated_at = excluded.updated_at,
                    stats_available = 1,
                    stats_missing = 0,
                    last_error = NULL
                """,
                (match_id, json.dumps(stats), now, now, now),
            )

    async def mark_stats_missing(self, match_id: str, error_message: str = "FACEIT match stats missing.") -> None:
        await asyncio.to_thread(self._mark_stats_missing_sync, match_id, error_message)

    def _mark_stats_missing_sync(self, match_id: str, error_message: str) -> None:
        self.sqlite_cache._ensure_initialized_sync()
        now = datetime.now(timezone.utc).isoformat()

        with self.sqlite_cache._connect() as connection:
            connection.execute(
                """
                INSERT INTO match_cache (
                    match_id,
                    created_at,
                    updated_at,
                    stats_available,
                    stats_missing,
                    last_error
                )
                VALUES (?, ?, ?, 0, 1, ?)
                ON CONFLICT(match_id) DO UPDATE SET
                    updated_at = excluded.updated_at,
                    stats_fetched_at = excluded.updated_at,
                    stats_available = 0,
                    stats_missing = 1,
                    last_error = excluded.last_error
                """,
                (match_id, now, now, error_message),
            )


match_cache = MatchCache()
