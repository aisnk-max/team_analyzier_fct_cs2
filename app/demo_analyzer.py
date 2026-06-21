from __future__ import annotations

import asyncio
import hashlib
import json
import shutil
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from fastapi import HTTPException, UploadFile
from pydantic import BaseModel, Field


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
DEMO_DATA_DIR = DATA_DIR / "demos"
DEMO_DB_PATH = DATA_DIR / "demo_analysis.db"


class DemoPlayerStats(BaseModel):
    nickname: str = Field(min_length=1, max_length=80)
    team: Optional[str] = Field(default=None, max_length=80)
    steam_id: Optional[str] = Field(default=None, max_length=80)
    kills: int = Field(default=0, ge=0)
    deaths: int = Field(default=0, ge=0)
    assists: int = Field(default=0, ge=0)
    adr: Optional[float] = Field(default=None, ge=0)
    kast: Optional[float] = Field(default=None, ge=0)
    headshot_percent: Optional[float] = Field(default=None, ge=0)
    opening_kills: int = Field(default=0, ge=0)
    opening_deaths: int = Field(default=0, ge=0)
    clutch_wins: int = Field(default=0, ge=0)
    utility_damage: int = Field(default=0, ge=0)
    enemies_flashed: int = Field(default=0, ge=0)


class DemoExtractedData(BaseModel):
    demo_id: Optional[str] = None
    match_id: Optional[str] = Field(default=None, max_length=120)
    map: Optional[str] = Field(default=None, max_length=80)
    tickrate: Optional[int] = Field(default=None, ge=1)
    duration_seconds: Optional[float] = Field(default=None, ge=0)
    played_at: Optional[str] = None
    teams: list[str] = Field(default_factory=list)
    score: dict[str, int] = Field(default_factory=dict)
    players: list[DemoPlayerStats] = Field(default_factory=list)
    rounds: list[dict[str, Any]] = Field(default_factory=list)
    events: list[dict[str, Any]] = Field(default_factory=list)
    normalized_tables: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    parser_metadata: dict[str, Any] = Field(default_factory=dict)


class DemoTeamCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    nicknames: list[str] = Field(min_length=1, max_length=5)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def average(values: list[Optional[float]]) -> Optional[float]:
    numeric_values = [value for value in values if value is not None]
    if not numeric_values:
        return None
    return round(sum(numeric_values) / len(numeric_values), 2)


def normalize_nickname(value: str) -> str:
    return value.strip().casefold()


