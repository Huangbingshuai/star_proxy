import pytest
from pydantic import ValidationError

from app.config import Settings


def test_channel_resilience_settings_have_defaults_and_validate_bounds():
    settings = Settings(_env_file=None)
    assert settings.model_channel_failure_threshold == 3
    assert settings.model_channel_cooldown_seconds == 60
    for name, value in (
        ("model_channel_failure_threshold", 0),
        ("model_channel_failure_threshold", 101),
        ("model_channel_cooldown_seconds", 0),
        ("model_channel_cooldown_seconds", 86401),
    ):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, **{name: value})
