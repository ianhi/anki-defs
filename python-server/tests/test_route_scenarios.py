"""Run every route scenario in ``shared/conformance/routes/`` against the real Bottle app.

Format and rules: ``shared/DOCS/conformance.md`` ("Route scenarios"). Only I/O is faked
(``scenario_fakes``): the Anki collection and the gateway's provider seam. The app, engine,
gateway, breaker, usage recording and prompt building are the production code.
"""

from __future__ import annotations

import base64
import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from webtest import TestApp

from anki_defs.services import ai_circuit, gateway, session, tts, tts_providers
from anki_defs.services.anki_engine import AnkiEngine
from anki_defs.services.settings import get_settings, save_settings
from anki_defs.services.web_app import build_app

from .conformance.runner import FIXTURES_DIR, json_equal
from .scenario_fakes import FakeTransport, ScriptedProvider, ScriptedSpeech, trip_breaker

ROUTES_DIR = FIXTURES_DIR / "routes"

Json = Any


class ScenarioFormatError(ValueError):
    """A scenario file does not follow the format."""


# --- Format ---------------------------------------------------------------------------------


def _keys(obj: Json, required: set[str], optional: set[str], where: str) -> dict[str, Json]:
    if not isinstance(obj, dict):
        raise ScenarioFormatError(f"{where}: must be an object")
    unknown = set(obj) - required - optional
    if unknown:
        raise ScenarioFormatError(f"{where}: unknown keys {sorted(unknown)}")
    missing = required - set(obj)
    if missing:
        raise ScenarioFormatError(f"{where}: missing keys {sorted(missing)}")
    return obj


def _check_matchers(value: Json, where: str) -> None:
    """Every ``$`` object inside an expected value is a known matcher."""
    if isinstance(value, list):
        for i, item in enumerate(value):
            _check_matchers(item, f"{where}[{i}]")
    elif isinstance(value, dict):
        dollar = [k for k in value if k.startswith("$")]
        if dollar:
            if set(value) == {"$any"} and value["$any"] in ("string", "number", "id"):
                return
            if value == {"$ignore": True}:
                return
            raise ScenarioFormatError(f"{where}: not a matcher: {value}")
        for key, item in value.items():
            _check_matchers(item, f"{where}.{key}")


def _check_prompt_field(value: Json, where: str) -> None:
    if isinstance(value, str):
        return
    _keys(value, {"$fixture"}, {"$path"}, where)
    _fixture_text(value)  # fails now, not mid-run, when the reference is wrong


def load_scenario(path: Path) -> dict[str, Json]:
    where = path.name
    s = _keys(
        json.loads(path.read_text(encoding="utf-8")),
        {"name", "description", "steps"},
        {
            "settings",
            "anki",
            "ai",
            "tts",
            "breaker",
            "expectAiRequests",
            "expectTtsRequests",
            "expectUsage",
            "comment",
        },
        where,
    )
    if s["name"] != path.stem:
        raise ScenarioFormatError(f"{where}: name must equal the file name {path.stem!r}")
    if not s["steps"]:
        raise ScenarioFormatError(f"{where}: needs at least one step")
    _keys(s.get("anki", {}), set(), {"decks", "models", "notes"}, f"{where}.anki")
    for i, m in enumerate(s.get("anki", {}).get("models", [])):
        _keys(m, {"name", "fields", "templates"}, {"css", "isCloze"}, f"{where}.anki.models[{i}]")
        for t in m["templates"]:
            _keys(t, {"name", "front", "back"}, set(), f"{where}.anki.models[{i}].templates")
    for i, n in enumerate(s.get("anki", {}).get("notes", [])):
        _keys(
            n,
            {"noteId", "deck", "model", "fields"},
            {"tags", "studied"},
            f"{where}.anki.notes[{i}]",
        )
    for i, reply in enumerate(s.get("ai", [])):
        if isinstance(reply, dict) and "error" in reply:
            _keys(reply, {"error"}, set(), f"{where}.ai[{i}]")
            if reply["error"] != "http_500":
                raise ScenarioFormatError(f"{where}.ai[{i}]: unknown error {reply['error']!r}")
        else:
            _keys(reply, {"text", "usage"}, set(), f"{where}.ai[{i}]")
    for i, reply in enumerate(s.get("tts", [])):
        if isinstance(reply, dict) and "error" in reply:
            _keys(reply, {"error"}, set(), f"{where}.tts[{i}]")
            if reply["error"] != "http_500":
                raise ScenarioFormatError(f"{where}.tts[{i}]: unknown error {reply['error']!r}")
        else:
            _keys(reply, {"audioBase64"}, set(), f"{where}.tts[{i}]")
    for i, req in enumerate(s.get("expectTtsRequests", [])):
        at = f"{where}.expectTtsRequests[{i}]"
        _keys(req, {"provider", "text", "locale", "voice"}, set(), at)
    if "breaker" in s:
        _keys(s["breaker"], {"trip"}, {"meter"}, f"{where}.breaker")
        if s["breaker"]["trip"] != "short":
            raise ScenarioFormatError(f"{where}.breaker.trip: only 'short' is supported")
        if s["breaker"].get("meter", "ai") not in ("ai", "tts"):
            raise ScenarioFormatError(f"{where}.breaker.meter: 'ai' or 'tts'")
    for i, step in enumerate(s["steps"]):
        _check_step(step, f"{where}.steps[{i}]")
    for i, req in enumerate(s.get("expectAiRequests", [])):
        at = f"{where}.expectAiRequests[{i}]"
        _keys(req, {"purpose", "capability", "system", "user"}, set(), at)
        _check_prompt_field(req["system"], f"{at}.system")
        _check_prompt_field(req["user"], f"{at}.user")
    for i, row in enumerate(s.get("expectUsage", [])):
        _keys(row, set(_USAGE_COLUMNS), set(), f"{where}.expectUsage[{i}]")
        _check_matchers(row, f"{where}.expectUsage[{i}]")
    return s


