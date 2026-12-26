from investigator.config import apply_temperature, provider_extra_body


def test_provider_ignore_and_only_for_openrouter() -> None:
    extra = provider_extra_body("https://openrouter.ai/api/v1", "Groq, Together")
    assert extra == {"provider": {"ignore": ["Groq", "Together"]}}
    both = provider_extra_body("https://openrouter.ai/api/v1", "Groq", "openai")
    assert both == {"provider": {"ignore": ["Groq"], "only": ["openai"]}}
    only = provider_extra_body("https://openrouter.ai/api/v1", "", "openai, anthropic")
    assert only == {"provider": {"only": ["openai", "anthropic"]}}
    assert "require_parameters" not in str(extra)
    assert provider_extra_body("https://api.openai.com/v1", "Groq", "openai") is None
    assert provider_extra_body("https://openrouter.ai/api/v1", "  ", "  ") is None


def test_temperature_only_when_set() -> None:
    assert "temperature" not in apply_temperature({}, "")
    assert "temperature" not in apply_temperature({}, "  ")
    assert apply_temperature({}, "0")["temperature"] == 0.0
