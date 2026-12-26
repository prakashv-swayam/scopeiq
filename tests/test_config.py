from investigator.config import provider_extra_body


def test_provider_ignore_only_for_openrouter() -> None:
    extra = provider_extra_body("https://openrouter.ai/api/v1", "Groq, Together")
    assert extra == {"provider": {"ignore": ["Groq", "Together"]}}
    assert provider_extra_body("https://api.openai.com/v1", "Groq") is None
    assert provider_extra_body("https://openrouter.ai/api/v1", "  ") is None
