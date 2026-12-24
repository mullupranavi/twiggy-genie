"""If one AI model fails, the next one must answer."""
import asyncio

import pytest

from app import llm


@pytest.fixture
def models(monkeypatch):
    monkeypatch.setattr(llm, "LLM_PROVIDERS", [{"name": "gemini", "key": "k", "url": "u", "model": m} for m in "abc"])
    monkeypatch.setattr(llm, "_failed_at", {})
    tried, broken = [], {}

    async def call(p, messages, tools):
        tried.append(p["model"])
        if broken.get(p["model"]) == "start":
            raise llm.httpx2.ReadTimeout("silent")
        yield "text", p["model"]
        if broken.get(p["model"]) == "middle":
            raise llm.LLMError("cut off")

    monkeypatch.setattr(llm, "_call", call)

    def ask():
        async def run():
            return [value async for _, value in llm.stream([], [])]
        tried.clear()
        return asyncio.run(run())
    return ask, tried, broken


def test_next_model_answers_and_the_failed_one_rests(models):
    ask, tried, broken = models
    broken["a"] = "start"
    assert ask() == ["b"] and tried == ["a", "b"]
    assert ask() == ["b"] and tried == ["b"]  # no second 15-second wait on "a"


def test_all_models_failing_gives_a_clear_error(models):
    ask, tried, broken = models
    broken.update(a="start", b="start", c="start")
    with pytest.raises(llm.LLMError, match="busy"):
        ask()
    assert tried == ["a", "b", "c"]
    broken.clear()
    assert ask() == ["a"]  # resting models are still tried when nothing else is left


def test_half_an_answer_is_never_mixed_with_another_model(models):
    ask, tried, broken = models
    broken["a"] = "middle"
    with pytest.raises(llm.LLMError):
        ask()
    assert tried == ["a"]