def team_player_identity_maps(team: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    by_steam_id = {
        str(player.get("steam_id")): player
        for player in team.get("players", [])
        if player.get("steam_id")
    }
    by_nickname = {
        normalize_nickname(player.get("nickname") or ""): player
        for player in team.get("players", [])
        if player.get("nickname")
    }
    return by_steam_id, by_nickname


def canonical_team_player_for_demo_player(
    player: dict[str, Any],
    team_players_by_steam: dict[str, dict[str, Any]],
    team_players_by_nickname: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    steam_id = player.get("steam_id")
    if steam_id and str(steam_id) in team_players_by_steam:
        return team_players_by_steam[str(steam_id)]
    nickname = player.get("nickname")
    if nickname:
        return team_players_by_nickname.get(normalize_nickname(nickname))
    return None


def side_from_team_number(value: Any) -> Optional[str]:
    try:
        team_number = int(value)
    except (TypeError, ValueError):
        return None

    if team_number == 2:
        return "T"
    if team_number == 3:
        return "CT"
    return None


def json_safe_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, float) and value != value:
        return None
    if hasattr(value, "item"):
        return json_safe_value(value.item())
    return value


def json_safe_record(record: dict[str, Any]) -> dict[str, Any]:
    return {key: json_safe_value(value) for key, value in record.items()}


class DemoStore:
    def __init__(self, db_path: Path = DEMO_DB_PATH) -> None:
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
                CREATE TABLE IF NOT EXISTS demos (
                    demo_id TEXT PRIMARY KEY,
                    file_name TEXT NOT NULL,
                    file_path TEXT,
                    file_sha256 TEXT,
                    status TEXT NOT NULL,
                    map_name TEXT,
                    match_id TEXT,
                    extracted_json TEXT,
                    analysis_json TEXT,
                    parser_error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            connection.execute("CREATE INDEX IF NOT EXISTS idx_demos_status ON demos (status)")
            connection.execute("CREATE INDEX IF NOT EXISTS idx_demos_map_name ON demos (map_name)")
            existing_columns = {
                row[1]
                for row in connection.execute("PRAGMA table_info(demos)").fetchall()
            }
            if "team_id" not in existing_columns:
                connection.execute("ALTER TABLE demos ADD COLUMN team_id TEXT")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS demo_teams (
                    team_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS demo_team_players (
                    team_id TEXT NOT NULL,
                    nickname TEXT NOT NULL,
                    normalized_nickname TEXT NOT NULL,
                    steam_id TEXT,
                    first_seen_demo_id TEXT,
                    last_seen_demo_id TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (team_id, normalized_nickname),
                    FOREIGN KEY (team_id) REFERENCES demo_teams(team_id)
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_demo_team_players_steam_id ON demo_team_players (steam_id)"
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS teams (
                    team_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS team_players (
                    team_id TEXT NOT NULL,
                    nickname TEXT NOT NULL,
                    normalized_nickname TEXT NOT NULL,
                    steam_id TEXT,
                    faceit_player_id TEXT,
                    faceit_nickname TEXT,
                    first_seen_demo_id TEXT,
                    last_seen_demo_id TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (team_id, normalized_nickname),
                    FOREIGN KEY (team_id) REFERENCES teams(team_id)
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_team_players_steam_id ON team_players (steam_id)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_team_players_faceit_player_id ON team_players (faceit_player_id)"
            )
            self._migrate_demo_teams_to_unified_sync(connection)
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS demo_rounds (
                    demo_id TEXT NOT NULL,
                    round_number INTEGER NOT NULL,
                    tick INTEGER,
                    winner TEXT,
                    reason TEXT,
                    data_json TEXT NOT NULL,
                    PRIMARY KEY (demo_id, round_number)
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS demo_kills (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    demo_id TEXT NOT NULL,
                    tick INTEGER,
                    round_number INTEGER,
                    attacker_steam_id TEXT,
                    attacker_name TEXT,
                    victim_steam_id TEXT,
                    victim_name TEXT,
                    assister_steam_id TEXT,
                    weapon TEXT,
                    headshot INTEGER,
                    data_json TEXT NOT NULL
                )
                """
            )
            connection.execute("CREATE INDEX IF NOT EXISTS idx_demo_kills_demo_id ON demo_kills (demo_id)")
            connection.execute("CREATE INDEX IF NOT EXISTS idx_demo_kills_attacker ON demo_kills (attacker_steam_id)")
            connection.execute("CREATE INDEX IF NOT EXISTS idx_demo_kills_victim ON demo_kills (victim_steam_id)")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS demo_damages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    demo_id TEXT NOT NULL,
                    tick INTEGER,
                    round_number INTEGER,
                    attacker_steam_id TEXT,
                    victim_steam_id TEXT,
                    weapon TEXT,
                    damage_health INTEGER,
                    hitgroup TEXT,
                    data_json TEXT NOT NULL
                )
                """
            )
            connection.execute("CREATE INDEX IF NOT EXISTS idx_demo_damages_demo_id ON demo_damages (demo_id)")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS demo_shots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    demo_id TEXT NOT NULL,
                    tick INTEGER,
                    round_number INTEGER,
                    user_steam_id TEXT,
                    user_name TEXT,
                    weapon TEXT,
                    data_json TEXT NOT NULL
                )
                """
            )
            connection.execute("CREATE INDEX IF NOT EXISTS idx_demo_shots_demo_id ON demo_shots (demo_id)")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS demo_bomb_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    demo_id TEXT NOT NULL,
                    tick INTEGER,
                    round_number INTEGER,
                    event_type TEXT,
                    site TEXT,
                    user_steam_id TEXT,
                    user_name TEXT,
                    data_json TEXT NOT NULL
                )
                """
            )
            connection.execute("CREATE INDEX IF NOT EXISTS idx_demo_bomb_events_demo_id ON demo_bomb_events (demo_id)")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS demo_grenades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    demo_id TEXT NOT NULL,
                    tick INTEGER,
                    round_number INTEGER,
                    grenade_type TEXT,
                    user_steam_id TEXT,
                    user_name TEXT,
                    x REAL,
                    y REAL,
                    z REAL,
                    data_json TEXT NOT NULL
                )
                """
            )
            connection.execute("CREATE INDEX IF NOT EXISTS idx_demo_grenades_demo_id ON demo_grenades (demo_id)")

        self._initialized = True

    def _migrate_demo_teams_to_unified_sync(self, connection: sqlite3.Connection) -> None:
        now = utc_now()
        demo_team_rows = connection.execute(
            "SELECT team_id, name, created_at, updated_at FROM demo_teams"
        ).fetchall()

        for team_id, name, created_at, updated_at in demo_team_rows:
            connection.execute(
                """
                INSERT INTO teams (team_id, name, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(team_id) DO NOTHING
                """,
                (team_id, name, created_at or now, updated_at or now),
            )

        demo_player_rows = connection.execute(
            """
            SELECT
                team_id,
                nickname,
                normalized_nickname,
                steam_id,
                first_seen_demo_id,
                last_seen_demo_id,
                created_at,
                updated_at
            FROM demo_team_players
            """
        ).fetchall()

        for row in demo_player_rows:
            (
                team_id,
                nickname,
                normalized_nickname,
                steam_id,
                first_seen_demo_id,
                last_seen_demo_id,
                created_at,
                updated_at,
            ) = row
            connection.execute(
                """
                INSERT INTO team_players (
                    team_id,
                    nickname,
                    normalized_nickname,
                    steam_id,
                    first_seen_demo_id,
                    last_seen_demo_id,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(team_id, normalized_nickname) DO NOTHING
                """,
                (
                    team_id,
                    nickname,
                    normalized_nickname,
                    steam_id,
                    first_seen_demo_id,
                    last_seen_demo_id,
                    created_at or now,
                    updated_at or now,
                ),
            )

    async def create_team(self, payload: DemoTeamCreate) -> dict[str, Any]:
        return await asyncio.to_thread(self._create_team_sync, payload)

    def _create_team_sync(self, payload: DemoTeamCreate) -> dict[str, Any]:
        self._ensure_initialized_sync()
        normalized_players = []
        seen = set()

        for nickname in payload.nicknames:
            clean = nickname.strip()
            normalized = normalize_nickname(clean)
            if not clean or normalized in seen:
                continue
            seen.add(normalized)
            normalized_players.append((clean, normalized))

        if not normalized_players:
            raise ValueError("At least one unique nickname is required.")

        raw_key = {
            "name": payload.name.strip(),
            "players": [normalized for _, normalized in normalized_players],
        }
        team_id = hashlib.sha256(json.dumps(raw_key, sort_keys=True).encode("utf-8")).hexdigest()[:16]
        now = utc_now()

        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO teams (team_id, name, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(team_id) DO UPDATE SET
                    name = excluded.name,
                    updated_at = excluded.updated_at
                """,
                (team_id, payload.name.strip(), now, now),
            )
            connection.execute(
                """
                INSERT INTO demo_teams (team_id, name, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(team_id) DO UPDATE SET
                    name = excluded.name,
                    updated_at = excluded.updated_at
                """,
                (team_id, payload.name.strip(), now, now),
            )
            for nickname, normalized in normalized_players:
                connection.execute(
                    """
                    INSERT INTO team_players (
                        team_id,
                        nickname,
                        normalized_nickname,
                        created_at,
                        updated_at
                    )
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(team_id, normalized_nickname) DO UPDATE SET
                        nickname = excluded.nickname,
                        updated_at = excluded.updated_at
                    """,
                    (team_id, nickname, normalized, now, now),
                )
                connection.execute(
                    """
                    INSERT INTO demo_team_players (
                        team_id,
                        nickname,
                        normalized_nickname,
                        created_at,
                        updated_at
                    )
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(team_id, normalized_nickname) DO UPDATE SET
                        nickname = excluded.nickname,
                        updated_at = excluded.updated_at
                    """,
                    (team_id, nickname, normalized, now, now),
                )

        team = self._get_team_sync(team_id)
        if team is None:
            raise RuntimeError("Stored team could not be read back.")
        return team

    async def get_team(self, team_id: str) -> Optional[dict[str, Any]]:
        return await asyncio.to_thread(self._get_team_sync, team_id)

    def _get_team_sync(self, team_id: str) -> Optional[dict[str, Any]]:
        self._ensure_initialized_sync()

        with self._connect() as connection:
            connection.row_factory = sqlite3.Row
            team_row = connection.execute(
                "SELECT * FROM teams WHERE team_id = ?",
                (team_id,),
            ).fetchone()
            if not team_row:
                team_row = connection.execute(
                    "SELECT * FROM demo_teams WHERE team_id = ?",
                    (team_id,),
                ).fetchone()
            if not team_row:
                return None
            player_rows = connection.execute(
                """
                SELECT
                    nickname,
                    normalized_nickname,
                    steam_id,
                    faceit_player_id,
                    faceit_nickname,
                    first_seen_demo_id,
                    last_seen_demo_id
                FROM team_players
                WHERE team_id = ?
                ORDER BY created_at ASC
                """,
                (team_id,),
            ).fetchall()
            if not player_rows:
                player_rows = connection.execute(
                    """
                    SELECT
                        nickname,
                        normalized_nickname,
                        steam_id,
                        NULL AS faceit_player_id,
                        NULL AS faceit_nickname,
                        first_seen_demo_id,
                        last_seen_demo_id
                    FROM demo_team_players
                    WHERE team_id = ?
                    ORDER BY created_at ASC
                    """,
                    (team_id,),
                ).fetchall()

        return {
            **dict(team_row),
            "players": [dict(row) for row in player_rows],
        }

    async def list_teams(self) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._list_teams_sync)

    def _list_teams_sync(self) -> list[dict[str, Any]]:
        self._ensure_initialized_sync()

        with self._connect() as connection:
            connection.row_factory = sqlite3.Row
            team_rows = connection.execute(
                "SELECT * FROM teams ORDER BY created_at DESC"
            ).fetchall()

        return [self._get_team_sync(row["team_id"]) for row in team_rows]

    async def update_team_player_steam_ids(
        self,
        team_id: str,
        matched_players: list[dict[str, Any]],
        demo_id: str,
    ) -> None:
        await asyncio.to_thread(self._update_team_player_steam_ids_sync, team_id, matched_players, demo_id)

    def _update_team_player_steam_ids_sync(
        self,
        team_id: str,
        matched_players: list[dict[str, Any]],
        demo_id: str,
    ) -> None:
        self._ensure_initialized_sync()
        now = utc_now()

        with self._connect() as connection:
            for player in matched_players:
                nickname = player.get("nickname") or ""
                steam_id = player.get("steam_id")
                if not nickname or not steam_id:
                    continue

                connection.execute(
                    """
                    UPDATE team_players
                    SET
                        steam_id = COALESCE(steam_id, ?),
                        first_seen_demo_id = COALESCE(first_seen_demo_id, ?),
                        last_seen_demo_id = ?,
                        updated_at = ?
                    WHERE team_id = ? AND normalized_nickname = ?
                    """,
                    (steam_id, demo_id, demo_id, now, team_id, normalize_nickname(nickname)),
                )
                connection.execute(
                    """
                    UPDATE demo_team_players
                    SET
                        steam_id = COALESCE(steam_id, ?),
                        first_seen_demo_id = COALESCE(first_seen_demo_id, ?),
                        last_seen_demo_id = ?,
                        updated_at = ?
                    WHERE team_id = ? AND normalized_nickname = ?
                    """,
                    (steam_id, demo_id, demo_id, now, team_id, normalize_nickname(nickname)),
                )

    async def upsert_demo(
        self,
        demo_id: str,
        file_name: str,
        status: str,
        file_path: Optional[Path] = None,
        file_sha256: Optional[str] = None,
        extracted: Optional[dict[str, Any]] = None,
        analysis: Optional[dict[str, Any]] = None,
        parser_error: Optional[str] = None,
        team_id: Optional[str] = None,
    ) -> dict[str, Any]:
        return await asyncio.to_thread(
            self._upsert_demo_sync,
            demo_id,
            file_name,
            status,
            str(file_path) if file_path else None,
            file_sha256,
            extracted,
            analysis,
            parser_error,
            team_id,
        )

    def _upsert_demo_sync(
        self,
        demo_id: str,
        file_name: str,
        status: str,
        file_path: Optional[str],
        file_sha256: Optional[str],
        extracted: Optional[dict[str, Any]],
        analysis: Optional[dict[str, Any]],
        parser_error: Optional[str],
        team_id: Optional[str],
    ) -> dict[str, Any]:
        self._ensure_initialized_sync()
        now = utc_now()
        map_name = extracted.get("map") if extracted else None
        match_id = extracted.get("match_id") if extracted else None

        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO demos (
                    demo_id,
                    file_name,
                    file_path,
                    file_sha256,
                    status,
                    map_name,
                    match_id,
                    extracted_json,
                    analysis_json,
                    parser_error,
                    created_at,
                    updated_at
                    , team_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(demo_id) DO UPDATE SET
                    file_name = excluded.file_name,
                    file_path = excluded.file_path,
                    file_sha256 = excluded.file_sha256,
                    status = excluded.status,
                    map_name = excluded.map_name,
                    match_id = excluded.match_id,
                    extracted_json = excluded.extracted_json,
                    analysis_json = excluded.analysis_json,
                    parser_error = excluded.parser_error,
                    team_id = excluded.team_id,
                    updated_at = excluded.updated_at
                """,
                (
                    demo_id,
                    file_name,
                    file_path,
                    file_sha256,
                    status,
                    map_name,
                    match_id,
                    json.dumps(extracted) if extracted else None,
                    json.dumps(analysis) if analysis else None,
                    parser_error,
                    now,
                    now,
                    team_id,
                ),
            )

        if extracted:
            self._store_normalized_tables_sync(
                demo_id,
                extracted.get("normalized_tables") or {},
            )

        demo = self._get_demo_sync(demo_id)
        if demo is None:
            raise RuntimeError("Stored demo could not be read back.")
        return demo

    async def get_demo_by_sha256(self, file_sha256: str) -> Optional[dict[str, Any]]:
        return await asyncio.to_thread(self._get_demo_by_sha256_sync, file_sha256)

    def _get_demo_by_sha256_sync(self, file_sha256: str) -> Optional[dict[str, Any]]:
        self._ensure_initialized_sync()

        with self._connect() as connection:
            connection.row_factory = sqlite3.Row
            row = connection.execute(
                """
                SELECT demo_id
                FROM demos
                WHERE file_sha256 = ?
                ORDER BY created_at ASC
                LIMIT 1
                """,
                (file_sha256,),
            ).fetchone()

        if not row:
            return None
        return self._get_demo_sync(row["demo_id"])

    async def delete_demo(self, demo_id: str, delete_file: bool = True) -> bool:
        return await asyncio.to_thread(self._delete_demo_sync, demo_id, delete_file)

    def _delete_demo_sync(self, demo_id: str, delete_file: bool = True) -> bool:
        self._ensure_initialized_sync()
        demo = self._get_demo_sync(demo_id)
        if demo is None:
            return False

        with self._connect() as connection:
            for table_name in (
                "demo_rounds",
                "demo_kills",
                "demo_damages",
                "demo_shots",
                "demo_bomb_events",
                "demo_grenades",
            ):
                connection.execute(f"DELETE FROM {table_name} WHERE demo_id = ?", (demo_id,))
            connection.execute("DELETE FROM demos WHERE demo_id = ?", (demo_id,))

        if delete_file and demo.get("file_path"):
            file_path = Path(demo["file_path"])
            try:
                if file_path.exists() and file_path.is_file():
                    file_path.unlink()
            except OSError:
                pass

        return True

    def _store_normalized_tables_sync(self, demo_id: str, tables: dict[str, list[dict[str, Any]]]) -> None:
        with self._connect() as connection:
            for table_name in (
                "demo_rounds",
                "demo_kills",
                "demo_damages",
                "demo_shots",
                "demo_bomb_events",
                "demo_grenades",
            ):
                connection.execute(f"DELETE FROM {table_name} WHERE demo_id = ?", (demo_id,))

            for row in tables.get("rounds", []):
                connection.execute(
                    """
                    INSERT INTO demo_rounds (demo_id, round_number, tick, winner, reason, data_json)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        demo_id,
                        row.get("round"),
                        row.get("tick"),
                        row.get("winner"),
                        row.get("reason"),
                        json.dumps(row),
                    ),
                )

            for row in tables.get("kills", []):
                connection.execute(
                    """
                    INSERT INTO demo_kills (
                        demo_id,
                        tick,
                        round_number,
                        attacker_steam_id,
                        attacker_name,
                        victim_steam_id,
                        victim_name,
                        assister_steam_id,
                        weapon,
                        headshot,
                        data_json
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        demo_id,
                        row.get("tick"),
                        row.get("round"),
                        row.get("attacker_steamid"),
                        row.get("attacker_name"),
                        row.get("user_steamid"),
                        row.get("user_name"),
                        row.get("assister_steamid"),
                        row.get("weapon"),
                        1 if row.get("headshot") else 0,
                        json.dumps(row),
                    ),
                )

            for row in tables.get("damages", []):
                connection.execute(
                    """
                    INSERT INTO demo_damages (
                        demo_id,
                        tick,
                        round_number,
                        attacker_steam_id,
                        victim_steam_id,
                        weapon,
                        damage_health,
                        hitgroup,
                        data_json
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        demo_id,
                        row.get("tick"),
                        row.get("round"),
                        row.get("attacker_steamid"),
                        row.get("user_steamid"),
                        row.get("weapon"),
                        row.get("dmg_health"),
                        row.get("hitgroup"),
                        json.dumps(row),
                    ),
                )

            for row in tables.get("shots", []):
                connection.execute(
                    """
                    INSERT INTO demo_shots (demo_id, tick, round_number, user_steam_id, user_name, weapon, data_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        demo_id,
                        row.get("tick"),
                        row.get("round"),
                        row.get("user_steamid"),
                        row.get("user_name"),
                        row.get("weapon"),
                        json.dumps(row),
                    ),
                )

            for row in tables.get("bomb", []):
                connection.execute(
                    """
                    INSERT INTO demo_bomb_events (
                        demo_id,
                        tick,
                        round_number,
                        event_type,
                        site,
                        user_steam_id,
                        user_name,
                        data_json
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        demo_id,
                        row.get("tick"),
                        row.get("round"),
                        row.get("event_type"),
                        row.get("site"),
                        row.get("user_steamid"),
                        row.get("user_name"),
                        json.dumps(row),
                    ),
                )

            for row in tables.get("grenades", []):
                connection.execute(
                    """
                    INSERT INTO demo_grenades (
                        demo_id,
                        tick,
                        round_number,
                        grenade_type,
                        user_steam_id,
                        user_name,
                        x,
                        y,
                        z,
                        data_json
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        demo_id,
                        row.get("tick"),
                        row.get("round"),
                        row.get("grenade_type"),
                        row.get("user_steamid"),
                        row.get("user_name"),
                        row.get("x"),
                        row.get("y"),
                        row.get("z"),
                        json.dumps(row),
                    ),
                )

    async def get_normalized_tables(self, demo_id: str) -> dict[str, list[dict[str, Any]]]:
        return await asyncio.to_thread(self._get_normalized_tables_sync, demo_id)

    def _get_normalized_tables_sync(self, demo_id: str) -> dict[str, list[dict[str, Any]]]:
        self._ensure_initialized_sync()
        table_map = {
            "rounds": "demo_rounds",
            "kills": "demo_kills",
            "damages": "demo_damages",
            "shots": "demo_shots",
            "bomb": "demo_bomb_events",
            "grenades": "demo_grenades",
        }
        payload = {}

        with self._connect() as connection:
            connection.row_factory = sqlite3.Row
            for output_name, table_name in table_map.items():
                order_by = "round_number" if output_name == "rounds" else "COALESCE(tick, 0), id"
                rows = connection.execute(
                    f"SELECT data_json FROM {table_name} WHERE demo_id = ? ORDER BY {order_by}",
                    (demo_id,),
                ).fetchall()
                payload[output_name] = [json.loads(row["data_json"]) for row in rows]

        return payload

    async def get_demo(self, demo_id: str) -> Optional[dict[str, Any]]:
        return await asyncio.to_thread(self._get_demo_sync, demo_id)

    def _get_demo_sync(self, demo_id: str) -> Optional[dict[str, Any]]:
        self._ensure_initialized_sync()

        with self._connect() as connection:
            connection.row_factory = sqlite3.Row
            row = connection.execute(
                "SELECT * FROM demos WHERE demo_id = ?",
                (demo_id,),
            ).fetchone()

        if not row:
            return None

        payload = dict(row)
        payload["extracted"] = json.loads(payload.pop("extracted_json")) if payload.get("extracted_json") else None
        payload["analysis"] = json.loads(payload.pop("analysis_json")) if payload.get("analysis_json") else None
        return payload

    async def list_demos(self, limit: int = 50) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._list_demos_sync, limit)

    def _list_demos_sync(self, limit: int) -> list[dict[str, Any]]:
        self._ensure_initialized_sync()

        with self._connect() as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                """
                SELECT
                    demo_id,
                    file_name,
                    file_sha256,
                    status,
                    map_name,
                    match_id,
                    parser_error,
                    team_id,
                    created_at,
                    updated_at
                FROM demos
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        return [dict(row) for row in rows]

    async def list_team_demos(self, team_id: str) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._list_team_demos_sync, team_id)

    def _list_team_demos_sync(self, team_id: str) -> list[dict[str, Any]]:
        self._ensure_initialized_sync()

        with self._connect() as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                """
                SELECT *
                FROM demos
                WHERE team_id = ? AND status = 'parsed'
                ORDER BY created_at DESC
                """,
                (team_id,),
            ).fetchall()

        demos = []
        for row in rows:
            payload = dict(row)
            payload["extracted"] = json.loads(payload.pop("extracted_json")) if payload.get("extracted_json") else None
            payload["analysis"] = json.loads(payload.pop("analysis_json")) if payload.get("analysis_json") else None
            demos.append(payload)
        return demos


demo_store = DemoStore()


def build_demo_analysis(extracted_data: DemoExtractedData) -> dict[str, Any]:
    players = []

    for player in extracted_data.players:
        kd = player.kills if player.deaths == 0 else round(player.kills / player.deaths, 2)
        opening_duels = player.opening_kills + player.opening_deaths
        opening_success = round((player.opening_kills / opening_duels) * 100, 2) if opening_duels else None
        impact_score = round(
            (player.kills * 1.2)
            + (player.assists * 0.35)
            + (player.opening_kills * 1.5)
            + (player.clutch_wins * 2)
            + ((player.adr or 0) * 0.08)
            - (player.deaths * 0.7),
            2,
        )
        players.append(
            {
                **player.model_dump(),
                "kd": kd,
                "opening_success": opening_success,
                "impact_score": impact_score,
            }
        )

    players.sort(key=lambda item: item["impact_score"], reverse=True)
    team_names = extracted_data.teams or sorted({player.get("team") for player in players if player.get("team")})
    team_summary = []

    for team_name in team_names:
        team_players = [player for player in players if player.get("team") == team_name]
        if not team_players:
            continue

        team_summary.append(
            {
                "team": team_name,
                "players": len(team_players),
                "kills": sum(player["kills"] for player in team_players),
                "deaths": sum(player["deaths"] for player in team_players),
                "assists": sum(player["assists"] for player in team_players),
                "avg_adr": average([player.get("adr") for player in team_players]),
                "avg_kd": average([player.get("kd") for player in team_players]),
                "opening_kills": sum(player["opening_kills"] for player in team_players),
                "opening_deaths": sum(player["opening_deaths"] for player in team_players),
                "utility_damage": sum(player["utility_damage"] for player in team_players),
                "enemies_flashed": sum(player["enemies_flashed"] for player in team_players),
            }
        )

    return {
        "demo_id": extracted_data.demo_id,
        "match_id": extracted_data.match_id,
        "map": extracted_data.map,
        "played_at": extracted_data.played_at,
        "score": extracted_data.score,
        "rounds_analyzed": len(extracted_data.rounds),
        "events_analyzed": len(extracted_data.events),
        "players": players,
        "team_summary": team_summary,
        "top_fragger": players[0] if players else None,
        "parser_metadata": extracted_data.parser_metadata,
    }


