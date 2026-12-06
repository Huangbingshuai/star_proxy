from pathlib import Path

import pytest
from pydantic import ValidationError

from app.billing import current_month
from app.config import Settings
from app.database import Database
from app.toc_readiness import evaluate_toc_readiness


def make_settings(database_path: Path, **overrides: object) -> Settings:
    values: dict[str, object] = {
        "database_path": database_path,
        "toc_shared_project_name": "toc-platform",
        "toc_public_base_url": "https://api.example.com",
        "toc_email_smtp_host": "smtp.example.com",
        "toc_email_smtp_port": 587,
        "toc_email_smtp_username": "noreply@example.com",
        "toc_email_smtp_password": "example-secret-placeholder",
        "toc_email_from": "noreply@example.com",
        "toc_email_smtp_security": "starttls",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def initialized_database(path: Path) -> Database:
    database = Database(path)
    database.initialize()
    return database


def test_toc_readiness_fails_closed_when_shared_project_is_unconfigured(tmp_path: Path) -> None:
    database = initialized_database(tmp_path / "missing-project.db")
    settings = make_settings(tmp_path / "missing-project.db", toc_shared_project_name="")

    readiness = evaluate_toc_readiness(settings, database)

    assert not readiness.ready
    assert readiness.reason == "shared_project_not_configured"


def test_toc_readiness_rejects_unknown_shared_project(tmp_path: Path) -> None:
    database = initialized_database(tmp_path / "unknown-project.db")

    readiness = evaluate_toc_readiness(make_settings(tmp_path / "unknown-project.db"), database)

    assert not readiness.ready
    assert readiness.reason == "shared_project_not_found"


def test_toc_readiness_rejects_project_with_business_keys(tmp_path: Path) -> None:
    database = initialized_database(tmp_path / "business-key.db")
    database.create_project("toc-platform", "ToC Platform", "")
    database.create_api_key("business-key", "Existing ToB key", "vap_live_test", "hash", "toc-platform")

    readiness = evaluate_toc_readiness(make_settings(tmp_path / "business-key.db"), database)

    assert not readiness.ready
    assert readiness.reason == "shared_project_has_business_keys"


def test_toc_readiness_rejects_current_or_future_b2b_billing(tmp_path: Path) -> None:
    database = initialized_database(tmp_path / "billing-enabled.db")
    database.create_project("toc-platform", "ToC Platform", "")
    month = current_month()
    with database.connect() as connection:
        connection.execute(
            "INSERT INTO project_billing_terms("
            "id,project_name,effective_month,enabled,discount_bps,updated_by) "
            "VALUES ('terms-current','toc-platform',?,1,10000,'admin-test')",
            (month,),
        )

    readiness = evaluate_toc_readiness(make_settings(tmp_path / "billing-enabled.db"), database)

    assert not readiness.ready
    assert readiness.reason == "shared_project_billing_enabled"


def test_toc_readiness_requires_independent_transactional_mail(tmp_path: Path) -> None:
    database = initialized_database(tmp_path / "mail-unconfigured.db")
    database.create_project("toc-platform", "ToC Platform", "")
    settings = make_settings(
        tmp_path / "mail-unconfigured.db",
        toc_email_smtp_host="",
        toc_email_smtp_username="",
        toc_email_smtp_password=None,
        toc_email_from="",
    )

    readiness = evaluate_toc_readiness(settings, database)

    assert not readiness.ready
    assert readiness.reason == "transactional_email_not_configured"


def test_dedicated_project_with_mail_and_disabled_billing_is_ready(tmp_path: Path) -> None:
    database = initialized_database(tmp_path / "ready.db")
    database.create_project("toc-platform", "ToC Platform", "")

    readiness = evaluate_toc_readiness(make_settings(tmp_path / "ready.db"), database)

    assert readiness.ready
    assert readiness.reason is None
    assert readiness.project_name == "toc-platform"


def test_toc_smtp_password_is_redacted_from_settings_output(tmp_path: Path) -> None:
    settings = make_settings(tmp_path / "redaction.db", toc_email_smtp_password="sensitive-placeholder")

    assert "sensitive-placeholder" not in repr(settings)
    assert "sensitive-placeholder" not in settings.model_dump_json()


@pytest.mark.parametrize("public_url", ["https://api.example.com/workspace", "https://api.example.com?from=portal"])
def test_toc_public_base_url_must_be_an_origin_root(tmp_path: Path, public_url: str) -> None:
    with pytest.raises(ValidationError):
        make_settings(tmp_path / "invalid-public-url.db", toc_public_base_url=public_url)
