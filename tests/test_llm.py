from app import config, llm


def test_mock_is_default_and_returns_none():
    assert llm.provider() == "mock"
    assert llm.complete("hi") is None and llm.extract_json("hi") is None


def test_provider_without_key_falls_back(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    config.reload()
    assert llm.provider() == "mock"
    monkeypatch.setenv("LLM_PROVIDER", "nonsense")
    config.reload()
    assert llm.provider() == "mock"


def test_extract_json_parses_fenced_output(monkeypatch):
    monkeypatch.setattr(llm, "complete", lambda *a, **k: 'Sure!\n```json\n{"role": "SDE Intern"}\n```')
    assert llm.extract_json("x") == {"role": "SDE Intern"}


def test_network_failure_returns_none(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "dummy")
    config.reload()

    def boom(*a, **k):
        raise ConnectionError("down")
    monkeypatch.setattr(llm.httpx, "post", boom)
    assert llm.complete("hi") is None