def _table_row_counts(tables: dict[str, list[dict[str, Any]]]) -> dict[str, int]:
    return {
        table_name: len(tables.get(table_name) or [])
        for table_name in ("rounds", "kills", "damages", "shots", "bomb", "grenades")
    }


def build_demo_validation(demo: dict[str, Any]) -> dict[str, Any]:
    extracted = demo.get("extracted") or {}
    analysis = demo.get("analysis") or {}
    parser_metadata = extracted.get("parser_metadata") or analysis.get("parser_metadata") or {}
    team_scope = analysis.get("team_scope") or parser_metadata.get("team_scope") or {}
    tables = extracted.get("normalized_tables") or {}
    rounds = tables.get("rounds") or extracted.get("rounds") or []
    players = extracted.get("players") or []
    event_counts = parser_metadata.get("event_counts") or {}
    warnings = []
    errors = []

    table_counts = _table_row_counts(tables)
    matched_players = team_scope.get("matched_players") or []
    requested_players = team_scope.get("requested_players") or []
    missing_players = [
        player
        for player in requested_players
        if normalize_nickname(player) not in {normalize_nickname(match) for match in matched_players}
    ]

    if demo.get("status") != "parsed":
        errors.append("Demo has not been parsed successfully.")
    if not extracted:
        errors.append("No extracted payload is stored for this demo.")
    if not players:
        warnings.append("No players were extracted.")
    if not rounds:
        warnings.append("No rounds were extracted.")
    elif len(rounds) < 12:
        warnings.append("Round count is unusually low.")
    elif len(rounds) > 60:
        warnings.append("Round count is unusually high.")
    if requested_players and missing_players:
        warnings.append("Some requested team players were not matched in the demo.")
    if table_counts["kills"] == 0 and event_counts.get("player_death", 0) == 0:
        warnings.append("No kill events were detected.")
    if table_counts["shots"] == 0 and event_counts.get("weapon_fire", 0) == 0:
        warnings.append("No shot events were detected.")

    side_mapped_rounds = sum(1 for round_data in rounds if round_data.get("team_side") in ("T", "CT"))
    side_sampled_rounds = sum(1 for round_data in rounds if (round_data.get("side_sample_size") or 0) > 0)
    side_mapping_coverage = round((side_mapped_rounds / len(rounds)) * 100, 2) if rounds else None
    side_sample_coverage = round((side_sampled_rounds / len(rounds)) * 100, 2) if rounds else None

    if requested_players and rounds and side_mapping_coverage is not None and side_mapping_coverage < 80:
        warnings.append("Side mapping coverage is low for team rounds.")

    return {
        "demo_id": demo.get("demo_id"),
        "status": demo.get("status"),
        "is_valid": not errors,
        "health": "error" if errors else "warning" if warnings else "ok",
        "errors": errors,
        "warnings": warnings,
        "parser": parser_metadata.get("parser"),
        "map": extracted.get("map") or demo.get("map_name"),
        "match_id": extracted.get("match_id") or demo.get("match_id"),
        "round_count": len(rounds),
        "round_count_sanity": {
            "status": "ok" if 12 <= len(rounds) <= 60 else "warning",
            "expected_min": 12,
            "expected_max": 60,
        },
        "event_counts": event_counts,
        "table_counts": table_counts,
        "players": {
            "extracted_count": len(players),
            "names": [player.get("nickname") for player in players if player.get("nickname")],
        },
        "team_scope": {
            "team_id": team_scope.get("team_id") or demo.get("team_id"),
            "team_name": team_scope.get("team_name"),
            "requested_players": requested_players,
            "matched_players": matched_players,
            "matched_count": team_scope.get("matched_count", len(matched_players)),
            "missing_players": missing_players,
            "detected_team_names": team_scope.get("detected_team_names") or [],
        },
        "side_mapping": {
            "rounds_total": len(rounds),
            "rounds_with_team_side": side_mapped_rounds,
            "rounds_with_side_sample": side_sampled_rounds,
            "coverage_percent": side_mapping_coverage,
            "sample_coverage_percent": side_sample_coverage,
        },
        "parser_error": demo.get("parser_error"),
    }


def build_team_scoped_extracted_data(
    extracted_data: DemoExtractedData,
    team: dict[str, Any],
) -> tuple[DemoExtractedData, dict[str, Any]]:
    team_players = team.get("players", [])
    wanted_nicknames = {player["normalized_nickname"] for player in team_players}
    wanted_steam_ids = {str(player["steam_id"]) for player in team_players if player.get("steam_id")}
    matched_players = []

    for player in extracted_data.players:
        nickname_match = normalize_nickname(player.nickname) in wanted_nicknames
        steam_match = bool(player.steam_id and str(player.steam_id) in wanted_steam_ids)
        if nickname_match or steam_match:
            matched_players.append(player)

    detected_team_names = sorted({player.team for player in matched_players if player.team})
    scoped_score = {
        team_name: score
        for team_name, score in extracted_data.score.items()
        if team_name in detected_team_names
    }
    matched_steam_ids = {player.steam_id for player in matched_players if player.steam_id}
    base_rounds = extracted_data.rounds or extracted_data.normalized_tables.get("rounds", [])
    scoped_rounds = build_team_round_context(base_rounds, matched_steam_ids)
    scoped_tables = filter_normalized_tables_for_team(extracted_data.normalized_tables, matched_steam_ids)
    scoped_tables["rounds"] = scoped_rounds
    scoped = extracted_data.model_copy(
        update={
            "players": matched_players,
            "teams": detected_team_names,
            "score": scoped_score,
            "rounds": scoped_rounds,
            "normalized_tables": scoped_tables,
            "parser_metadata": {
                **extracted_data.parser_metadata,
                "team_scope": {
                    "team_id": team.get("team_id"),
                    "team_name": team.get("name"),
                    "requested_players": [player["nickname"] for player in team_players],
                    "matched_players": [player.nickname for player in matched_players],
                    "matched_count": len(matched_players),
                    "detected_team_names": detected_team_names,
                },
            },
        }
    )
    metadata = scoped.parser_metadata["team_scope"]
    return scoped, metadata


def build_team_round_context(
    rounds: list[dict[str, Any]],
    steam_ids: set[str],
) -> list[dict[str, Any]]:
    enriched_rounds = []

    for round_data in rounds:
        player_sides = round_data.get("player_sides") or {}
        side_counts: dict[str, int] = {}
        for steam_id in steam_ids:
            side = player_sides.get(str(steam_id))
            if side:
                side_counts[side] = side_counts.get(side, 0) + 1

        team_side = None
        if side_counts:
            team_side = max(side_counts.items(), key=lambda item: item[1])[0]
        winner_side = round_data.get("winner")
        if team_side and winner_side in ("T", "CT"):
            team_result = "win" if team_side == winner_side else "loss"
        else:
            team_result = "unknown"

        enriched_rounds.append(
            {
                **round_data,
                "team_side": team_side,
                "opponent_side": "CT" if team_side == "T" else "T" if team_side == "CT" else None,
                "team_result": team_result,
                "side_sample_size": sum(side_counts.values()),
            }
        )

    return enriched_rounds


def filter_normalized_tables_for_team(
    tables: dict[str, list[dict[str, Any]]],
    steam_ids: set[str],
) -> dict[str, list[dict[str, Any]]]:
    if not steam_ids:
        return {key: [] for key in tables}

    def has_any_steam_id(record: dict[str, Any], keys: tuple[str, ...]) -> bool:
        return any(str(record.get(key)) in steam_ids for key in keys if record.get(key) is not None)

    return {
        "rounds": list(tables.get("rounds", [])),
        "kills": [
            record
            for record in tables.get("kills", [])
            if has_any_steam_id(record, ("attacker_steamid", "user_steamid", "assister_steamid"))
        ],
        "damages": [
            record
            for record in tables.get("damages", [])
            if has_any_steam_id(record, ("attacker_steamid", "user_steamid"))
        ],
        "shots": [
            record
            for record in tables.get("shots", [])
            if has_any_steam_id(record, ("user_steamid",))
        ],
        "bomb": [
            record
            for record in tables.get("bomb", [])
        ],
        "grenades": [
            record
            for record in tables.get("grenades", [])
            if has_any_steam_id(record, ("user_steamid",))
        ],
    }


def _result_from_score(score: dict[str, Any], team_names: list[str]) -> str:
    if not score or not team_names:
        return "unknown"

    team_score = max((score.get(team_name) or 0 for team_name in team_names), default=0)
    opponent_score = max(
        (value for key, value in score.items() if key not in team_names),
        default=None,
    )
    if opponent_score is None:
        return "unknown"
    if team_score > opponent_score:
        return "win"
    if team_score < opponent_score:
        return "loss"
    return "draw"


def build_team_demo_summary(team: dict[str, Any], demos: list[dict[str, Any]]) -> dict[str, Any]:
    parsed_demos = [demo for demo in demos if demo.get("analysis")]
    player_buckets: dict[str, dict[str, Any]] = {}
    map_buckets: dict[str, dict[str, Any]] = {}
    recent_demos = []
    total_rounds = 0
    wins = 0
    losses = 0
    table_counts = {
        "rounds": 0,
        "kills": 0,
        "damages": 0,
        "shots": 0,
        "bomb": 0,
        "grenades": 0,
    }

    for demo in parsed_demos:
        analysis = demo.get("analysis") or {}
        extracted = demo.get("extracted") or {}
        team_scope = analysis.get("team_scope") or extracted.get("parser_metadata", {}).get("team_scope", {})
        team_names = team_scope.get("detected_team_names") or extracted.get("teams") or []
        score = analysis.get("score") or extracted.get("score") or {}
        result = _result_from_score(score, team_names)
        map_name = analysis.get("map") or extracted.get("map") or "unknown"
        rounds_analyzed = analysis.get("rounds_analyzed") or len(extracted.get("rounds") or [])
        total_rounds += rounds_analyzed

        if result == "win":
            wins += 1
        elif result == "loss":
            losses += 1

        normalized_tables = extracted.get("normalized_tables") or {}
        for table_name in table_counts:
            table_counts[table_name] += len(normalized_tables.get(table_name) or [])

        if map_name not in map_buckets:
            map_buckets[map_name] = {
                "map": map_name,
                "demos": 0,
                "wins": 0,
                "losses": 0,
                "rounds": 0,
                "kills": 0,
                "deaths": 0,
                "assists": 0,
                "adr_values": [],
                "kd_values": [],
            }

        map_bucket = map_buckets[map_name]
        map_bucket["demos"] += 1
        map_bucket["rounds"] += rounds_analyzed
        if result == "win":
            map_bucket["wins"] += 1
        elif result == "loss":
            map_bucket["losses"] += 1

        for player in analysis.get("players", []):
            nickname = player.get("nickname") or "unknown"
            if nickname not in player_buckets:
                player_buckets[nickname] = {
                    "nickname": nickname,
                    "steam_id": player.get("steam_id"),
                    "demos": 0,
                    "kills": 0,
                    "deaths": 0,
                    "assists": 0,
                    "adr_values": [],
                    "kd_values": [],
                    "headshot_values": [],
                    "enemies_flashed": 0,
                    "maps": {},
                }

            bucket = player_buckets[nickname]
            bucket["steam_id"] = bucket.get("steam_id") or player.get("steam_id")
            bucket["demos"] += 1
            bucket["kills"] += player.get("kills") or 0
            bucket["deaths"] += player.get("deaths") or 0
            bucket["assists"] += player.get("assists") or 0
            bucket["enemies_flashed"] += player.get("enemies_flashed") or 0
            bucket["adr_values"].append(player.get("adr"))
            bucket["kd_values"].append(player.get("kd"))
            bucket["headshot_values"].append(player.get("headshot_percent"))
            bucket["maps"][map_name] = bucket["maps"].get(map_name, 0) + 1

            map_bucket["kills"] += player.get("kills") or 0
            map_bucket["deaths"] += player.get("deaths") or 0
            map_bucket["assists"] += player.get("assists") or 0
            map_bucket["adr_values"].append(player.get("adr"))
            map_bucket["kd_values"].append(player.get("kd"))

        recent_demos.append(
            {
                "demo_id": demo.get("demo_id"),
                "file_name": demo.get("file_name"),
                "created_at": demo.get("created_at"),
                "map": map_name,
                "score": score,
                "result": result,
                "rounds": rounds_analyzed,
                "matched_players": team_scope.get("matched_players") or [],
                "matched_count": team_scope.get("matched_count"),
            }
        )

    player_summaries = []
    for bucket in player_buckets.values():
        deaths = bucket["deaths"]
        kills = bucket["kills"]
        player_summaries.append(
            {
                "nickname": bucket["nickname"],
                "steam_id": bucket.get("steam_id"),
                "demos": bucket["demos"],
                "kills": kills,
                "deaths": deaths,
                "assists": bucket["assists"],
                "kd": round(kills / deaths, 2) if deaths else kills,
                "avg_adr": average(bucket["adr_values"]),
                "avg_kd": average(bucket["kd_values"]),
                "avg_headshot_percent": average(bucket["headshot_values"]),
                "enemies_flashed": bucket["enemies_flashed"],
                "maps": bucket["maps"],
            }
        )

    map_summaries = []
    for bucket in map_buckets.values():
        known_results = bucket["wins"] + bucket["losses"]
        deaths = bucket["deaths"]
        kills = bucket["kills"]
        map_summaries.append(
            {
                "map": bucket["map"],
                "demos": bucket["demos"],
                "wins": bucket["wins"],
                "losses": bucket["losses"],
                "winrate": round((bucket["wins"] / known_results) * 100, 2) if known_results else None,
                "rounds": bucket["rounds"],
                "kills": kills,
                "deaths": deaths,
                "assists": bucket["assists"],
                "kd": round(kills / deaths, 2) if deaths else kills,
                "avg_adr": average(bucket["adr_values"]),
                "avg_kd": average(bucket["kd_values"]),
            }
        )

    known_results = wins + losses
    player_summaries.sort(key=lambda item: (item["demos"], item["kills"]), reverse=True)
    map_summaries.sort(key=lambda item: item["demos"], reverse=True)

    return {
        "team_id": team.get("team_id"),
        "team_name": team.get("name"),
        "demos_analyzed": len(parsed_demos),
        "maps_played": len(map_summaries),
        "total_rounds": total_rounds,
        "wins": wins,
        "losses": losses,
        "winrate": round((wins / known_results) * 100, 2) if known_results else None,
        "players": player_summaries,
        "map_stats": map_summaries,
        "recent_demos": recent_demos[:10],
        "data_coverage": {
            "parsed_demos": len(parsed_demos),
            "table_rows": table_counts,
            "players_with_steam_id": sum(1 for player in team.get("players", []) if player.get("steam_id")),
            "registered_players": len(team.get("players", [])),
        },
    }