def _check_step(step: Json, where: str) -> None:
    _keys(step, {"name", "request", "expect"}, {"capture"}, where)
    for var, path in step.get("capture", {}).items():
        if not isinstance(path, str) or not path:
            raise ScenarioFormatError(f"{where}.capture.{var}: a dotted path into the JSON body")
    request = _keys(step["request"], {"method", "path"}, {"json", "multipart"}, f"{where}.request")
    if request["method"] not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        raise ScenarioFormatError(f"{where}.request.method: {request['method']!r}")
    if "json" in request and "multipart" in request:
        raise ScenarioFormatError(f"{where}.request: json and multipart are exclusive")
    if "multipart" in request:
        mp = _keys(request["multipart"], set(), {"fields", "files"}, f"{where}.request.multipart")
        for f in mp.get("files", []):
            _keys(f, {"field", "filename", "contentBase64"}, set(), f"{where}.request.multipart")
    expect = _keys(
        step["expect"],
        {"status"},
        {"body", "bodySubset", "bodyAbsent", "events", "contentType", "bodyBase64"},
        f"{where}.expect",
    )
    shapes = [k for k in ("body", "bodySubset", "events", "bodyBase64") if k in expect]
    if len(shapes) != 1:
        raise ScenarioFormatError(
            f"{where}.expect: exactly one of body/bodySubset/events/bodyBase64"
        )
    if ("contentType" in expect) != ("bodyBase64" in expect):
        raise ScenarioFormatError(f"{where}.expect: contentType and bodyBase64 go together")
    if "bodyAbsent" in expect and not ({"body", "bodySubset"} & set(expect)):
        raise ScenarioFormatError(f"{where}.expect: bodyAbsent needs a JSON body")
    for event in expect.get("events", []):
        _keys(event, {"type", "data"}, set(), f"{where}.expect.events")
    for key in ("body", "bodySubset", "events"):
        if key in expect:
            _check_matchers(expect[key], f"{where}.expect.{key}")


def scenario_paths() -> list[Path]:
    return sorted(ROUTES_DIR.glob("*.json"))


# --- Matching -------------------------------------------------------------------------------


def _any_matches(kind: str, actual: Json) -> bool:
    if kind == "string":
        return isinstance(actual, str)
    if kind == "number":
        return isinstance(actual, (int, float)) and not isinstance(actual, bool)
    # id: a non-negative integer (Anki note id) or a non-empty string (generated id)
    if isinstance(actual, bool):
        return False
    return (isinstance(actual, int) and actual >= 0) or (isinstance(actual, str) and actual != "")


