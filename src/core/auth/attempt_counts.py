"""How many people tried to join, sign in or recover each day, and how it went.

Numbers only: nothing here can say who. Each server process keeps one object a
day and only ever writes its own, so processes cannot overwrite each other's
counts. A day's numbers are the sum of its objects.
"""

from __future__ import annotations

import asyncio
import json
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional
from uuid import uuid4

from ..storage.constants import ATTEMPT_COUNTS_PREFIX

KEEP_DAYS = 30
_READS_AT_ONCE = 16


def _today() -> date:
    return datetime.now(timezone.utc).date()


def _oldest_kept() -> str:
    return (_today() - timedelta(days=KEEP_DAYS - 1)).isoformat()


def _day_of(key: str) -> str:
    return key.split("/")[-2]


async def _stored_keys(manager: Any) -> list[str]:
    prefix = f"{ATTEMPT_COUNTS_PREFIX}/"
    return [obj["key"] async for obj in manager.list_objects(prefix=prefix)]


class AttemptCounts:
    """This process's counts, and how to add them to everyone else's.

    A count is named ``action/outcome`` or ``action/outcome/reason``.
    """

    def __init__(self) -> None:
        self._days: defaultdict[str, Counter[str]] = defaultdict(Counter)
        self._unsaved: set[str] = set()
        self._saving = False
        self._pruned_on: Optional[date] = None
        self._process: Optional[str] = None

    def add(self, action: str, outcome: str, reason: Optional[str] = None) -> None:
        day = _today().isoformat()
        self._days[day]["/".join(filter(None, (action, outcome, reason)))] += 1
        self._unsaved.add(day)

    def _key(self, day: str) -> str:
        # Not named before it is needed: the server loads the app once and then
        # forks, and two processes with one name would overwrite each other.
        self._process = self._process or uuid4().hex
        return f"{ATTEMPT_COUNTS_PREFIX}/{day}/{self._process}.json"

    async def save(self, manager: Any) -> None:
        """Write what has changed. What cannot be written waits for next time."""
        if self._saving:
            return  # The save in progress picks up what was just added.
        self._saving = True
        try:
            while self._unsaved:
                day = self._unsaved.pop()
                try:
                    await manager.put_object(
                        key=self._key(day),
                        data=json.dumps(self._days[day]).encode("utf-8"),
                        content_type="application/json",
                    )
                except BaseException:
                    self._unsaved.add(day)
                    raise
            await self._prune(manager)
        finally:
            self._saving = False

    async def _prune(self, manager: Any) -> None:
        """Delete days that are no longer kept, once a day."""
        if self._pruned_on == _today():
            return
        oldest = _oldest_kept()
        for day in [day for day in self._days if day < oldest]:
            del self._days[day]
        for key in await _stored_keys(manager):
            if _day_of(key) < oldest:
                await manager.delete_object(key)
        self._pruned_on = _today()

    async def read(self, manager: Any) -> dict[str, Counter[str]]:
        """Every kept day anything happened on, over all processes."""
        oldest = _oldest_kept()
        days: defaultdict[str, Counter[str]] = defaultdict(Counter)
        for day, counts in self._days.items():
            if day >= oldest:
                days[day].update(counts)
        # This process's own objects can be behind what it has in memory.
        mine = {self._key(day) for day in self._days}
        limit = asyncio.Semaphore(_READS_AT_ONCE)

        async def add_stored(key: str) -> None:
            async with limit:
                stored = await manager.get_object(key)
            days[_day_of(key)].update(json.loads(stored))

        keys = await _stored_keys(manager)
        await asyncio.gather(
            *(add_stored(k) for k in keys if k not in mine and _day_of(k) >= oldest)
        )
        return dict(days)