def _player_demo_row(demo: dict[str, Any], player: dict[str, Any]) -> dict[str, Any]:
    analysis = demo.get("analysis") or {}
    extracted = demo.get("extracted") or {}
    map_name = analysis.get("map") or extracted.get("map") or "unknown"
    return {
        "demo_id": demo.get("demo_id"),
        "file_name": demo.get("file_name"),
        "created_at": demo.get("created_at"),
        "map": map_name,
        "kills": player.get("kills") or 0,
        "deaths": player.get("deaths") or 0,
        "assists": player.get("assists") or 0,
        "kd": player.get("kd"),
        "adr": player.get("adr"),
        "headshot_percent": player.get("headshot_percent"),
        "enemies_flashed": player.get("enemies_flashed") or 0,
    }


def _trend_summary(rows: list[dict[str, Any]], recent_count: int = 5) -> dict[str, Any]:
    recent = rows[:recent_count]
    previous = rows[recent_count : recent_count * 2]

    def segment_summary(segment: list[dict[str, Any]]) -> dict[str, Any]:
        kills = sum(row["kills"] for row in segment)
        deaths = sum(row["deaths"] for row in segment)
        return {
            "demos": len(segment),
            "kills": kills,
            "deaths": deaths,
            "kd": round(kills / deaths, 2) if deaths else kills,
            "avg_adr": average([row.get("adr") for row in segment]),
        }

    recent_summary = segment_summary(recent)
    previous_summary = segment_summary(previous)
    recent_adr = recent_summary.get("avg_adr")
    previous_adr = previous_summary.get("avg_adr")
    adr_delta = (
        round(recent_adr - previous_adr, 2)
        if recent_adr is not None and previous_adr is not None
        else None
    )

    return {
        "recent": recent_summary,
        "previous": previous_summary,
        "delta": {
            "kd": (
                round(recent_summary["kd"] - previous_summary["kd"], 2)
                if previous_summary["demos"]
                else None
            ),
            "avg_adr": adr_delta,
        },
    }


def build_team_player_demo_summary(team: dict[str, Any], demos: list[dict[str, Any]]) -> dict[str, Any]:
    player_buckets: dict[str, dict[str, Any]] = {}
    team_players_by_steam, team_players_by_nickname = team_player_identity_maps(team)

    for team_player in team.get("players", []):
        nickname = team_player.get("nickname")
        if not nickname:
            continue
        key = f"steam:{team_player.get('steam_id')}" if team_player.get("steam_id") else f"name:{normalize_nickname(nickname)}"
        player_buckets[key] = {
            "nickname": nickname,
            "steam_id": team_player.get("steam_id"),
            "faceit_player_id": team_player.get("faceit_player_id"),
            "faceit_nickname": team_player.get("faceit_nickname"),
            "demos": [],
            "maps": {},
            "shots_fired": 0,
            "grenades_thrown": 0,
            "bomb_plants": 0,
            "bomb_defuses": 0,
        }

    def bucket_for_player(player: dict[str, Any]) -> dict[str, Any]:
        canonical_player = canonical_team_player_for_demo_player(player, team_players_by_steam, team_players_by_nickname)
        steam_id = player.get("steam_id") or canonical_player.get("steam_id") if canonical_player else player.get("steam_id")
        nickname = (
            canonical_player.get("nickname")
            if canonical_player and canonical_player.get("nickname")
            else player.get("nickname")
        )
        key = f"steam:{steam_id}" if steam_id else f"name:{normalize_nickname(nickname or 'unknown')}"
        if key not in player_buckets:
            player_buckets[key] = {
                "nickname": nickname or "unknown",
                "steam_id": steam_id,
                "faceit_player_id": canonical_player.get("faceit_player_id") if canonical_player else None,
                "faceit_nickname": canonical_player.get("faceit_nickname") if canonical_player else None,
                "demos": [],
                "maps": {},
                "shots_fired": 0,
                "grenades_thrown": 0,
                "bomb_plants": 0,
                "bomb_defuses": 0,
            }
        bucket = player_buckets[key]
        bucket["steam_id"] = bucket.get("steam_id") or steam_id
        return bucket

    for demo in demos:
        analysis = demo.get("analysis") or {}
        extracted = demo.get("extracted") or {}
        normalized_tables = extracted.get("normalized_tables") or {}
        map_name = analysis.get("map") or extracted.get("map") or "unknown"
        players_by_steam = {
            player.get("steam_id"): player
            for player in analysis.get("players", [])
            if player.get("steam_id")
        }

        for player in analysis.get("players", []):
            nickname = player.get("nickname")
            if not nickname:
                continue
            bucket = bucket_for_player(player)
            bucket["demos"].append(_player_demo_row(demo, player))
            bucket["maps"][map_name] = bucket["maps"].get(map_name, 0) + 1

        for shot in normalized_tables.get("shots", []):
            player = players_by_steam.get(str(shot.get("user_steamid")))
            if player:
                bucket_for_player(player)["shots_fired"] += 1

        for grenade in normalized_tables.get("grenades", []):
            player = players_by_steam.get(str(grenade.get("user_steamid")))
            if player:
                bucket_for_player(player)["grenades_thrown"] += 1

        for bomb_event in normalized_tables.get("bomb", []):
            player = players_by_steam.get(str(bomb_event.get("user_steamid")))
            if not player:
                continue
            if bomb_event.get("event_type") == "planted":
                bucket_for_player(player)["bomb_plants"] += 1
            elif bomb_event.get("event_type") == "defused":
                bucket_for_player(player)["bomb_defuses"] += 1

    player_summaries = []
    for bucket in player_buckets.values():
        rows = sorted(bucket["demos"], key=lambda row: row.get("created_at") or "", reverse=True)
        kills = sum(row["kills"] for row in rows)
        deaths = sum(row["deaths"] for row in rows)
        map_stats = []

        for map_name, count in sorted(bucket["maps"].items(), key=lambda item: item[1], reverse=True):
            map_rows = [row for row in rows if row["map"] == map_name]
            map_kills = sum(row["kills"] for row in map_rows)
            map_deaths = sum(row["deaths"] for row in map_rows)
            map_stats.append(
                {
                    "map": map_name,
                    "demos": count,
                    "kills": map_kills,
                    "deaths": map_deaths,
                    "kd": round(map_kills / map_deaths, 2) if map_deaths else map_kills,
                    "avg_adr": average([row.get("adr") for row in map_rows]),
                }
            )

        best_map = max(
            map_stats,
            key=lambda item: ((item.get("avg_adr") or 0), item.get("kd") or 0, item["demos"]),
            default=None,
        )
        weakest_map = min(
            map_stats,
            key=lambda item: ((item.get("avg_adr") or 0), item.get("kd") or 0, -item["demos"]),
            default=None,
        )

        player_summaries.append(
            {
                "nickname": bucket["nickname"],
                "steam_id": bucket.get("steam_id"),
                "faceit_player_id": bucket.get("faceit_player_id"),
                "faceit_nickname": bucket.get("faceit_nickname"),
                "demos_played": len(rows),
                "maps_played": len(map_stats),
                "kills": kills,
                "deaths": deaths,
                "assists": sum(row["assists"] for row in rows),
                "kd": round(kills / deaths, 2) if deaths else kills,
                "avg_adr": average([row.get("adr") for row in rows]),
                "avg_headshot_percent": average([row.get("headshot_percent") for row in rows]),
                "enemies_flashed": sum(row["enemies_flashed"] for row in rows),
                "shots_fired": bucket["shots_fired"],
                "grenades_thrown": bucket["grenades_thrown"],
                "bomb_plants": bucket["bomb_plants"],
                "bomb_defuses": bucket["bomb_defuses"],
                "best_map": best_map,
                "weakest_map": weakest_map,
                "map_stats": map_stats,
                "recent_demos": rows[:10],
                "trend": _trend_summary(rows),
            }
        )

    player_summaries.sort(key=lambda item: (item["demos_played"], item["kills"]), reverse=True)
    return {
        "team_id": team.get("team_id"),
        "team_name": team.get("name"),
        "demos_analyzed": len(demos),
        "players": player_summaries,
    }


def _sample_quality(demos_count: int) -> str:
    if demos_count < 3:
        return "low_sample"
    if demos_count < 6:
        return "medium_sample"
    return "reliable_sample"


def build_team_map_demo_summary(team: dict[str, Any], demos: list[dict[str, Any]]) -> dict[str, Any]:
    map_buckets: dict[str, dict[str, Any]] = {}

    for demo in demos:
        analysis = demo.get("analysis") or {}
        extracted = demo.get("extracted") or {}
        normalized_tables = extracted.get("normalized_tables") or {}
        team_scope = analysis.get("team_scope") or extracted.get("parser_metadata", {}).get("team_scope", {})
        team_names = team_scope.get("detected_team_names") or extracted.get("teams") or []
        score = analysis.get("score") or extracted.get("score") or {}
        result = _result_from_score(score, team_names)
        map_name = analysis.get("map") or extracted.get("map") or "unknown"
        rounds_analyzed = analysis.get("rounds_analyzed") or len(extracted.get("rounds") or [])

        if map_name not in map_buckets:
            map_buckets[map_name] = {
                "map": map_name,
                "demos": 0,
                "wins": 0,
                "losses": 0,
                "rounds": 0,
                "kills": 0,
                "deaths": 0,
                "assists": 0,
                "adr_values": [],
                "kd_values": [],
                "players": {},
                "shots": 0,
                "grenades": 0,
                "bomb_plants": 0,
                "bomb_defuses": 0,
                "recent_demos": [],
            }

        bucket = map_buckets[map_name]
        bucket["demos"] += 1
        bucket["rounds"] += rounds_analyzed
        if result == "win":
            bucket["wins"] += 1
        elif result == "loss":
            bucket["losses"] += 1

        players_by_steam = {
            player.get("steam_id"): player
            for player in analysis.get("players", [])
            if player.get("steam_id")
        }

        for player in analysis.get("players", []):
            nickname = player.get("nickname") or "unknown"
            if nickname not in bucket["players"]:
                bucket["players"][nickname] = {
                    "nickname": nickname,
                    "steam_id": player.get("steam_id"),
                    "demos": 0,
                    "kills": 0,
                    "deaths": 0,
                    "assists": 0,
                    "adr_values": [],
                    "kd_values": [],
                    "headshot_values": [],
                    "enemies_flashed": 0,
                }

            player_bucket = bucket["players"][nickname]
            player_bucket["steam_id"] = player_bucket.get("steam_id") or player.get("steam_id")
            player_bucket["demos"] += 1
            player_bucket["kills"] += player.get("kills") or 0
            player_bucket["deaths"] += player.get("deaths") or 0
            player_bucket["assists"] += player.get("assists") or 0
            player_bucket["adr_values"].append(player.get("adr"))
            player_bucket["kd_values"].append(player.get("kd"))
            player_bucket["headshot_values"].append(player.get("headshot_percent"))
            player_bucket["enemies_flashed"] += player.get("enemies_flashed") or 0

            bucket["kills"] += player.get("kills") or 0
            bucket["deaths"] += player.get("deaths") or 0
            bucket["assists"] += player.get("assists") or 0
            bucket["adr_values"].append(player.get("adr"))
            bucket["kd_values"].append(player.get("kd"))

        bucket["shots"] += len(normalized_tables.get("shots") or [])
        bucket["grenades"] += len(normalized_tables.get("grenades") or [])
        for bomb_event in normalized_tables.get("bomb") or []:
            if bomb_event.get("event_type") == "planted":
                bucket["bomb_plants"] += 1
            elif bomb_event.get("event_type") == "defused":
                bucket["bomb_defuses"] += 1

        bucket["recent_demos"].append(
            {
                "demo_id": demo.get("demo_id"),
                "file_name": demo.get("file_name"),
                "created_at": demo.get("created_at"),
                "score": score,
                "result": result,
                "rounds": rounds_analyzed,
            }
        )

    map_summaries = []
    for bucket in map_buckets.values():
        known_results = bucket["wins"] + bucket["losses"]
        kills = bucket["kills"]
        deaths = bucket["deaths"]
        player_summaries = []

        for player_bucket in bucket["players"].values():
            player_kills = player_bucket["kills"]
            player_deaths = player_bucket["deaths"]
            player_summaries.append(
                {
                    "nickname": player_bucket["nickname"],
                    "steam_id": player_bucket.get("steam_id"),
                    "demos": player_bucket["demos"],
                    "kills": player_kills,
                    "deaths": player_deaths,
                    "assists": player_bucket["assists"],
                    "kd": round(player_kills / player_deaths, 2) if player_deaths else player_kills,
                    "avg_adr": average(player_bucket["adr_values"]),
                    "avg_kd": average(player_bucket["kd_values"]),
                    "avg_headshot_percent": average(player_bucket["headshot_values"]),
                    "enemies_flashed": player_bucket["enemies_flashed"],
                }
            )

        player_summaries.sort(key=lambda item: ((item.get("avg_adr") or 0), item["kills"]), reverse=True)
        best_player = player_summaries[0] if player_summaries else None
        weakest_player = (
            min(player_summaries, key=lambda item: ((item.get("avg_adr") or 0), item.get("kd") or 0))
            if player_summaries
            else None
        )

        map_summaries.append(
            {
                "map": bucket["map"],
                "demos": bucket["demos"],
                "sample_quality": _sample_quality(bucket["demos"]),
                "wins": bucket["wins"],
                "losses": bucket["losses"],
                "winrate": round((bucket["wins"] / known_results) * 100, 2) if known_results else None,
                "rounds": bucket["rounds"],
                "kills": kills,
                "deaths": deaths,
                "assists": bucket["assists"],
                "kd": round(kills / deaths, 2) if deaths else kills,
                "avg_adr": average(bucket["adr_values"]),
                "avg_kd": average(bucket["kd_values"]),
                "shots": bucket["shots"],
                "grenades": bucket["grenades"],
                "utility_per_round": round(bucket["grenades"] / bucket["rounds"], 2) if bucket["rounds"] else None,
                "bomb_plants": bucket["bomb_plants"],
                "bomb_defuses": bucket["bomb_defuses"],
                "best_player": best_player,
                "weakest_player": weakest_player,
                "players": player_summaries,
                "recent_demos": sorted(
                    bucket["recent_demos"],
                    key=lambda item: item.get("created_at") or "",
                    reverse=True,
                )[:10],
            }
        )

    map_summaries.sort(key=lambda item: (item["demos"], item.get("winrate") or 0), reverse=True)
    return {
        "team_id": team.get("team_id"),
        "team_name": team.get("name"),
        "demos_analyzed": len(demos),
        "maps": map_summaries,
    }


