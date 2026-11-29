"""JSONL recording of THX-02 exchanges and the replay source (spec 7.4)."""

import asyncio
import hashlib
import json
from pathlib import Path

import pytest

from airc.decision.recorder import Recorder, ReplaySource, payload_sha256
from airc.decision.thx02 import build_request, encode_body
from tests.unit.decision.conftest import PNG, answer


def test_payload_hash_is_sha256_of_the_bytes_sent():
    body = build_request(PNG, "box", 0.9)
    assert payload_sha256(body) == hashlib.sha256(encode_body(body)).hexdigest()


def test_record_writes_one_json_line_per_exchange_without_image_bytes(tmp_path: Path):
    path = tmp_path / "rec" / "run.jsonl"
    body = build_request(PNG, "box", 0.9)

    async def scenario():
        rec = Recorder(path, run_id="run-1", seed=42)
        await rec.record(3, body, response=answer(), latency_ms=512.5, model="thx-02")
        await rec.record(4, body, error="deadline", latency_ms=2500.0, model="thx-02")

    asyncio.run(scenario())
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    first = json.loads(lines[0])
    assert first["run_id"] == "run-1"
    assert first["seed"] == 42
    assert first["part_id"] == 3
    assert first["model"] == "thx-02"
    assert first["response_model"] == "THX-02"
    assert first["latency_ms"] == 512.5
    assert first["payload_sha256"] == payload_sha256(body)
    assert first["timestamp"].endswith("Z")
    assert first["response"] == answer()
    assert first["error"] is None
    image_ref = first["request"]["images"][0]
    assert image_ref == "sha256:" + hashlib.sha256(PNG).hexdigest()
    assert first["request"]["questions"] == body["questions"]
    second = json.loads(lines[1])
    assert second["error"] == "deadline"
    assert second["response"] is None


def test_replay_round_trip_by_payload_hash_then_part_id(tmp_path: Path):
    path = tmp_path / "run.jsonl"
    body_a = build_request(PNG, "box", 0.9)
    body_b = build_request(PNG + b"b", "can", 0.7)

    async def scenario():
        rec = Recorder(path, run_id="r", seed=1)
        await rec.record(1, body_a, response=answer("scrap", 0.8), latency_ms=10.0)
        await rec.record(2, body_b, error="rate_limited", latency_ms=5.0)

    asyncio.run(scenario())
    replay = ReplaySource.load(path)
    assert len(replay) == 2
    hit = replay.lookup(payload_sha256(body_a), part_id=99)
    assert hit is not None
    assert hit.response == answer("scrap", 0.8)
    assert hit.part_id == 1
    by_part = replay.lookup("0" * 64, part_id=2)
    assert by_part is not None
    assert by_part.error == "rate_limited"
    assert replay.lookup("0" * 64, part_id=7) is None


def test_triage_records_are_kept_apart_from_parts(tmp_path: Path):
    path = tmp_path / "run.jsonl"
    part = build_request(PNG, "box", 0.9)
    triage_a = {"model": "thx-02", "state": "a", "questions": {}}
    triage_b = {"model": "thx-02", "state": "b", "questions": {}}

    async def scenario():
        rec = Recorder(path, run_id="r")
        await rec.record(1, part, response=answer(), latency_ms=1.0)
        await rec.record(1, triage_a, response={"n": 1}, latency_ms=1.0, kind="triage")
        await rec.record(1, triage_b, response={"n": 2}, latency_ms=1.0, kind="triage")

    asyncio.run(scenario())
    src = ReplaySource.load(path)
    hit = src.lookup(payload_sha256(triage_b), 1)
    assert hit is not None
    assert hit.kind == "part"  # a part replay never answers from a triage record
    assert hit.response == answer()
    by_hash = src.lookup_triage(payload_sha256(triage_a), 1)
    assert by_hash is not None
    assert by_hash.response == {"n": 1}
    by_alarm = src.lookup_triage("0" * 64, 1)  # the alarm's last record
    assert by_alarm is not None
    assert by_alarm.response == {"n": 2}
    assert src.lookup_triage(payload_sha256(part), 2) is None


def test_triage_replay_by_alarm_answers_the_episodes_in_order(tmp_path: Path):
    path = tmp_path / "run.jsonl"
    first = {"model": "thx-02", "events": ["+0.00 s alarm EStop"], "questions": {}}
    second = {"model": "thx-02", "events": ["+0.01 s alarm EStop"], "questions": {}}

    async def scenario():
        rec = Recorder(path, run_id="r")
        await rec.record(1, first, response={"n": 1}, latency_ms=1.0, kind="triage")
        await rec.record(1, second, response={"n": 2}, latency_ms=1.0, kind="triage")

    asyncio.run(scenario())
    src = ReplaySource.load(path)  # a re-run: event times differ, no request hash matches
    answers = [src.lookup_triage("0" * 64, 1) for _ in range(3)]
    assert [None if a is None else a.response for a in answers] == [{"n": 1}, {"n": 2}, None]
    again = ReplaySource.load(path)  # an exact hash takes its record out of the alarm's order
    hit = again.lookup_triage(payload_sha256(first), 1)
    assert hit is not None
    assert hit.response == {"n": 1}
    nxt = again.lookup_triage("0" * 64, 1)
    assert nxt is not None
    assert nxt.response == {"n": 2}


def test_records_without_kind_load_as_parts(tmp_path: Path):
    path = tmp_path / "old.jsonl"

    async def scenario():
        await Recorder(path, run_id="r").record(5, {"x": 1}, response={}, latency_ms=1.0)

    asyncio.run(scenario())
    line = json.loads(path.read_text(encoding="utf-8"))
    del line["kind"]  # a recording made before alarm triage existed
    path.write_text(json.dumps(line) + "\n", encoding="utf-8")
    hit = ReplaySource.load(path).lookup("0" * 64, 5)
    assert hit is not None
    assert hit.kind == "part"


def test_replay_rejects_a_broken_line(tmp_path: Path):
    path = tmp_path / "bad.jsonl"
    path.write_text('{"part_id": 1}\nnot json\n', encoding="utf-8")
    with pytest.raises(ValueError, match=r"bad\.jsonl:1"):
        ReplaySource.load(path)
