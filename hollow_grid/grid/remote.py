"""HTTP JSON-RPC client for the shared Grid Hub (mirrors hollow-grid-go remote.go)."""

from __future__ import annotations

import asyncio
import json
import urllib.error
import urllib.request
from typing import Any

from hollow_grid import __version__
from hollow_grid.grid.local_hub import (
    Cast,
    CharSheet,
    Fallen,
    LedgerKind,
    Presence,
    PruneResult,
    Rescued,
    Trace,
    WorldInfo,
)

_RPC_TIMEOUT_SEC = 2
USER_AGENT = "hollow-grid-py/" + __version__


class GridHubError(Exception):
    """Grid Hub RPC failed; federation must never block play."""


class RemoteHub:
    """Calls a Grid Hub over HTTP JSON-RPC (POST /rpc)."""

    def __init__(
        self,
        hub_url: str,
        token: str = "",
        world_name: str = "",
        world_url: str = "",
        world_key: str = "",
    ) -> None:
        self.hub_url = hub_url.strip().rstrip("/")
        self.token = token.strip()
        self.world_name = world_name.strip()
        self.world_url = world_url
        self.world_key = world_key.strip()

    def remote(self) -> bool:
        return True

    def _set_world_headers(self, req: urllib.request.Request, world: str) -> None:
        if world:
            req.add_header("X-Grid-World", world)
        if self.world_key:
            req.add_header("X-Grid-World-Key", self.world_key)

    async def _call(
        self, method: str, params: list[Any], *, auth_world: str = ""
    ) -> Any:
        return await asyncio.to_thread(self._http_call, method, params, auth_world)

    def _http_call(self, method: str, params: list[Any], auth_world: str) -> Any:
        body = json.dumps({"method": method, "params": params}).encode("utf-8")
        req = urllib.request.Request(
            self.hub_url,
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "User-Agent": USER_AGENT,
            },
        )
        if self.token:
            req.add_header("Authorization", "Bearer " + self.token)
        self._set_world_headers(req, auth_world)
        try:
            with urllib.request.urlopen(req, timeout=_RPC_TIMEOUT_SEC) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise GridHubError(f"grid rpc {method}: {exc.code} {detail}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise GridHubError(f"grid rpc {method}: {exc}") from exc

        try:
            wrap = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise GridHubError(f"grid rpc {method}: invalid json") from exc
        if not isinstance(wrap, dict):
            raise GridHubError(f"grid rpc {method}: invalid response")
        if not wrap.get("ok"):
            err = str(wrap.get("error") or "rpc failed")
            raise GridHubError(f"grid rpc {method}: {err}")

        return wrap.get("result")

    async def ping(self) -> None:
        await self.tide()

    async def record(self, world: str, node: str, kind: str, text: str, at: int = 0) -> None:
        await self._call("record", [world, node, kind, text, at], auth_world=world)

    async def recent_across(self, world: str, limit: int) -> list[Trace]:
        raw = await self._call("recentAcross", [world, limit])
        if not isinstance(raw, list):
            return []
        return [_trace_row(row) for row in raw if isinstance(row, dict)]

    async def tide(self) -> int:
        value = await self._call("tide", [])
        return int(value) if value is not None else 0

    async def shift_tide(self, delta: int) -> int:
        value = await self._call("shiftTide", [delta], auth_world=self.world_name)
        return int(value) if value is not None else 0

    async def load_character(self, name: str) -> tuple[CharSheet, bool]:
        raw = await self._call(
            "loadCharacter",
            [name, self.world_name],
            auth_world=self.world_name,
        )
        if not isinstance(raw, dict):
            return CharSheet(), False
        sheet = _char_sheet_row(raw)
        found = (
            sheet.race != ""
            or sheet.level > 1
            or sheet.xp > 0
            or sheet.faction not in {"", "none"}
            or sheet.morality != 0
        )
        return sheet, found

    async def commit_character(self, name: str, sheet: CharSheet) -> None:
        await self._call(
            "commitCharacter",
            [name, self.world_name, _sheet_row(sheet)],
            auth_world=self.world_name,
        )

    async def claim_character_lease(self, name: str) -> None:
        await self._call(
            "claimCharacterLease",
            [name, self.world_name],
            auth_world=self.world_name,
        )

    async def register(self, world: str, url: str) -> None:
        await self._call("register", [world, url], auth_world=world)

    async def list_worlds(self) -> list[WorldInfo]:
        raw = await self._call("listWorlds", [])
        if not isinstance(raw, list):
            return []
        return [_world_row(row) for row in raw if isinstance(row, dict)]

    async def grid_cast(self, world: str, sender: str, text: str) -> None:
        await self._call("gridcast", [world, sender, text], auth_world=world)

    async def casts_since(self, since_id: int, limit: int) -> list[Cast]:
        raw = await self._call("castsSince", [since_id, limit])
        if not isinstance(raw, list):
            return []
        return [_cast_row(row) for row in raw if isinstance(row, dict)]

    async def ledger_stats(self) -> list[LedgerKind]:
        raw = await self._call("ledgerStats", [])
        if not isinstance(raw, list):
            return []
        return [
            LedgerKind(kind=str(row.get("kind", "")), count=int(row.get("count", 0)))
            for row in raw
            if isinstance(row, dict)
        ]

    async def prune_ledger_kinds(self, kinds: list[str]) -> PruneResult:
        raw = await self._call("pruneLedgerKinds", [kinds], auth_world=self.world_name)
        if isinstance(raw, dict):
            return PruneResult(removed=int(raw.get("removed", 0)))
        return PruneResult()

    async def report_presence(self, world: str, entries: list[dict[str, str]], at: int) -> None:
        await self._call("reportPresence", [world, entries, at], auth_world=world)

    async def presence(self, max_age_ms: int) -> list[Presence]:
        raw = await self._call("presence", [max_age_ms])
        if not isinstance(raw, list):
            return []
        return [_presence_row(row) for row in raw if isinstance(row, dict)]

    async def record_rescued(self, world: str, name: str, saved_by: str, at: int = 0) -> None:
        await self._call("recordRescued", [world, name, saved_by, at], auth_world=world)

    async def recent_rescued(self, limit: int) -> list[Rescued]:
        raw = await self._call("recentRescued", [limit])
        if not isinstance(raw, list):
            return []
        return [_rescued_row(row) for row in raw if isinstance(row, dict)]

    async def record_fallen(self, world: str, name: str, room: str, at: int = 0) -> None:
        await self._call("recordFallen", [world, name, room, at], auth_world=world)

    async def recent_fallen(self, limit: int) -> list[Fallen]:
        raw = await self._call("recentFallen", [limit])
        if not isinstance(raw, list):
            return []
        return [_fallen_row(row) for row in raw if isinstance(row, dict)]

    # Local-only helpers: remote worlds keep node memory on the world server.
    def record_local(self, node: str, kind: str, text: str) -> None:
        _ = (node, kind, text)

    def local_traces(self, node: str, limit: int) -> list:
        _ = (node, limit)
        return []

    def all_traces(self, limit: int) -> list[Trace]:
        _ = limit
        return []


def _trace_row(row: dict[str, Any]) -> Trace:
    return Trace(
        world=str(row.get("world", "")),
        node=str(row.get("node", "")),
        kind=str(row.get("kind", "")),
        text=str(row.get("text", "")),
        at=int(row.get("at", 0)),
    )


def _char_sheet_row(row: dict[str, Any]) -> CharSheet:
    return CharSheet(
        level=int(row.get("level", 1)),
        xp=int(row.get("xp", 0)),
        gold=int(row.get("gold", 0)),
        faction=str(row.get("faction", "")),
        morality=int(row.get("morality", 0)),
        title=str(row.get("title", "")),
        race=str(row.get("race", "")),
        ashsworn=bool(row.get("ashsworn", False)),
    )


def _sheet_row(sheet: CharSheet) -> dict[str, Any]:
    return {
        "level": sheet.level,
        "xp": sheet.xp,
        "gold": sheet.gold,
        "faction": sheet.faction,
        "morality": sheet.morality,
        "title": sheet.title,
        "race": sheet.race,
        "ashsworn": sheet.ashsworn,
    }


def _world_row(row: dict[str, Any]) -> WorldInfo:
    return WorldInfo(
        id=str(row.get("id", "")),
        url=str(row.get("url", "")),
        last_seen=int(row.get("last_seen", row.get("lastSeen", 0))),
    )


def _cast_row(row: dict[str, Any]) -> Cast:
    return Cast(
        id=int(row.get("id", 0)),
        world=str(row.get("world", "")),
        sender=str(row.get("sender", "")),
        text=str(row.get("text", "")),
    )


def _presence_row(row: dict[str, Any]) -> Presence:
    return Presence(
        world=str(row.get("world", "")),
        name=str(row.get("name", "")),
        regard=str(row.get("regard", "")),
        title=str(row.get("title", "")),
        at=int(row.get("at", 0)),
    )


def _rescued_row(row: dict[str, Any]) -> Rescued:
    return Rescued(
        world=str(row.get("world", "")),
        name=str(row.get("name", "")),
        saved_by=str(row.get("savedBy", row.get("saved_by", ""))),
        at=int(row.get("at", 0)),
    )


def _fallen_row(row: dict[str, Any]) -> Fallen:
    return Fallen(
        world=str(row.get("world", "")),
        name=str(row.get("name", "")),
        room=str(row.get("room", "")),
        at=int(row.get("at", 0)),
    )