def _is_team_steam_id(value: Any, steam_ids: set[str]) -> bool:
    return value is not None and str(value) in steam_ids


def build_team_tactics_demo_summary(
    team: dict[str, Any],
    demos: list[dict[str, Any]],
    trade_window_ticks: int = 320,
) -> dict[str, Any]:
    team_players_by_steam, team_players_by_nickname = team_player_identity_maps(team)
    team_steam_ids = {
        str(player.get("steam_id"))
        for player in team.get("players", [])
        if player.get("steam_id")
    }
    player_buckets: dict[str, dict[str, Any]] = {}
    map_buckets: dict[str, dict[str, Any]] = {}
    total_rounds = 0
    opening_kills = 0
    opening_deaths = 0
    trade_kills = 0
    traded_deaths = 0
    untraded_deaths = 0
    trade_times = []
    recent_demos = []
    side_buckets = {
        "T": {"rounds": 0, "wins": 0, "losses": 0},
        "CT": {"rounds": 0, "wins": 0, "losses": 0},
    }

    def player_bucket(nickname: str, steam_id: Optional[str]) -> dict[str, Any]:
        key = steam_id or nickname
        if key not in player_buckets:
            canonical_player = None
            if steam_id and str(steam_id) in team_players_by_steam:
                canonical_player = team_players_by_steam[str(steam_id)]
            elif nickname:
                canonical_player = team_players_by_nickname.get(normalize_nickname(nickname))
            player_buckets[key] = {
                "nickname": (canonical_player.get("nickname") if canonical_player else None) or nickname,
                "steam_id": steam_id,
                "opening_kills": 0,
                "opening_deaths": 0,
                "trade_kills": 0,
                "traded_deaths": 0,
                "untraded_deaths": 0,
                "trade_times": [],
                "rounds": 0,
            }
        return player_buckets[key]

    for demo in demos:
        analysis = demo.get("analysis") or {}
        extracted = demo.get("extracted") or {}
        normalized_tables = extracted.get("normalized_tables") or {}
        kills = sorted(normalized_tables.get("kills") or [], key=lambda item: item.get("tick") or 0)
        rounds = normalized_tables.get("rounds") or extracted.get("rounds") or []
        map_name = analysis.get("map") or extracted.get("map") or "unknown"
        demo_rounds = len(rounds)
        total_rounds += demo_rounds
        for round_data in rounds:
            side = round_data.get("team_side")
            result = round_data.get("team_result")
            if side in side_buckets:
                side_buckets[side]["rounds"] += 1
                if result == "win":
                    side_buckets[side]["wins"] += 1
                elif result == "loss":
                    side_buckets[side]["losses"] += 1

        demo_team_ids = {
            str(player.get("steam_id"))
            for player in analysis.get("players", [])
            if player.get("steam_id")
        }
        active_team_ids = team_steam_ids or demo_team_ids
        players_by_steam = {
            str(player.get("steam_id")): player
            for player in analysis.get("players", [])
            if player.get("steam_id")
        }
        for steam_id, player in players_by_steam.items():
            if steam_id in active_team_ids:
                player_bucket(player.get("nickname") or steam_id, steam_id)["rounds"] += demo_rounds

        if map_name not in map_buckets:
            map_buckets[map_name] = {
                "map": map_name,
                "rounds": 0,
                "opening_kills": 0,
                "opening_deaths": 0,
                "trade_kills": 0,
                "traded_deaths": 0,
                "untraded_deaths": 0,
                "trade_times": [],
            }
        map_bucket = map_buckets[map_name]
        map_bucket["rounds"] += demo_rounds

        kills_by_round: dict[Any, list[dict[str, Any]]] = {}
        for kill in kills:
            round_number = kill.get("round")
            kills_by_round.setdefault(round_number, []).append(kill)

        demo_opening_kills = 0
        demo_opening_deaths = 0
        demo_trade_kills = 0
        demo_traded_deaths = 0
        demo_untraded_deaths = 0

        for round_kills in kills_by_round.values():
            combat_kills = [
                kill
                for kill in round_kills
                if kill.get("attacker_steamid")
                and kill.get("user_steamid")
                and str(kill.get("attacker_steamid")) != str(kill.get("user_steamid"))
            ]
            if not combat_kills:
                continue

            first_kill = combat_kills[0]
            attacker_is_team = _is_team_steam_id(first_kill.get("attacker_steamid"), active_team_ids)
            victim_is_team = _is_team_steam_id(first_kill.get("user_steamid"), active_team_ids)
            if attacker_is_team and not victim_is_team:
                opening_kills += 1
                demo_opening_kills += 1
                map_bucket["opening_kills"] += 1
                attacker = players_by_steam.get(str(first_kill.get("attacker_steamid")))
                if attacker:
                    player_bucket(attacker.get("nickname") or str(first_kill.get("attacker_steamid")), str(first_kill.get("attacker_steamid")))["opening_kills"] += 1
            elif victim_is_team and not attacker_is_team:
                opening_deaths += 1
                demo_opening_deaths += 1
                map_bucket["opening_deaths"] += 1
                victim = players_by_steam.get(str(first_kill.get("user_steamid")))
                if victim:
                    player_bucket(victim.get("nickname") or str(first_kill.get("user_steamid")), str(first_kill.get("user_steamid")))["opening_deaths"] += 1

            pending_team_deaths = []
            for kill in combat_kills:
                tick = kill.get("tick") or 0
                attacker_id = str(kill.get("attacker_steamid"))
                victim_id = str(kill.get("user_steamid"))
                attacker_is_team = attacker_id in active_team_ids
                victim_is_team = victim_id in active_team_ids

                for pending in pending_team_deaths:
                    if pending.get("traded"):
                        continue
                    if (
                        attacker_is_team
                        and not victim_is_team
                        and victim_id == pending["enemy_attacker_id"]
                        and tick - pending["death_tick"] <= trade_window_ticks
                    ):
                        pending["traded"] = True
                        pending["trade_tick"] = tick
                        pending["trader_id"] = attacker_id
                        delta = tick - pending["death_tick"]
                        trade_kills += 1
                        traded_deaths += 1
                        demo_trade_kills += 1
                        demo_traded_deaths += 1
                        trade_times.append(delta)
                        map_bucket["trade_kills"] += 1
                        map_bucket["traded_deaths"] += 1
                        map_bucket["trade_times"].append(delta)
                        trader = players_by_steam.get(attacker_id)
                        dead_player = players_by_steam.get(pending["team_victim_id"])
                        if trader:
                            bucket = player_bucket(trader.get("nickname") or attacker_id, attacker_id)
                            bucket["trade_kills"] += 1
                            bucket["trade_times"].append(delta)
                        if dead_player:
                            player_bucket(dead_player.get("nickname") or pending["team_victim_id"], pending["team_victim_id"])["traded_deaths"] += 1
                        break

                if victim_is_team and not attacker_is_team:
                    pending_team_deaths.append(
                        {
                            "team_victim_id": victim_id,
                            "enemy_attacker_id": attacker_id,
                            "death_tick": tick,
                            "traded": False,
                        }
                    )

            for pending in pending_team_deaths:
                if pending.get("traded"):
                    continue
                untraded_deaths += 1
                demo_untraded_deaths += 1
                map_bucket["untraded_deaths"] += 1
                dead_player = players_by_steam.get(pending["team_victim_id"])
                if dead_player:
                    player_bucket(dead_player.get("nickname") or pending["team_victim_id"], pending["team_victim_id"])["untraded_deaths"] += 1

        recent_demos.append(
            {
                "demo_id": demo.get("demo_id"),
                "file_name": demo.get("file_name"),
                "created_at": demo.get("created_at"),
                "map": map_name,
                "rounds": demo_rounds,
                "opening_kills": demo_opening_kills,
                "opening_deaths": demo_opening_deaths,
                "trade_kills": demo_trade_kills,
                "traded_deaths": demo_traded_deaths,
                "untraded_deaths": demo_untraded_deaths,
            }
        )

    player_summaries = []
    for bucket in player_buckets.values():
        opening_duels = bucket["opening_kills"] + bucket["opening_deaths"]
        death_trade_opportunities = bucket["traded_deaths"] + bucket["untraded_deaths"]
        player_summaries.append(
            {
                "nickname": bucket["nickname"],
                "steam_id": bucket.get("steam_id"),
                "rounds": bucket["rounds"],
                "opening_kills": bucket["opening_kills"],
                "opening_deaths": bucket["opening_deaths"],
                "opening_success": round((bucket["opening_kills"] / opening_duels) * 100, 2) if opening_duels else None,
                "trade_kills": bucket["trade_kills"],
                "traded_deaths": bucket["traded_deaths"],
                "untraded_deaths": bucket["untraded_deaths"],
                "traded_death_rate": (
                    round((bucket["traded_deaths"] / death_trade_opportunities) * 100, 2)
                    if death_trade_opportunities
                    else None
                ),
                "avg_time_to_trade_ticks": average(bucket["trade_times"]),
            }
        )

    map_summaries = []
    for bucket in map_buckets.values():
        opening_duels = bucket["opening_kills"] + bucket["opening_deaths"]
        death_trade_opportunities = bucket["traded_deaths"] + bucket["untraded_deaths"]
        map_summaries.append(
            {
                "map": bucket["map"],
                "rounds": bucket["rounds"],
                "opening_kills": bucket["opening_kills"],
                "opening_deaths": bucket["opening_deaths"],
                "opening_success": round((bucket["opening_kills"] / opening_duels) * 100, 2) if opening_duels else None,
                "trade_kills": bucket["trade_kills"],
                "traded_deaths": bucket["traded_deaths"],
                "untraded_deaths": bucket["untraded_deaths"],
                "traded_death_rate": (
                    round((bucket["traded_deaths"] / death_trade_opportunities) * 100, 2)
                    if death_trade_opportunities
                    else None
                ),
                "avg_time_to_trade_ticks": average(bucket["trade_times"]),
            }
        )

    opening_duels = opening_kills + opening_deaths
    death_trade_opportunities = traded_deaths + untraded_deaths
    player_summaries.sort(key=lambda item: (item["opening_kills"], item["trade_kills"]), reverse=True)
    map_summaries.sort(key=lambda item: item["rounds"], reverse=True)
    return {
        "team_id": team.get("team_id"),
        "team_name": team.get("name"),
        "demos_analyzed": len(demos),
        "rounds_analyzed": total_rounds,
        "trade_window_ticks": trade_window_ticks,
        "team": {
            "opening_kills": opening_kills,
            "opening_deaths": opening_deaths,
            "opening_success": round((opening_kills / opening_duels) * 100, 2) if opening_duels else None,
            "trade_kills": trade_kills,
            "traded_deaths": traded_deaths,
            "untraded_deaths": untraded_deaths,
            "traded_death_rate": (
                round((traded_deaths / death_trade_opportunities) * 100, 2)
                if death_trade_opportunities
                else None
            ),
            "avg_time_to_trade_ticks": average(trade_times),
        },
        "side_summary": {
            side: {
                **bucket,
                "winrate": (
                    round((bucket["wins"] / (bucket["wins"] + bucket["losses"])) * 100, 2)
                    if bucket["wins"] + bucket["losses"]
                    else None
                ),
            }
            for side, bucket in side_buckets.items()
        },
        "players": player_summaries,
        "maps": map_summaries,
        "recent_demos": sorted(recent_demos, key=lambda item: item.get("created_at") or "", reverse=True)[:10],
    }


