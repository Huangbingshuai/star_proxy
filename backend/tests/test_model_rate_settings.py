import pytest

from app.database import Database
from app.model_rate_limit import RateSettings
from test_migrations_deep import create_legacy_database


def test_settings_survive_legacy_upgrade_and_repeat_initialization(tmp_path):
    path = tmp_path / 'legacy.db'
    create_legacy_database(path)
    db = Database(path)
    db.initialize()
    settings = RateSettings(db)
    assert settings.enabled() is True
    settings.set_enabled(False, actor='operator')
    settings.set_override('legacy-key', 'seedance-2.0', 'video', 'inference', 7, actor='operator')
    db.initialize()
    with db.connect() as connection:
        assert connection.execute("SELECT name FROM projects WHERE name='default'").fetchone()
        assert connection.execute("SELECT COUNT(*) FROM admin_audit_logs WHERE action LIKE 'model_rate.%'").fetchone()[0] == 2
    assert not settings.enabled()
    assert settings.override('legacy-key', 'doubao-seedance-2.0', 'inference') == 7


def test_invalid_setting_does_not_change_value_or_audit(tmp_path):
    db = Database(tmp_path / 'db.sqlite')
    db.initialize()
    settings = RateSettings(db)
    with pytest.raises(ValueError):
        settings.set_enabled(1, actor='operator')
    with pytest.raises(ValueError):
        settings.set_override('missing', 'seedance-2.0', 'video', 'inference', 11, actor='operator')
    assert settings.enabled()
    with db.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM admin_audit_logs WHERE action LIKE 'model_rate.%'").fetchone()[0] == 0


def test_override_rejects_mismatched_model_modality(tmp_path):
    db = Database(tmp_path / 'legacy.db')
    create_legacy_database(db.path)
    db.initialize()
    settings = RateSettings(db)
    with pytest.raises(ValueError):
        settings.set_override('legacy-key', 'seedance-2.0', 'text', 'inference', 40, actor='operator')
    assert settings.override('legacy-key', 'seedance-2.0', 'inference') is None


def test_runtime_toggle_resets_bucket_on_reenable(tmp_path):
    from app.model_rate_limit import ModelRateService, RateLimiter
    from app.security import ApiPrincipal
    db = Database(tmp_path / 'db.sqlite')
    create_legacy_database(db.path)
    db.initialize()
    with db.connect() as c:
        c.execute("INSERT INTO project_model_bindings(project_name,model_alias,enabled,updated_by) VALUES ('default','doubao-seedance-2.0',1,'test')")
    service = ModelRateService(db)
    service.limiter = RateLimiter(clock=lambda: 0.0)
    principal = ApiPrincipal('legacy-key', 'default')
    assert service.check(principal, 'doubao-seedance-2.0', 'inference')
    service.set_enabled(False, actor='operator')
    assert service.check(principal, 'doubao-seedance-2.0', 'inference')
    service.set_enabled(True, actor='operator')
    assert service.check(principal, 'doubao-seedance-2.0', 'inference')
