"""Daily counts add up over processes and restarts, and never say who."""

import asyncio
import json
from datetime import date, timedelta

import pytest

from src.core.auth import attempt_counts
from src.core.auth.attempt_counts import KEEP_DAYS, AttemptCounts
from src.core.services.auth_service import _signup_day

pytestmark = pytest.mark.unit

TODAY = date(2027, 3, 31)


class Bucket:
    """An object store that can be slow, or down."""

    def __init__(self):
        self.objects, self.down, self.writes = {}, False, 0

    async def put_object(self, key, data, content_type):
        await asyncio.sleep(0)
        if self.down:
            raise OSError("storage is down")
        self.writes += 1
        self.objects[key] = data

    async def get_object(self, key):
        await asyncio.sleep(0)
        return self.objects[key]

    async def delete_object(self, key):
        del self.objects[key]

    async def list_objects(self, prefix):
        for key in list(self.objects):
            if key.startswith(prefix):
                yield {"key": key}


@pytest.fixture
def bucket():
    return Bucket()


@pytest.fixture(autouse=True)
def today(monkeypatch):
    def set_to(day):
        monkeypatch.setattr(attempt_counts, "_today", lambda: day)

    set_to(TODAY)
    return set_to


@pytest.mark.asyncio
async def test_two_processes_and_a_restart_add_up(bucket):
    first, second = AttemptCounts(), AttemptCounts()
    first.add("sign_up", "succeeded")
    second.add("sign_up", "succeeded")
    second.add("sign_up", "refused", "username_taken")
    await asyncio.gather(first.save(bucket), second.save(bucket))

    counts = (await AttemptCounts().read(bucket))[TODAY.isoformat()]
    assert counts == {"sign_up/succeeded": 2, "sign_up/refused/username_taken": 1}


@pytest.mark.asyncio
async def test_a_process_does_not_count_its_own_twice(bucket):
    counts = AttemptCounts()
    counts.add("sign_in", "succeeded")
    await counts.save(bucket)
    counts.add("sign_in", "succeeded")
    assert (await counts.read(bucket))[TODAY.isoformat()] == {"sign_in/succeeded": 2}


@pytest.mark.asyncio
async def test_what_is_added_during_a_save_is_saved_too(bucket):
    counts = AttemptCounts()
    counts.add("sign_in", "succeeded")
    saving = asyncio.create_task(counts.save(bucket))
    await asyncio.sleep(0)
    counts.add("sign_in", "succeeded")
    await counts.save(bucket)
    await saving

    (stored,) = bucket.objects.values()
    assert json.loads(stored) == {"sign_in/succeeded": 2}


@pytest.mark.asyncio
async def test_counts_wait_out_a_storage_outage(bucket):
    counts = AttemptCounts()
    counts.add("sign_up", "failed", "server_fault")
    bucket.down = True
    with pytest.raises(OSError):
        await counts.save(bucket)
    bucket.down = False
    await counts.save(bucket)
    assert (await AttemptCounts().read(bucket))[TODAY.isoformat()] == {
        "sign_up/failed/server_fault": 1
    }


@pytest.mark.asyncio
async def test_saving_with_nothing_new_writes_nothing(bucket):
    counts = AttemptCounts()
    counts.add("sign_in", "succeeded")
    await counts.save(bucket)
    await counts.save(bucket)
    assert bucket.writes == 1


@pytest.mark.asyncio
async def test_thirty_days_are_kept_and_older_ones_deleted(bucket, today):
    long_running = AttemptCounts()
    for days_ago in (KEEP_DAYS, KEEP_DAYS - 1, 0):
        today(TODAY - timedelta(days=days_ago))
        long_running.add("sign_in", "succeeded")
        await long_running.save(bucket)

    kept = {(TODAY - timedelta(days=KEEP_DAYS - 1)).isoformat(), TODAY.isoformat()}
    assert {key.split("/")[-2] for key in bucket.objects} == kept
    assert set(await long_running.read(bucket)) == kept
    assert set(await AttemptCounts().read(bucket)) == kept


@pytest.mark.asyncio
async def test_old_days_are_left_out_before_they_are_deleted(bucket, today):
    today(TODAY - timedelta(days=KEEP_DAYS))
    counts = AttemptCounts()
    counts.add("sign_in", "succeeded")
    await counts.save(bucket)
    today(TODAY)
    assert await counts.read(bucket) == {}
    assert await AttemptCounts().read(bucket) == {}


@pytest.mark.parametrize(
    "counts, nobody_joined, server_fault",
    [
        ({"sign_up/refused/username_taken": 2}, True, False),
        ({"sign_up/failed/server_fault": 1}, True, True),
        ({"sign_up/refused/username_taken": 2, "sign_up/succeeded": 1}, False, False),
        # Looking at the form is not trying, and neither is signing in.
        ({"sign_up/opened": 9}, False, False),
        ({"sign_in/refused/wrong_credentials": 3}, False, False),
        ({"recovery/failed/server_fault": 1, "sign_up/succeeded": 1}, False, True),
    ],
)
def test_the_days_worth_a_look(counts, nobody_joined, server_fault):
    day = _signup_day("2027-03-31", counts)
    assert (day["nobody_joined"], day["server_fault"]) == (nobody_joined, server_fault)


def test_reasons_are_part_of_the_total():
    day = _signup_day(
        "2027-03-31",
        {"sign_up/refused/username_taken": 2, "sign_up/refused/invite_expired": 1},
    )
    assert day["sign_up"] == {
        "refused": 3,
        "reasons": {"username_taken": 2, "invite_expired": 1},
    }