def build_team_rounds_demo_summary(
    team: dict[str, Any],
    demos: list[dict[str, Any]],
    map_filter: Optional[str] = None,
    tag_filter: Optional[str] = None,
    player_filter: Optional[str] = None,
    limit: int = 200,
    trade_window_ticks: int = 320,
) -> dict[str, Any]:
    team_steam_ids = {
        str(player.get("steam_id"))
        for player in team.get("players", [])
        if player.get("steam_id")
    }
    rows = []
    tag_counts: dict[str, int] = {}

    for demo in demos:
        analysis = demo.get("analysis") or {}
        extracted = demo.get("extracted") or {}
        normalized_tables = extracted.get("normalized_tables") or {}
        team_scope = analysis.get("team_scope") or extracted.get("parser_metadata", {}).get("team_scope", {})
        team_names = team_scope.get("detected_team_names") or extracted.get("teams") or []
        score = analysis.get("score") or extracted.get("score") or {}
        map_name = analysis.get("map") or extracted.get("map") or "unknown"

        if map_filter and map_name != map_filter:
            continue

        players_by_steam = {
            str(player.get("steam_id")): player
            for player in analysis.get("players", [])
            if player.get("steam_id")
        }
        active_team_ids = team_steam_ids or set(players_by_steam)
        kills = sorted(normalized_tables.get("kills") or [], key=lambda item: item.get("tick") or 0)
        bomb_events = sorted(normalized_tables.get("bomb") or [], key=lambda item: item.get("tick") or 0)
        rounds = normalized_tables.get("rounds") or extracted.get("rounds") or []

        kills_by_round: dict[Any, list[dict[str, Any]]] = {}
        for kill in kills:
            kills_by_round.setdefault(kill.get("round"), []).append(kill)

        bomb_by_round: dict[Any, list[dict[str, Any]]] = {}
        for bomb_event in bomb_events:
            bomb_by_round.setdefault(bomb_event.get("round"), []).append(bomb_event)

        for round_data in rounds:
            round_number = round_data.get("round")
            round_kills = kills_by_round.get(round_number, [])
            round_bomb_events = bomb_by_round.get(round_number, [])
            tags = []
            involved_players = set()
            opening_event = None
            trade_events = []
            untraded_deaths = []
            team_result = round_data.get("team_result") or "unknown"
            team_side = round_data.get("team_side")
            opponent_side = round_data.get("opponent_side")
            winner = round_data.get("winner")

            combat_kills = [
                kill
                for kill in round_kills
                if kill.get("attacker_steamid")
                and kill.get("user_steamid")
                and str(kill.get("attacker_steamid")) != str(kill.get("user_steamid"))
            ]

            if combat_kills:
                first_kill = combat_kills[0]
                attacker_id = str(first_kill.get("attacker_steamid"))
                victim_id = str(first_kill.get("user_steamid"))
                attacker_is_team = attacker_id in active_team_ids
                victim_is_team = victim_id in active_team_ids
                if attacker_is_team and not victim_is_team:
                    tags.append("opening_kill")
                    opening_event = {
                        "type": "opening_kill",
                        "tick": first_kill.get("tick"),
                        "player": first_kill.get("attacker_name"),
                        "victim": first_kill.get("user_name"),
                        "weapon": first_kill.get("weapon"),
                    }
                    involved_players.add(first_kill.get("attacker_name"))
                elif victim_is_team and not attacker_is_team:
                    tags.append("opening_death")
                    opening_event = {
                        "type": "opening_death",
                        "tick": first_kill.get("tick"),
                        "player": first_kill.get("user_name"),
                        "attacker": first_kill.get("attacker_name"),
                        "weapon": first_kill.get("weapon"),
                    }
                    involved_players.add(first_kill.get("user_name"))

                pending_team_deaths = []
                for kill in combat_kills:
                    tick = kill.get("tick") or 0
                    attacker_id = str(kill.get("attacker_steamid"))
                    victim_id = str(kill.get("user_steamid"))
                    attacker_is_team = attacker_id in active_team_ids
                    victim_is_team = victim_id in active_team_ids

                    for pending in pending_team_deaths:
                        if pending.get("traded"):
                            continue
                        if (
                            attacker_is_team
                            and not victim_is_team
                            and victim_id == pending["enemy_attacker_id"]
                            and tick - pending["death_tick"] <= trade_window_ticks
                        ):
                            pending["traded"] = True
                            tags.extend(["trade_kill", "traded_death"])
                            trade_event = {
                                "tick": tick,
                                "time_to_trade_ticks": tick - pending["death_tick"],
                                "trader": kill.get("attacker_name"),
                                "traded_player": pending.get("team_victim_name"),
                                "enemy": kill.get("user_name"),
                            }
                            trade_events.append(trade_event)
                            involved_players.add(kill.get("attacker_name"))
                            involved_players.add(pending.get("team_victim_name"))
                            break

                    if victim_is_team and not attacker_is_team:
                        pending_team_deaths.append(
                            {
                                "team_victim_id": victim_id,
                                "team_victim_name": kill.get("user_name"),
                                "enemy_attacker_id": attacker_id,
                                "death_tick": tick,
                                "traded": False,
                            }
                        )

                for pending in pending_team_deaths:
                    if pending.get("traded"):
                        continue
                    tags.append("untraded_death")
                    untraded_deaths.append(
                        {
                            "player": pending.get("team_victim_name"),
                            "tick": pending.get("death_tick"),
                        }
                    )
                    involved_players.add(pending.get("team_victim_name"))

            bomb_summary = []
            for bomb_event in round_bomb_events:
                event_type = bomb_event.get("event_type")
                if event_type == "planted":
                    tags.append("bomb_planted")
                elif event_type == "defused":
                    tags.append("bomb_defused")
                bomb_summary.append(
                    {
                        "type": event_type,
                        "tick": bomb_event.get("tick"),
                        "site": bomb_event.get("site"),
                        "player": bomb_event.get("user_name"),
                    }
                )
                involved_players.add(bomb_event.get("user_name"))

            if "opening_kill" in tags and team_result == "loss":
                tags.append("lost_after_opening_kill")
            if "opening_death" in tags and team_result == "win":
                tags.append("won_after_opening_death")
            if "bomb_planted" in tags and team_result == "win":
                tags.append("bomb_planted_won")
            if "bomb_planted" in tags and team_result == "loss":
                tags.append("bomb_planted_lost")
            if "bomb_planted" in tags and team_side == "T" and team_result == "win":
                tags.append("postplant_won")
            if "bomb_planted" in tags and team_side == "T" and team_result == "loss":
                tags.append("postplant_lost")
            if "bomb_planted" in tags and team_side == "CT" and team_result == "win":
                tags.append("retake_won")
            if "bomb_planted" in tags and team_side == "CT" and team_result == "loss":
                tags.append("retake_lost")
            if "bomb_defused" in tags and team_side == "T":
                tags.append("bomb_defused_against")

            tags = sorted({tag for tag in tags if tag})
            involved_players = {player for player in involved_players if player}
            if tag_filter and tag_filter not in tags:
                continue
            if player_filter and normalize_nickname(player_filter) not in {
                normalize_nickname(player) for player in involved_players
            }:
                continue

            for tag in tags:
                tag_counts[tag] = tag_counts.get(tag, 0) + 1

            rows.append(
                {
                    "demo_id": demo.get("demo_id"),
                    "file_name": demo.get("file_name"),
                    "created_at": demo.get("created_at"),
                    "map": map_name,
                    "round": round_number,
                    "tick": round_data.get("tick"),
                    "winner": winner,
                    "reason": round_data.get("reason"),
                    "team_side": team_side,
                    "opponent_side": opponent_side,
                    "team_result": team_result,
                    "opening_event": opening_event,
                    "trade_events": trade_events,
                    "untraded_deaths": untraded_deaths,
                    "bomb": bomb_summary,
                    "tags": tags,
                    "involved_players": sorted(involved_players),
                }
            )

    rows.sort(key=lambda item: (item.get("created_at") or "", item.get("round") or 0), reverse=True)
    return {
        "team_id": team.get("team_id"),
        "team_name": team.get("name"),
        "rounds_returned": min(len(rows), limit),
        "rounds_matched": len(rows),
        "filters": {
            "map": map_filter,
            "tag": tag_filter,
            "player": player_filter,
            "limit": limit,
            "trade_window_ticks": trade_window_ticks,
        },
        "tag_counts": dict(sorted(tag_counts.items(), key=lambda item: item[1], reverse=True)),
        "rounds": rows[:limit],
    }


def build_team_objective_demo_summary(team: dict[str, Any], demos: list[dict[str, Any]]) -> dict[str, Any]:
    team_steam_ids = {
        str(player.get("steam_id"))
        for player in team.get("players", [])
        if player.get("steam_id")
    }
    team_names = {
        normalize_nickname(player.get("nickname") or "")
        for player in team.get("players", [])
        if player.get("nickname")
    }
    totals = {
        "bomb_plants": 0,
        "plants_as_t": 0,
        "plants_won": 0,
        "plants_lost": 0,
        "bomb_defuses": 0,
        "defuses_as_ct": 0,
        "retake_attempts": 0,
        "retake_wins": 0,
        "retake_losses": 0,
        "bomb_defused_against": 0,
    }
    map_buckets: dict[str, dict[str, Any]] = {}
    player_buckets: dict[str, dict[str, Any]] = {}
    recent_rounds = []

    for demo in demos:
        analysis = demo.get("analysis") or {}
        extracted = demo.get("extracted") or {}
        normalized_tables = extracted.get("normalized_tables") or {}
        map_name = analysis.get("map") or extracted.get("map") or "unknown"
        analysis_players = analysis.get("players") or []
        active_team_steam_ids = team_steam_ids or {
            str(player.get("steam_id"))
            for player in analysis_players
            if player.get("steam_id")
        }
        active_team_names = team_names | {
            normalize_nickname(player.get("nickname") or "")
            for player in analysis_players
            if player.get("nickname")
        }
        rounds = normalized_tables.get("rounds") or extracted.get("rounds") or []
        bomb_events = normalized_tables.get("bomb") or []

        if map_name not in map_buckets:
            map_buckets[map_name] = {
                "map": map_name,
                "bomb_plants": 0,
                "plants_won": 0,
                "plants_lost": 0,
                "retake_attempts": 0,
                "retake_wins": 0,
                "retake_losses": 0,
                "bomb_defuses": 0,
                "bomb_defused_against": 0,
            }

        bomb_by_round: dict[Any, list[dict[str, Any]]] = {}
        for bomb_event in bomb_events:
            bomb_by_round.setdefault(bomb_event.get("round"), []).append(bomb_event)

        for round_data in rounds:
            round_number = round_data.get("round")
            team_side = round_data.get("team_side")
            team_result = round_data.get("team_result") or "unknown"
            round_bomb_events = bomb_by_round.get(round_number, [])
            plant_events = [event for event in round_bomb_events if event.get("event_type") == "planted"]
            defuse_events = [event for event in round_bomb_events if event.get("event_type") == "defused"]
            if not plant_events and not defuse_events:
                continue

            tags = []
            if plant_events:
                totals["bomb_plants"] += len(plant_events)
                map_buckets[map_name]["bomb_plants"] += len(plant_events)
                if team_side == "T":
                    totals["plants_as_t"] += len(plant_events)
                    if team_result == "win":
                        totals["plants_won"] += 1
                        map_buckets[map_name]["plants_won"] += 1
                        tags.append("postplant_won")
                    elif team_result == "loss":
                        totals["plants_lost"] += 1
                        map_buckets[map_name]["plants_lost"] += 1
                        tags.append("postplant_lost")
                elif team_side == "CT":
                    totals["retake_attempts"] += 1
                    map_buckets[map_name]["retake_attempts"] += 1
                    if team_result == "win":
                        totals["retake_wins"] += 1
                        map_buckets[map_name]["retake_wins"] += 1
                        tags.append("retake_won")
                    elif team_result == "loss":
                        totals["retake_losses"] += 1
                        map_buckets[map_name]["retake_losses"] += 1
                        tags.append("retake_lost")

                for plant in plant_events:
                    user_steam_id = plant.get("user_steamid")
                    nickname = plant.get("user_name") or "unknown"
                    is_team_player = (
                        _is_team_steam_id(user_steam_id, active_team_steam_ids)
                        or normalize_nickname(nickname) in active_team_names
                    )
                    if not is_team_player:
                        continue
                    if nickname not in player_buckets:
                        player_buckets[nickname] = {
                            "nickname": nickname,
                            "bomb_plants": 0,
                            "bomb_defuses": 0,
                        }
                    player_buckets[nickname]["bomb_plants"] += 1

            if defuse_events:
                totals["bomb_defuses"] += len(defuse_events)
                map_buckets[map_name]["bomb_defuses"] += len(defuse_events)
                if team_side == "CT":
                    totals["defuses_as_ct"] += len(defuse_events)
                elif team_side == "T":
                    totals["bomb_defused_against"] += len(defuse_events)
                    map_buckets[map_name]["bomb_defused_against"] += len(defuse_events)
                    tags.append("bomb_defused_against")

                for defuse in defuse_events:
                    user_steam_id = defuse.get("user_steamid")
                    nickname = defuse.get("user_name") or "unknown"
                    is_team_player = (
                        _is_team_steam_id(user_steam_id, active_team_steam_ids)
                        or normalize_nickname(nickname) in active_team_names
                    )
                    if not is_team_player:
                        continue
                    if nickname not in player_buckets:
                        player_buckets[nickname] = {
                            "nickname": nickname,
                            "bomb_plants": 0,
                            "bomb_defuses": 0,
                        }
                    player_buckets[nickname]["bomb_defuses"] += 1

            recent_rounds.append(
                {
                    "demo_id": demo.get("demo_id"),
                    "file_name": demo.get("file_name"),
                    "created_at": demo.get("created_at"),
                    "map": map_name,
                    "round": round_number,
                    "team_side": team_side,
                    "team_result": team_result,
                    "bomb": [
                        {
                            "type": event.get("event_type"),
                            "tick": event.get("tick"),
                            "site": event.get("site"),
                            "player": event.get("user_name"),
                        }
                        for event in round_bomb_events
                    ],
                    "tags": sorted(set(tags)),
                }
            )

    postplant_total = totals["plants_won"] + totals["plants_lost"]
    retake_total = totals["retake_wins"] + totals["retake_losses"]
    maps = []
    for bucket in map_buckets.values():
        map_postplant_total = bucket["plants_won"] + bucket["plants_lost"]
        map_retake_total = bucket["retake_wins"] + bucket["retake_losses"]
        maps.append(
            {
                **bucket,
                "postplant_conversion": (
                    round((bucket["plants_won"] / map_postplant_total) * 100, 2)
                    if map_postplant_total
                    else None
                ),
                "retake_success": (
                    round((bucket["retake_wins"] / map_retake_total) * 100, 2)
                    if map_retake_total
                    else None
                ),
            }
        )

    players = sorted(
        player_buckets.values(),
        key=lambda item: (item["bomb_plants"] + item["bomb_defuses"], item["bomb_plants"]),
        reverse=True,
    )
    maps.sort(key=lambda item: item["bomb_plants"] + item["retake_attempts"], reverse=True)

    return {
        "team_id": team.get("team_id"),
        "team_name": team.get("name"),
        "demos_analyzed": len(demos),
        "team": {
            **totals,
            "postplant_conversion": (
                round((totals["plants_won"] / postplant_total) * 100, 2)
                if postplant_total
                else None
            ),
            "retake_success": (
                round((totals["retake_wins"] / retake_total) * 100, 2)
                if retake_total
                else None
            ),
        },
        "maps": maps,
        "players": players,
        "recent_rounds": sorted(
            recent_rounds,
            key=lambda item: (item.get("created_at") or "", item.get("round") or 0),
            reverse=True,
        )[:25],
    }


def _demo_validation_rollup(demos: list[dict[str, Any]]) -> dict[str, Any]:
    validations = [build_demo_validation(demo) for demo in demos]
    health_counts = {"ok": 0, "warning": 0, "error": 0}
    warning_counts: dict[str, int] = {}
    error_counts: dict[str, int] = {}

    for validation in validations:
        health = validation.get("health") or "error"
        health_counts[health] = health_counts.get(health, 0) + 1
        for warning in validation.get("warnings") or []:
            warning_counts[warning] = warning_counts.get(warning, 0) + 1
        for error in validation.get("errors") or []:
            error_counts[error] = error_counts.get(error, 0) + 1

    return {
        "demos_checked": len(validations),
        "health_counts": health_counts,
        "warnings": dict(sorted(warning_counts.items(), key=lambda item: item[1], reverse=True)),
        "errors": dict(sorted(error_counts.items(), key=lambda item: item[1], reverse=True)),
        "demos": [
            {
                "demo_id": validation.get("demo_id"),
                "status": validation.get("status"),
                "health": validation.get("health"),
                "map": validation.get("map"),
                "round_count": validation.get("round_count"),
                "warnings": validation.get("warnings") or [],
                "errors": validation.get("errors") or [],
                "matched_count": validation.get("team_scope", {}).get("matched_count"),
                "missing_players": validation.get("team_scope", {}).get("missing_players") or [],
                "side_mapping_coverage": validation.get("side_mapping", {}).get("coverage_percent"),
            }
            for validation in validations
        ],
    }