def match(expected: Json, actual: Json, where: str, *, subset: bool = False) -> list[str]:
    """Differences between an expected value (with matchers) and an actual parsed JSON value.

    Objects compare by key set (``subset``: expected keys only), lists by position and
    length, scalars like conformance fixtures (``1`` equals ``1.0``, ``true`` is not ``1``).
    """
    if isinstance(expected, dict) and "$ignore" in expected:
        return []
    if isinstance(expected, dict) and "$any" in expected:
        if _any_matches(expected["$any"], actual):
            return []
        return [f"{where}: expected {expected['$any']}, got {actual!r}"]
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return [f"{where}: expected an object, got {actual!r}"]
        diffs: list[str] = []
        extra = set(actual) - set(expected)
        if extra and not subset:
            diffs.append(f"{where}: unexpected keys {sorted(extra)}")
        for key, value in expected.items():
            if key not in actual:
                diffs.append(f"{where}.{key}: missing")
            else:
                diffs += match(value, actual[key], f"{where}.{key}", subset=subset)
        return diffs
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(actual) != len(expected):
            return [f"{where}: expected a list of {len(expected)}, got {actual!r}"]
        pairs: list[tuple[Json, Json]] = list(zip(expected, actual))
        return [
            d for i, (e, a) in enumerate(pairs) for d in match(e, a, f"{where}[{i}]", subset=subset)
        ]
    return (
        [] if json_equal(expected, actual) else [f"{where}: expected {expected!r}, got {actual!r}"]
    )


def parse_sse(text: str) -> list[Json]:
    """The JSON payloads of an SSE body's ``data:`` lines, in order.

    Frames end at a blank line. Comment lines (``: ping`` heartbeats) are dropped, so how
    many heartbeats a backend sent never matters; a frame with no ``data:`` line is dropped.
    """
    events: list[Json] = []
    for frame in text.replace("\r\n", "\n").split("\n\n"):
        data = [
            line[len("data:") :].removeprefix(" ")
            for line in frame.split("\n")
            if line.startswith("data:")
        ]
        if data:
            events.append(json.loads("\n".join(data)))
    return events


def _fixture_text(ref: dict[str, Json]) -> str:
    """The string a ``{"$fixture": "<file>#<case>", "$path": "a.b"}`` reference points at:
    the case's ``expected`` (looked up by dotted ``$path`` when it is an object)."""
    file_ref, _, case_name = str(ref["$fixture"]).partition("#")
    fixture = json.loads((FIXTURES_DIR / file_ref).read_text(encoding="utf-8"))
    cases = [c for c in fixture["cases"] if c["name"] == case_name]
    if len(cases) != 1:
        raise ScenarioFormatError(f"$fixture {ref['$fixture']!r}: no unique case {case_name!r}")
    value: Json = cases[0]["expected"]
    for part in str(ref.get("$path", "")).split("."):
        if part:
            value = value[part]
    if not isinstance(value, str):
        raise ScenarioFormatError(f"$fixture {ref}: not a string (add a $path)")
    return value


def _prompt_text(field: Json) -> str:
    return field if isinstance(field, str) else _fixture_text(field)


# --- Running --------------------------------------------------------------------------------

_USAGE_COLUMNS = (
    "meter",
    "provider",
    "model",
    "inputTokens",
    "cachedInputTokens",
    "outputTokens",
    "cost",
    "priced",
)


def usage_rows() -> list[dict[str, Json]]:
    """The ``usage_log`` rows, oldest first, with the columns ``expectUsage`` names."""
    cur = session.connection().execute(
        f"SELECT {', '.join(_USAGE_COLUMNS)} FROM usage_log ORDER BY id"
    )
    rows: list[dict[str, Json]] = []
    for values in cur.fetchall():
        row: dict[str, Json] = dict(zip(_USAGE_COLUMNS, tuple(values)))
        row["priced"] = bool(row["priced"])
        rows.append(row)
    return rows


_PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")


class UnknownVariable(KeyError):
    """A ``{{name}}`` that no earlier step captured."""


def substitute(value: Json, variables: dict[str, str]) -> Json:
    """``value`` with every ``{{name}}`` inside a string replaced by the captured text."""
    if isinstance(value, str):

        def one(m: re.Match[str]) -> str:
            if m.group(1) not in variables:
                raise UnknownVariable(m.group(1))
            return variables[m.group(1)]

        return _PLACEHOLDER.sub(one, value)
    if isinstance(value, list):
        return [substitute(v, variables) for v in value]
    if isinstance(value, dict):
        return {k: substitute(v, variables) for k, v in value.items()}
    return value


