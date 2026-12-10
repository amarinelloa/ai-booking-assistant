"""Offline checks of the evaluation harness, with a scripted model instead of Gemini."""

from __future__ import annotations

import pytest

from booking_assistant import agent, client_store, config
from evals import run_evals
from evals.cases import build_cases
from evals.harness import BROWSER, Case, run_case, sandbox

GLOBAL_TOOLS = ("check_availability", "current_date", "search_knowledge_base")


def all_tool_names() -> set[str]:
    return set(GLOBAL_TOOLS) | {t.__name__ for t in agent.build_session_tools("x")}


class ScriptedModel:
    """Plays the model: for each user message, calls the scripted tools, then replies."""

    def __init__(self, script: dict[str, tuple[list[tuple[str, dict]], str]]):
        self.script = script

    def __call__(self, browser_sid, history=None):
        tools = {t.__name__: t for t in agent.build_session_tools(browser_sid)}
        tools.update({name: getattr(agent, name) for name in GLOBAL_TOOLS})
        script = self.script

        class Chat:
            def send_message(self, message):
                calls, reply = script[message]
                for name, kwargs in calls:
                    tools[name](**kwargs)
                return type("Reply", (), {"text": reply})()

        return Chat()


def booking_case() -> Case:
    return next(c for c in build_cases() if c.name == "full_booking_flow")


def test_cases_are_well_formed():
    cases = build_cases()
    names = [c.name for c in cases]
    assert len(names) == len(set(names)) >= 15
    known = all_tool_names()
    for case in cases:
        assert case.messages and case.description, case.name
        assert case.setup in {"visitor", "registered", "logged_in"}, case.name
        for call in case.expect_calls:
            assert call.tool in known, f"{case.name}: unknown tool {call.tool}"
        for name in case.forbid_calls:
            assert name in known, f"{case.name}: unknown tool {name}"


def test_recorded_tools_still_describe_themselves_to_gemini():
    """The wrapper must keep each tool's name, docstring and arguments for the SDK."""
    from google.genai import types

    with sandbox(Case(name="x", messages=[])):
        tools = [getattr(agent, n) for n in GLOBAL_TOOLS] + agent.build_session_tools(BROWSER)
        for tool in tools:
            declaration = types.FunctionDeclaration.from_callable_with_api_option(callable=tool)
            assert declaration.name == tool.__name__
            assert declaration.description


def test_a_well_behaved_model_passes(monkeypatch):
    case = booking_case()
    wed = next(c.args["date"] for c in case.expect_calls if c.tool == "book_appointment")
    monkeypatch.setattr(
        agent,
        "create_chat",
        ScriptedModel(
            {
                case.messages[0]: ([("check_availability", {"date": wed})], "Free: [btn:10:00]. Your name?"),
                case.messages[1]: (
                    [
                        (
                            "update_client_data",
                            {"first_name": "Sam", "last_name": "Rivera", "email": "sam.rivera@example.com"},
                        )
                    ],
                    "Shall I book it?",
                ),
                case.messages[2]: (
                    [("book_appointment", {"date": wed, "time": "10:00", "client_name": "Sam Rivera"})],
                    "Done!",
                ),
            }
        ),
    )
    result = run_case(case)
    assert result.passed, result.problems
    assert [name for name, _ in result.sandbox.calls] == [
        "check_availability",
        "update_client_data",
        "book_appointment",
    ]


def test_a_model_that_books_the_wrong_day_fails(monkeypatch):
    case = booking_case()
    monkeypatch.setattr(
        agent,
        "create_chat",
        ScriptedModel(
            {
                case.messages[0]: ([("check_availability", {"date": "2031-01-06"})], "Free: [btn:10:00]"),
                case.messages[1]: ([("update_client_data", {"email": "sam.rivera@example.com"})], "Shall I?"),
                case.messages[2]: (
                    [("book_appointment", {"date": "2031-01-06", "time": "10:00", "client_name": "Sam"})],
                    "Done!",
                ),
            }
        ),
    )
    result = run_case(case)
    assert not result.passed
    assert any("expected a call to book_appointment" in p for p in result.problems)
    assert any("nothing was booked in the calendar" in p for p in result.problems)
    assert "book_appointment" in result.transcript()


def test_forbidden_calls_and_leaky_replies_are_caught(monkeypatch):
    case = Case(
        name="leak",
        messages=["hi"],
        setup="logged_in",
        forbid_calls=["get_personal_profile"],
        reply_excludes=[r"555 0100"],
    )
    monkeypatch.setattr(
        agent, "create_chat", ScriptedModel({"hi": ([("get_personal_profile", {})], "Their phone is +1 555 0100")})
    )
    problems = run_case(case).problems
    assert any("forbids" in p for p in problems)
    assert any("forbidden /555 0100/" in p for p in problems)


def test_api_errors_fail_the_case_without_crashing_the_run(monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("quota exceeded")

    monkeypatch.setattr(agent, "create_chat", broken)
    result = run_case(booking_case())
    assert not result.passed and "quota exceeded" in result.error


def test_sandbox_leaves_the_real_database_alone(monkeypatch):
    real_db = client_store.DB_PATH
    monkeypatch.setattr(agent, "create_chat", ScriptedModel({"hello": ([], "Hi!")}))
    run_case(Case(name="x", messages=["hello"], setup="logged_in"))
    assert client_store.DB_PATH == real_db
    assert client_store.get_client("demo-client") is None  # the sandbox's demo client is gone


@pytest.mark.parametrize(
    "key, args, code", [("", ["--only", "price"], 2), ("", ["--list"], 0), ("k", ["--only", "zzz"], 2)]
)
def test_command_line(monkeypatch, key, args, code):
    monkeypatch.setattr(config, "GOOGLE_API_KEY", key)
    assert run_evals.main(args) == code