def _problem_round_score(round_data: dict[str, Any]) -> int:
    weights = {
        "postplant_lost": 5,
        "retake_lost": 5,
        "lost_after_opening_kill": 4,
        "bomb_defused_against": 4,
        "untraded_death": 3,
        "opening_death": 2,
        "bomb_planted_lost": 2,
    }
    return sum(weights.get(tag, 0) for tag in round_data.get("tags") or [])


def _recent_problem_rounds(rounds_summary: dict[str, Any], limit: int = 12) -> list[dict[str, Any]]:
    problem_tags = {
        "untraded_death",
        "lost_after_opening_kill",
        "postplant_lost",
        "retake_lost",
        "bomb_defused_against",
        "bomb_planted_lost",
        "opening_death",
    }
    problem_rounds = []

    for round_data in rounds_summary.get("rounds") or []:
        matched_tags = sorted(problem_tags.intersection(round_data.get("tags") or []))
        if not matched_tags:
            continue
        problem_rounds.append(
            {
                **round_data,
                "problem_tags": matched_tags,
                "severity": _problem_round_score(round_data),
            }
        )

    problem_rounds.sort(
        key=lambda item: (
            item.get("created_at") or "",
            item.get("severity") or 0,
            item.get("round") or 0,
        ),
        reverse=True,
    )
    return problem_rounds[:limit]


def _recommendation(
    recommendation_id: str,
    severity: str,
    category: str,
    title: str,
    detail: str,
    action: str,
    metric: dict[str, Any],
    scope: dict[str, Any],
) -> dict[str, Any]:
    return {
        "id": recommendation_id,
        "severity": severity,
        "category": category,
        "title": title,
        "detail": detail,
        "action": action,
        "metric": metric,
        "scope": scope,
    }


def _severity_rank(value: str) -> int:
    return {"critical": 4, "high": 3, "medium": 2, "low": 1}.get(value, 0)


def _build_team_recommendations_from_summaries(
    team: dict[str, Any],
    demos_count: int,
    maps_summary: dict[str, Any],
    tactics_summary: dict[str, Any],
    objective_summary: dict[str, Any],
    limit: int = 10,
) -> list[dict[str, Any]]:
    recommendations = []
    tactics_team = tactics_summary.get("team") or {}
    objective_team = objective_summary.get("team") or {}
    trade_opportunities = (tactics_team.get("traded_deaths") or 0) + (tactics_team.get("untraded_deaths") or 0)
    traded_death_rate = tactics_team.get("traded_death_rate")

    if trade_opportunities >= 3 and traded_death_rate is not None and traded_death_rate < 45:
        recommendations.append(
            _recommendation(
                "team-low-trade-rate",
                "high" if traded_death_rate < 30 else "medium",
                "trading",
                "Spacing and trading need attention",
                f"Only {traded_death_rate}% of team deaths were traded across {trade_opportunities} trade opportunities.",
                "Review lost contact rounds and assign a close trade partner for every first-contact route.",
                {
                    "name": "traded_death_rate",
                    "value": traded_death_rate,
                    "unit": "percent",
                    "sample": trade_opportunities,
                    "threshold": 45,
                },
                {"type": "team", "team_id": team.get("team_id"), "team_name": team.get("name")},
            )
        )

    postplant_attempts = (objective_team.get("plants_won") or 0) + (objective_team.get("plants_lost") or 0)
    postplant_conversion = objective_team.get("postplant_conversion")
    if postplant_attempts >= 3 and postplant_conversion is not None and postplant_conversion < 50:
        recommendations.append(
            _recommendation(
                "team-low-postplant-conversion",
                "high" if postplant_conversion < 35 else "medium",
                "objective",
                "Post-plant setups need work",
                f"The team converted {postplant_conversion}% of T-side post-plants across {postplant_attempts} planted rounds.",
                "Audit spacing after the plant: define default crossfires, smoke refreshes, and who plays first contact.",
                {
                    "name": "postplant_conversion",
                    "value": postplant_conversion,
                    "unit": "percent",
                    "sample": postplant_attempts,
                    "threshold": 50,
                },
                {"type": "team", "team_id": team.get("team_id"), "team_name": team.get("name")},
            )
        )

    retake_attempts = objective_team.get("retake_attempts") or 0
    retake_success = objective_team.get("retake_success")
    if retake_attempts >= 3 and retake_success is not None and retake_success < 40:
        recommendations.append(
            _recommendation(
                "team-low-retake-success",
                "high" if retake_success < 25 else "medium",
                "objective",
                "Retake protocols are weak",
                f"The team won {retake_success}% of CT retakes across {retake_attempts} attempts.",
                "Create two repeatable retake protocols per bombsite: flash order, defuse cover, and late flank timing.",
                {
                    "name": "retake_success",
                    "value": retake_success,
                    "unit": "percent",
                    "sample": retake_attempts,
                    "threshold": 40,
                },
                {"type": "team", "team_id": team.get("team_id"), "team_name": team.get("name")},
            )
        )

    for player in tactics_summary.get("players") or []:
        player_trade_opportunities = (player.get("traded_deaths") or 0) + (player.get("untraded_deaths") or 0)
        player_traded_rate = player.get("traded_death_rate")
        if player_trade_opportunities < 3 or (player.get("untraded_deaths") or 0) < 3:
            continue
        if player_traded_rate is not None and player_traded_rate >= 40:
            continue
        nickname = player.get("nickname") or "Unknown player"
        recommendations.append(
            _recommendation(
                f"player-isolated-deaths-{normalize_nickname(nickname)}",
                "medium",
                "player",
                f"{nickname} often dies isolated",
                f"{nickname} has {player.get('untraded_deaths') or 0} untraded deaths across {player_trade_opportunities} trade opportunities.",
                "Pair this player with a fixed trade buddy or move their default route closer to the pack.",
                {
                    "name": "untraded_deaths",
                    "value": player.get("untraded_deaths") or 0,
                    "unit": "count",
                    "sample": player_trade_opportunities,
                    "traded_death_rate": player_traded_rate,
                },
                {"type": "player", "nickname": nickname, "steam_id": player.get("steam_id")},
            )
        )

    tactics_maps = {
        row.get("map"): row
        for row in tactics_summary.get("maps") or []
        if row.get("map")
    }
    for map_row in maps_summary.get("maps") or []:
        map_name = map_row.get("map") or "unknown"
        map_demos = map_row.get("demos") or 0
        if map_demos < 3:
            recommendations.append(
                _recommendation(
                    f"map-low-sample-{map_name}",
                    "low",
                    "map_pool",
                    f"Need more data on {map_name}",
                    f"{map_name} has only {map_demos} analyzed demo(s), so veto conclusions are still fragile.",
                    "Collect at least three demos on this map before making firm veto or practice decisions.",
                    {
                        "name": "map_demos",
                        "value": map_demos,
                        "unit": "count",
                        "sample": map_demos,
                        "threshold": 3,
                    },
                    {"type": "map", "map": map_name},
                )
            )

        map_tactics = tactics_maps.get(map_name) or {}
        winrate = map_row.get("winrate")
        opening_success = map_tactics.get("opening_success")
        opening_duels = (map_tactics.get("opening_kills") or 0) + (map_tactics.get("opening_deaths") or 0)
        if (
            map_demos >= 2
            and winrate is not None
            and winrate <= 40
            and opening_success is not None
            and opening_success < 45
            and opening_duels >= 3
        ):
            recommendations.append(
                _recommendation(
                    f"map-weak-openings-{map_name}",
                    "high",
                    "map_pool",
                    f"Review or punish {map_name} in veto",
                    f"{map_name} has {winrate}% winrate and {opening_success}% opening success across {opening_duels} opening duels.",
                    "Avoid picking this map until first-contact routes are fixed, or punish it in veto against stronger opponents.",
                    {
                        "name": "map_winrate_opening_success",
                        "value": {"winrate": winrate, "opening_success": opening_success},
                        "unit": "percent",
                        "sample": opening_duels,
                        "threshold": {"winrate": 40, "opening_success": 45},
                    },
                    {"type": "map", "map": map_name},
                )
            )

    if demos_count == 0:
        recommendations.append(
            _recommendation(
                "team-no-demo-data",
                "low",
                "data_quality",
                "Upload demos to unlock coaching signals",
                "No parsed demos are available for this team yet.",
                "Upload a recent scrim or match demo, then re-open the dashboard.",
                {"name": "demos_analyzed", "value": 0, "unit": "count", "sample": 0},
                {"type": "team", "team_id": team.get("team_id"), "team_name": team.get("name")},
            )
        )

    recommendations.sort(
        key=lambda item: (
            _severity_rank(item.get("severity") or ""),
            item.get("metric", {}).get("sample") or 0,
            item.get("category") or "",
        ),
        reverse=True,
    )
    return recommendations[:limit]


def build_team_recommendations(
    team: dict[str, Any],
    demos: list[dict[str, Any]],
    trade_window_ticks: int = 320,
    limit: int = 10,
) -> dict[str, Any]:
    maps_summary = build_team_map_demo_summary(team, demos)
    tactics_summary = build_team_tactics_demo_summary(team, demos, trade_window_ticks=trade_window_ticks)
    objective_summary = build_team_objective_demo_summary(team, demos)
    recommendations = _build_team_recommendations_from_summaries(
        team,
        len(demos),
        maps_summary,
        tactics_summary,
        objective_summary,
        limit=limit,
    )
    return {
        "team_id": team.get("team_id"),
        "team_name": team.get("name"),
        "demos_analyzed": len(demos),
        "trade_window_ticks": trade_window_ticks,
        "recommendations": recommendations,
    }


def build_team_dashboard(
    team: dict[str, Any],
    demos: list[dict[str, Any]],
    trade_window_ticks: int = 320,
    problem_rounds_limit: int = 12,
) -> dict[str, Any]:
    demo_summary = build_team_demo_summary(team, demos)
    players_summary = build_team_player_demo_summary(team, demos)
    maps_summary = build_team_map_demo_summary(team, demos)
    tactics_summary = build_team_tactics_demo_summary(team, demos, trade_window_ticks=trade_window_ticks)
    objective_summary = build_team_objective_demo_summary(team, demos)
    rounds_summary = build_team_rounds_demo_summary(
        team,
        demos,
        limit=200,
        trade_window_ticks=trade_window_ticks,
    )
    top_recommendations = _build_team_recommendations_from_summaries(
        team,
        len(demos),
        maps_summary,
        tactics_summary,
        objective_summary,
        limit=10,
    )

    return {
        "team_id": team.get("team_id"),
        "team_name": team.get("name"),
        "generated_at": utc_now(),
        "parameters": {
            "trade_window_ticks": trade_window_ticks,
            "problem_rounds_limit": problem_rounds_limit,
        },
        "demo_summary": demo_summary,
        "players_summary": players_summary,
        "maps_summary": maps_summary,
        "tactics_summary": tactics_summary,
        "objective_summary": objective_summary,
        "rounds_summary": {
            "rounds_matched": rounds_summary.get("rounds_matched"),
            "tag_counts": rounds_summary.get("tag_counts") or {},
        },
        "recent_problem_rounds": _recent_problem_rounds(rounds_summary, limit=problem_rounds_limit),
        "data_quality": _demo_validation_rollup(demos),
        "top_recommendations": top_recommendations,
    }


async def save_upload(upload: UploadFile) -> tuple[Path, str]:
    DEMO_DATA_DIR.mkdir(parents=True, exist_ok=True)
    safe_name = Path(upload.filename or "uploaded-demo").name
    raw_path = DEMO_DATA_DIR / f"{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')}-{safe_name}"

    with raw_path.open("wb") as target:
        while True:
            chunk = await upload.read(1024 * 1024)
            if not chunk:
                break
            target.write(chunk)

    file_hash = await asyncio.to_thread(sha256_file, raw_path)
    final_path = raw_path.with_name(f"{file_hash[:16]}-{safe_name}")
    if final_path != raw_path:
        shutil.move(str(raw_path), str(final_path))
    return final_path, file_hash


def parse_json_file(path: Path) -> DemoExtractedData:
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    return DemoExtractedData.model_validate(payload)


def _safe_parse_event(parser: Any, event_name: str) -> Any:
    try:
        return parser.parse_event(event_name)
    except Exception:
        return None


def round_number_for_tick(rounds: list[dict[str, Any]], tick: Any) -> Optional[int]:
    tick_value = json_safe_value(tick)
    if tick_value is None:
        return None

    for round_data in rounds:
        round_tick = round_data.get("tick")
        if round_tick is not None and tick_value <= round_tick:
            return round_data.get("round")

    return rounds[-1].get("round") if rounds else None