def capture_value(body: Json, path: str) -> str | None:
    """The string or number at a dotted path of a JSON body (list items by index), else None."""
    node = body
    for part in path.split("."):
        if isinstance(node, list) and part.isdigit() and int(part) < len(node):
            node = node[int(part)]
        elif isinstance(node, dict) and part in node:
            node = node[part]
        else:
            return None
    if isinstance(node, bool) or not isinstance(node, (str, int, float)):
        return None
    return str(node)


def _send(client: TestApp, request: dict[str, Json]) -> Any:
    method, path = request["method"], request["path"]
    if "multipart" in request:
        mp = request["multipart"]
        files = [
            (f["field"], f["filename"], base64.b64decode(f["contentBase64"]))
            for f in mp.get("files", [])
        ]
        # A multipart content type forces a multipart body even with no files.
        send_form = {"POST": client.post, "PUT": client.put, "PATCH": client.patch}
        return send_form[method](
            path,
            mp.get("fields", {}),
            upload_files=files,
            content_type="multipart/form-data",
            expect_errors=True,
        )
    if "json" in request:
        send = {
            "POST": client.post_json,
            "PUT": client.put_json,
            "PATCH": client.patch_json,
            "DELETE": client.delete_json,
        }
        return send[method](path, request["json"], expect_errors=True)
    return {
        "GET": client.get,
        "DELETE": client.delete,
        "POST": client.post,
        "PUT": client.put,
        "PATCH": client.patch,
    }[method](path, expect_errors=True)


def run_step(client: TestApp, step: dict[str, Json], variables: dict[str, str]) -> list[str]:
    """Runs one step; its ``capture`` entries are added to ``variables`` for later steps and
    for this step's own ``expect`` (so a response may name the id it just created)."""
    at = step["name"]
    try:
        resp = _send(client, substitute(step["request"], variables))
    except UnknownVariable as e:
        return [f"{at}: no earlier step captured {e.args[0]!r}"]
    diffs: list[str] = []
    if resp.content_type == "application/json":
        for var, path in step.get("capture", {}).items():
            found = capture_value(resp.json, path)
            if found is None:
                diffs.append(f"{at}: capture {var!r}: nothing at {path!r} in {resp.json!r}")
            else:
                variables[var] = found
    try:
        expect = substitute(step["expect"], variables)
    except UnknownVariable as e:
        return [*diffs, f"{at}: no earlier step captured {e.args[0]!r}"]
    diffs += match(expect["status"], resp.status_int, f"{at}: status")
    if "events" in expect:
        if not resp.content_type.startswith("text/event-stream"):
            return [*diffs, f"{at}: expected an SSE response, got {resp.content_type}"]
        return diffs + match(expect["events"], parse_sse(resp.text), f"{at}: events")
    if "bodyBase64" in expect:
        if resp.content_type != expect["contentType"]:
            diffs.append(f"{at}: expected {expect['contentType']}, got {resp.content_type}")
        if resp.body != base64.b64decode(expect["bodyBase64"]):
            diffs.append(f"{at}: the response bytes differ ({len(resp.body)} bytes)")
        return diffs
    if not resp.content_type.startswith("application/json"):
        return [*diffs, f"{at}: expected JSON, got {resp.content_type}: {resp.text[:200]!r}"]
    body = resp.json
    if "body" in expect:
        diffs += match(expect["body"], body, f"{at}: body")
    else:
        diffs += match(expect["bodySubset"], body, f"{at}: body", subset=True)
    for key in expect.get("bodyAbsent", []):
        if isinstance(body, dict) and key in body:
            diffs.append(f"{at}: body has {key!r}, which must be absent")
    return diffs