def dataframe_records(dataframe: Any, match_start_tick: int, rounds: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if dataframe is None or dataframe.empty:
        return []

    filtered = dataframe[dataframe["tick"] >= match_start_tick] if "tick" in dataframe else dataframe
    records = []

    for raw_record in filtered.to_dict(orient="records"):
        record = json_safe_record(raw_record)
        if "tick" in record:
            record["round"] = round_number_for_tick(rounds, record["tick"])
        records.append(record)

    return records


def build_normalized_tables(
    rounds: list[dict[str, Any]],
    match_start_tick: int,
    player_death: Any,
    player_hurt: Any,
    weapon_fire: Any,
    bomb_planted: Any,
    bomb_defused: Any,
    grenade_events: dict[str, Any],
) -> dict[str, list[dict[str, Any]]]:
    bomb_records = []
    for event_type, dataframe in (("planted", bomb_planted), ("defused", bomb_defused)):
        for record in dataframe_records(dataframe, match_start_tick, rounds):
            record["event_type"] = event_type
            bomb_records.append(record)

    grenade_records = []
    for grenade_type, dataframe in grenade_events.items():
        for record in dataframe_records(dataframe, match_start_tick, rounds):
            record["grenade_type"] = grenade_type
            grenade_records.append(record)

    return {
        "rounds": [json_safe_record(round_data) for round_data in rounds],
        "kills": dataframe_records(player_death, match_start_tick, rounds),
        "damages": dataframe_records(player_hurt, match_start_tick, rounds),
        "shots": dataframe_records(weapon_fire, match_start_tick, rounds),
        "bomb": sorted(bomb_records, key=lambda item: item.get("tick") or 0),
        "grenades": sorted(grenade_records, key=lambda item: item.get("tick") or 0),
    }


def parse_dem_with_demoparser2(path: Path) -> DemoExtractedData:
    try:
        from demoparser2 import DemoParser
    except ImportError as exc:
        raise RuntimeError("demoparser2 is not installed.") from exc

    parser = DemoParser(str(path))
    header = parser.parse_header()
    round_end = _safe_parse_event(parser, "round_end")
    match_start = _safe_parse_event(parser, "round_announce_match_start")
    round_freeze_end = _safe_parse_event(parser, "round_freeze_end")
    match_start_tick = (
        int(match_start["tick"].max())
        if match_start is not None and not match_start.empty
        else 0
    )
    final_tick = int(round_end["tick"].max()) if round_end is not None and not round_end.empty else None
    final_tick = final_tick or 0

    player_info = parser.parse_player_info()
    team_rows = parser.parse_ticks(
        ["CCSTeam.m_iTeamNum", "CCSTeam.m_iScore", "CCSTeam.m_szClanTeamname"],
        ticks=[final_tick],
    )
    team_by_number = {}
    score = {}

    for _, row in team_rows.drop_duplicates(["CCSTeam.m_iTeamNum"]).iterrows():
        team_number = int(row["CCSTeam.m_iTeamNum"])
        team_name = row.get("CCSTeam.m_szClanTeamname") or f"team_{team_number}"
        team_by_number[team_number] = team_name
        score[team_name] = int(row.get("CCSTeam.m_iScore") or 0)

    player_ticks = parser.parse_ticks(
        [
            "CCSPlayerController.m_iTeamNum",
            "CCSPlayerController.CCSPlayerController_ActionTrackingServices.m_iKills",
            "CCSPlayerController.CCSPlayerController_ActionTrackingServices.m_iDeaths",
            "CCSPlayerController.CCSPlayerController_ActionTrackingServices.m_iAssists",
        ],
        ticks=[final_tick],
    )
    player_ticks_by_steamid = {
        str(row["steamid"]): row
        for _, row in player_ticks.iterrows()
        if row.get("steamid") is not None
    }

    weapon_fire = _safe_parse_event(parser, "weapon_fire")
    player_blind = _safe_parse_event(parser, "player_blind")
    player_hurt = _safe_parse_event(parser, "player_hurt")
    bomb_planted = _safe_parse_event(parser, "bomb_planted")
    bomb_defused = _safe_parse_event(parser, "bomb_defused")
    player_death = _safe_parse_event(parser, "player_death")
    grenade_events = {
        "flashbang": _safe_parse_event(parser, "flashbang_detonate"),
        "smoke": _safe_parse_event(parser, "smokegrenade_detonate"),
        "hegrenade": _safe_parse_event(parser, "hegrenade_detonate"),
        "inferno": _safe_parse_event(parser, "inferno_startburn"),
    }
    rounds = []

    if round_end is not None:
        for _, row in round_end.iterrows():
            if int(row.get("round") or 0) <= 0:
                continue
            if int(row.get("tick") or 0) < match_start_tick:
                continue
            end_tick = int(row.get("tick") or 0)
            freeze_end_tick = None
            if round_freeze_end is not None and not round_freeze_end.empty:
                eligible_freeze_ticks = round_freeze_end[
                    (round_freeze_end["tick"] >= match_start_tick)
                    & (round_freeze_end["tick"] <= end_tick)
                ]
                if not eligible_freeze_ticks.empty:
                    freeze_end_tick = int(eligible_freeze_ticks["tick"].max())

            rounds.append(
                {
                    "round": int(row.get("round") or 0),
                    "tick": end_tick,
                    "freeze_end_tick": freeze_end_tick,
                    "winner": row.get("winner"),
                    "reason": row.get("reason"),
                }
            )

    round_side_ticks = sorted({round_data["freeze_end_tick"] for round_data in rounds if round_data.get("freeze_end_tick")})
    if round_side_ticks:
        try:
            side_ticks = parser.parse_ticks(["CCSPlayerController.m_iTeamNum"], ticks=round_side_ticks)
            side_snapshots = {}
            for _, row in side_ticks.iterrows():
                tick = int(row.get("tick") or 0)
                steam_id = str(row.get("steamid"))
                side = side_from_team_number(row.get("CCSPlayerController.m_iTeamNum"))
                if steam_id and side:
                    side_snapshots.setdefault(tick, {})[steam_id] = side

            for round_data in rounds:
                freeze_end_tick = round_data.get("freeze_end_tick")
                round_data["player_sides"] = side_snapshots.get(freeze_end_tick, {})
        except Exception:
            for round_data in rounds:
                round_data["player_sides"] = {}

    players = []
    round_count = len(rounds) or 1

    for _, player_row in player_info.iterrows():
        steam_id = str(player_row.get("steamid"))
        nickname = player_row.get("name")
        tick_row = player_ticks_by_steamid.get(steam_id)
        team_number = int(tick_row.get("CCSPlayerController.m_iTeamNum")) if tick_row is not None else None
        team_name = team_by_number.get(team_number, f"team_{team_number}" if team_number else None)
        kills = int(tick_row.get("CCSPlayerController.CCSPlayerController_ActionTrackingServices.m_iKills") or 0)
        deaths = int(tick_row.get("CCSPlayerController.CCSPlayerController_ActionTrackingServices.m_iDeaths") or 0)
        assists = int(tick_row.get("CCSPlayerController.CCSPlayerController_ActionTrackingServices.m_iAssists") or 0)
        damage = 0
        enemies_flashed = 0
        headshot_percent = None

        if player_hurt is not None and not player_hurt.empty:
            official_hurts = player_hurt[player_hurt["tick"] >= match_start_tick]
            damage = int(official_hurts[official_hurts["attacker_steamid"].astype(str) == steam_id]["dmg_health"].sum())

        if player_blind is not None and not player_blind.empty:
            official_blinds = player_blind[player_blind["tick"] >= match_start_tick]
            enemies_flashed = int(official_blinds[official_blinds["attacker_steamid"].astype(str) == steam_id].shape[0])

        if player_death is not None and not player_death.empty and kills:
            official_deaths = player_death[player_death["tick"] >= match_start_tick]
            kills_by_player = official_deaths[
                (official_deaths["attacker_steamid"].astype(str) == steam_id)
                & (official_deaths["user_steamid"].astype(str) != steam_id)
            ]
            headshots = int(kills_by_player[kills_by_player["headshot"] == True].shape[0])
            headshot_percent = round((headshots / kills) * 100, 2) if kills else None

        players.append(
            DemoPlayerStats(
                nickname=nickname,
                team=team_name,
                steam_id=steam_id,
                kills=kills,
                deaths=deaths,
                assists=assists,
                adr=round(damage / round_count, 2) if damage else None,
                headshot_percent=headshot_percent,
                enemies_flashed=enemies_flashed,
            )
        )

    event_counts = {}
    for event_name, event_data in (
        ("player_death", player_death),
        ("player_hurt", player_hurt),
        ("weapon_fire", weapon_fire),
        ("player_blind", player_blind),
        ("bomb_planted", bomb_planted),
        ("bomb_defused", bomb_defused),
    ):
        if event_data is not None and "tick" in event_data:
            event_counts[event_name] = int(event_data[event_data["tick"] >= match_start_tick].shape[0])
        else:
            event_counts[event_name] = int(event_data.shape[0]) if event_data is not None else 0
    for grenade_type, event_data in grenade_events.items():
        event_name = f"{grenade_type}_detonate"
        if event_data is not None and "tick" in event_data:
            event_counts[event_name] = int(event_data[event_data["tick"] >= match_start_tick].shape[0])
        else:
            event_counts[event_name] = int(event_data.shape[0]) if event_data is not None else 0

    normalized_tables = build_normalized_tables(
        rounds,
        match_start_tick,
        player_death,
        player_hurt,
        weapon_fire,
        bomb_planted,
        bomb_defused,
        grenade_events,
    )

    return DemoExtractedData(
        match_id=header.get("demo_version_guid"),
        map=header.get("map_name"),
        teams=list(score.keys()),
        score=score,
        players=players,
        rounds=rounds,
        events=[],
        normalized_tables=normalized_tables,
        parser_metadata={
            "parser": "demoparser2",
            "server_name": header.get("server_name"),
            "client_name": header.get("client_name"),
            "patch_version": header.get("patch_version"),
            "demo_version_name": header.get("demo_version_name"),
            "demo_file_stamp": header.get("demo_file_stamp"),
            "match_start_tick": match_start_tick,
            "final_tick": final_tick,
            "event_counts": event_counts,
        },
    )


def parse_demo_with_command(path: Path, parser_command: Optional[str]) -> DemoExtractedData:
    if not parser_command:
        raise RuntimeError("No demo parser command configured.")

    output_path = path.with_suffix(path.suffix + ".parsed.json")
    command = [
        part.format(input=str(path), output=str(output_path))
        for part in parser_command.split()
    ]
    completed = subprocess.run(command, capture_output=True, text=True, timeout=180, check=False)
    if completed.returncode != 0:
        error = completed.stderr.strip() or completed.stdout.strip() or "Demo parser command failed."
        raise RuntimeError(error)
    return parse_json_file(output_path)


async def ingest_uploaded_demo(
    upload: UploadFile,
    parser_command: Optional[str] = None,
    team_id: Optional[str] = None,
) -> dict[str, Any]:
    file_path, file_hash = await save_upload(upload)
    file_name = Path(upload.filename or file_path.name).name
    existing_demo = await demo_store.get_demo_by_sha256(file_hash)
    if existing_demo is not None:
        try:
            if file_path.exists() and file_path.is_file() and str(file_path) != existing_demo.get("file_path"):
                file_path.unlink()
        except OSError:
            pass
        if team_id and existing_demo.get("status") == "parsed" and existing_demo.get("extracted"):
            attached_demo = await attach_existing_demo_to_team(existing_demo, team_id)
            return {
                **attached_demo,
                "duplicate": True,
                "duplicate_of_demo_id": existing_demo.get("demo_id"),
                "attached_to_team": True,
            }
        return {
            **existing_demo,
            "duplicate": True,
            "duplicate_of_demo_id": existing_demo.get("demo_id"),
        }

    return await parse_and_store_demo_file(
        file_path=file_path,
        file_name=file_name,
        file_hash=file_hash,
        parser_command=parser_command,
        team_id=team_id,
    )


async def attach_existing_demo_to_team(existing_demo: dict[str, Any], team_id: str) -> dict[str, Any]:
    team = await demo_store.get_team(team_id)
    if team is None:
        raise HTTPException(status_code=404, detail="Demo team not found.")

    extracted_data = DemoExtractedData.model_validate(existing_demo["extracted"])
    extracted_data, team_scope = build_team_scoped_extracted_data(extracted_data, team)
    if not extracted_data.players:
        raise HTTPException(status_code=422, detail="No requested team players were found in this demo.")

    await demo_store.update_team_player_steam_ids(
        team_id,
        [player.model_dump() for player in extracted_data.players],
        extracted_data.demo_id or existing_demo["demo_id"],
    )

    extracted = extracted_data.model_dump()
    analysis = build_demo_analysis(extracted_data)
    analysis["team_scope"] = team_scope
    return await demo_store.upsert_demo(
        demo_id=existing_demo["demo_id"],
        file_name=existing_demo.get("file_name") or existing_demo["demo_id"],
        status="parsed",
        file_path=Path(existing_demo["file_path"]) if existing_demo.get("file_path") else None,
        file_sha256=existing_demo.get("file_sha256"),
        extracted=extracted,
        analysis=analysis,
        parser_error=None,
        team_id=team_id,
    )


async def parse_and_store_demo_file(
    file_path: Path,
    file_name: str,
    file_hash: str,
    parser_command: Optional[str] = None,
    team_id: Optional[str] = None,
) -> dict[str, Any]:
    demo_id = file_hash[:24]
    suffix = file_path.suffix.lower()

    if suffix == ".json":
        extracted_data = await asyncio.to_thread(parse_json_file, file_path)
    elif suffix == ".dem":
        try:
            extracted_data = await asyncio.to_thread(parse_dem_with_demoparser2, file_path)
        except Exception as exc:
            if parser_command:
                try:
                    extracted_data = await asyncio.to_thread(parse_demo_with_command, file_path, parser_command)
                except Exception as command_exc:
                    return await demo_store.upsert_demo(
                        demo_id=demo_id,
                        file_name=file_name,
                        status="needs_parser",
                        file_path=file_path,
                        file_sha256=file_hash,
                        parser_error=f"demoparser2: {exc}; command parser: {command_exc}",
                    )
            else:
                return await demo_store.upsert_demo(
                    demo_id=demo_id,
                    file_name=file_name,
                    status="needs_parser",
                    file_path=file_path,
                    file_sha256=file_hash,
                    parser_error=str(exc),
                )
    else:
        raise HTTPException(status_code=400, detail="Upload a .dem file or extracted demo .json.")

    extracted_data.demo_id = extracted_data.demo_id or demo_id
    team_scope = None
    if team_id:
        team = await demo_store.get_team(team_id)
        if team is None:
            raise HTTPException(status_code=404, detail="Demo team not found.")
        extracted_data, team_scope = build_team_scoped_extracted_data(extracted_data, team)
        if not extracted_data.players:
            raise HTTPException(status_code=422, detail="No requested team players were found in this demo.")
        await demo_store.update_team_player_steam_ids(
            team_id,
            [player.model_dump() for player in extracted_data.players],
            extracted_data.demo_id,
        )

    extracted = extracted_data.model_dump()
    analysis = build_demo_analysis(extracted_data)
    if team_scope:
        analysis["team_scope"] = team_scope
    return await demo_store.upsert_demo(
        demo_id=extracted_data.demo_id,
        file_name=file_name,
        status="parsed",
        file_path=file_path,
        file_sha256=file_hash,
        extracted=extracted,
        analysis=analysis,
        team_id=team_id,
    )