def run_scenario(
    s: dict[str, Json], monkeypatch: pytest.MonkeyPatch, config_dir: Path
) -> list[str]:
    ai_circuit.reset()
    save_settings(s.get("settings", {}))
    transport = FakeTransport(s.get("anki", {}))
    engine = AnkiEngine(transport, get_settings)
    app = build_app(engine, engine.word_cache, "web", None)
    provider = ScriptedProvider(s.get("ai", []))
    monkeypatch.setattr(gateway, "_invoke", provider)
    speech = ScriptedSpeech(s.get("tts", []))
    speech.patch(monkeypatch, tts_providers.ALL_PROVIDERS)
    monkeypatch.setattr(tts, "CONFIG_DIR", config_dir)
    if "breaker" in s:
        trip_breaker(s["breaker"]["trip"], s["breaker"].get("meter", "ai"))

    client = TestApp(app, extra_environ={"REMOTE_ADDR": "127.0.0.1"})
    diffs: list[str] = []
    variables: dict[str, str] = {}
    for step in s["steps"]:
        diffs += run_step(client, step, variables)

    wanted = [
        {
            "purpose": r["purpose"],
            "capability": r["capability"],
            "system": _prompt_text(r["system"]),
            "user": _prompt_text(r["user"]),
        }
        for r in s.get("expectAiRequests", [])
    ]
    got = [
        {"purpose": r.purpose, "capability": r.capability, "system": r.system, "user": r.user}
        for r in provider.requests
    ]
    diffs += match(wanted, got, "AI requests")
    diffs += match(
        s.get("expectTtsRequests", []),
        [
            {"provider": r.provider, "text": r.text, "locale": r.locale, "voice": r.voice}
            for r in speech.requests
        ],
        "TTS requests",
    )
    diffs += match(s.get("expectUsage", []), usage_rows(), "usage rows")
    return diffs


@pytest.fixture(autouse=True)
def _breaker_closed_after() -> Iterator[None]:
    yield
    ai_circuit.reset()


@pytest.mark.parametrize("path", scenario_paths(), ids=lambda p: p.stem)
def test_scenario(path: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    diffs = run_scenario(load_scenario(path), monkeypatch, tmp_path / "tts-config")
    assert not diffs, "\n".join(diffs)


# --- The harness itself ---------------------------------------------------------------------


def test_scenarios_exist_and_are_all_loaded() -> None:
    assert len(scenario_paths()) >= 6


def test_unknown_scenario_field_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "typo.json"
    path.write_text(
        json.dumps(
            {
                "name": "typo",
                "description": "x",
                "steps": [
                    {
                        "name": "s",
                        "request": {"method": "GET", "path": "/api/health"},
                        "expect": {"status": 200, "body": {}, "expectBody": {}},
                    }
                ],
            }
        )
    )
    with pytest.raises(ScenarioFormatError, match="expectBody"):
        load_scenario(path)


def test_matchers() -> None:
    assert match({"a": {"$any": "number"}}, {"a": 1.5}, "x") == []
    assert match({"a": {"$any": "number"}}, {"a": True}, "x") != []
    assert match({"a": {"$any": "id"}}, {"a": 0}, "x") == []
    assert match({"a": {"$any": "id"}}, {"a": ""}, "x") != []
    assert match({"a": {"$ignore": True}}, {"a": [1]}, "x") == []
    assert match({"a": 1}, {"a": 1, "b": 2}, "x") != []  # exact: an extra key fails
    assert match({"a": 1}, {"a": 1, "b": 2}, "x", subset=True) == []
    assert match([1, 2], [2, 1], "x") != []  # lists compare by position


def test_captured_values_fill_later_steps() -> None:
    variables: dict[str, str] = {}
    assert capture_value({"text": {"pages": [{"id": "p1"}]}}, "text.pages.0.id") == "p1"
    assert capture_value({"a": 7}, "a") == "7"
    assert capture_value({"a": [1]}, "a.3") is None
    assert capture_value({"a": True}, "a") is None
    variables["id"] = "abc"
    assert substitute({"path": "/x/{{id}}/y", "n": [1, "{{id}}"]}, variables) == {
        "path": "/x/abc/y",
        "n": [1, "abc"],
    }
    with pytest.raises(UnknownVariable):
        substitute("{{missing}}", variables)


def test_sse_comparison_ignores_heartbeats_and_keeps_order() -> None:
    body = (
        ': ping\n\ndata: {"type": "a", "data": 1}\n\n'
        ': ping\n\ndata: {"type": "done", "data": null}\n\n'
    )
    assert parse_sse(body) == [{"type": "a", "data": 1}, {"type": "done", "data": None}]
