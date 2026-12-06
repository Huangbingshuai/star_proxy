import pytest
from fastapi.testclient import TestClient

from app.admin_auth import AdminPrincipal
from app.billing import current_month, next_month
from app.billing import BillingManager
from app.database import Database
from app.main import create_app
from app.platform_usage import record_platform_measurement
from conftest import ADMIN_HEADERS, build_settings, create_key, create_project


PASSWORD = "Test-admin-password!2026"


def test_video_draft_keeps_resolution_and_video_input_price_dimensions(tmp_path):
    app = create_app(build_settings(tmp_path / "dimensions.db"))
    month = next_month(current_month())
    with TestClient(app) as client:
        create_project(client)
        response = client.get(f"/api/internal/billing/platform-rates/doubao-seedance-2.5?month={month}", headers=ADMIN_HEADERS)
        assert response.status_code == 200
        dimensions = {(rule["metric"], rule["dimension"]) for rule in response.json()["draft"]["rules"]}
        assert ("video_second", "output:720p:no_video") in dimensions
        assert ("video_second", "output:720p:video") in dimensions
        assert ("video_second", "output:1080p:video") in dimensions
        assert ("video_second", "output") not in dimensions
        assert ("video_second", "input") in dimensions
        assert all(rule["unitPriceYuan"] is None for rule in response.json()["draft"]["rules"])


def test_platform_price_drafts_are_isolated_from_live_sales_and_audited(tmp_path):
    app = create_app(build_settings(tmp_path / "billing.db"))
    month = next_month(current_month())
    with TestClient(app) as client:
        create_project(client)
        with app.state.database.connect() as connection:
            before = [tuple(row) for row in connection.execute(
                "SELECT id,metric,dimension,effective_month,unit_price_micros FROM billing_sales_rates "
                "WHERE model_alias='gpt-image-2' ORDER BY id")]
        draft = client.get(f"/api/internal/billing/platform-rates/gpt-image-2?month={month}", headers=ADMIN_HEADERS)
        assert draft.status_code == 200
        rules = draft.json()["draft"]["rules"]
        assert [(r["metric"], r["dimension"], r["unitPriceYuan"]) for r in rules] == [("image", "output", None)]
        rules[0]["unitPriceYuan"] = "0"
        payload = {"effectiveMonth": month, "prices": {"rules": rules}, "currentPassword": PASSWORD}
        rejected = client.put("/api/internal/billing/platform-rates/gpt-image-2", headers=ADMIN_HEADERS,
                              json={**payload, "currentPassword": "wrong"})
        assert rejected.status_code in (401, 403)
        saved = client.put("/api/internal/billing/platform-rates/gpt-image-2", headers=ADMIN_HEADERS, json=payload)
        assert saved.status_code == 200 and saved.json()["draft"]["complete"] is True
        assert saved.json()["draft"]["rules"][0]["unitPriceYuan"] == "0.000000"
        with app.state.database.connect() as connection:
            after = [tuple(row) for row in connection.execute(
                "SELECT id,metric,dimension,effective_month,unit_price_micros FROM billing_sales_rates "
                "WHERE model_alias='gpt-image-2' ORDER BY id")]
            assert before == after
            assert connection.execute("SELECT COUNT(*) FROM admin_audit_logs WHERE action='billing.platform_rate_draft.update'").fetchone()[0] == 1
        client.cookies.clear()
        assert client.get(f"/api/internal/billing/platform-rates/gpt-image-2?month={month}").status_code == 401


def test_draft_rejects_old_unit_and_locks_after_cutover(tmp_path):
    app = create_app(build_settings(tmp_path / "billing.db"))
    month = next_month(current_month())
    with TestClient(app) as client:
        create_project(client)
        old_rule = {"metric": "output_tokens", "dimension": "image", "unitSize": 1_000_000, "unitPriceYuan": "3"}
        payload = {"effectiveMonth": month, "prices": {"rules": [old_rule]}, "currentPassword": PASSWORD}
        bad = client.put("/api/internal/billing/platform-rates/gpt-image-2", headers=ADMIN_HEADERS, json=payload)
        assert bad.status_code == 422
        with app.state.database.connect() as connection:
            connection.execute("INSERT INTO platform_meter_cutovers(effective_month) VALUES (?)", (month,))
        new_rule = {"metric": "image", "dimension": "output", "unitSize": 1, "unitPriceYuan": "3"}
        locked = client.put("/api/internal/billing/platform-rates/gpt-image-2", headers=ADMIN_HEADERS,
                            json={**payload, "prices": {"rules": [new_rule]}})
        assert locked.status_code == 409
        with app.state.database.connect() as connection:
            assert connection.execute("SELECT COUNT(*) FROM platform_sales_rate_drafts").fetchone()[0] == 0


def test_platform_cutover_promotes_complete_drafts_atomically_and_keeps_old_rates(tmp_path):
    database = Database(tmp_path / "cutover.db")
    database.initialize()
    month = next_month(current_month())
    actor = AdminPrincipal("admin-id", "admin", "Admin", "admin", "session", "csrf", False, False, False)
    with database.connect() as connection:
        connection.execute("UPDATE model_catalog SET enabled=0 WHERE alias!='glm-5.2'")
        for metric in ("input_tokens", "output_tokens"):
            connection.execute(
                "INSERT INTO platform_sales_rate_drafts(model_alias,effective_month,metric,dimension,unit_size,unit_price_micros,updated_by) "
                "VALUES ('glm-5.2',?,?, '',1000000,?, 'admin-id')",
                (month, metric, 0 if metric == "input_tokens" else 2_000_000),
            )
    manager = BillingManager(database)
    readiness = manager.platform_cutover_readiness(month)
    assert readiness["ready"] is True
    assert {item["operation"] for item in readiness["operations"]} == {"chat", "responses"}

    result = manager.activate_platform_cutover(month, actor)
    assert result["effectiveMonth"] == month
    assert result["ready"] is True
    live = {(row["metric"], row["dimension"]): row for row in manager._resolved_sales_rates("glm-5.2", month)}
    assert live[("input_tokens", "")]["unit_price_micros"] == 0
    assert live[("output_tokens", "")]["unit_price_micros"] == 2_000_000
    with database.connect() as connection:
        assert connection.execute("SELECT effective_month FROM platform_meter_cutovers WHERE id=1").fetchone()[0] == month
        assert connection.execute("SELECT COUNT(*) FROM billing_sales_card_resets WHERE model_alias='glm-5.2' AND effective_month=?", (month,)).fetchone()[0] == 1
        assert connection.execute("SELECT COUNT(*) FROM admin_audit_logs WHERE action='billing.platform_meter.cutover'").fetchone()[0] == 1


def test_platform_cutover_refuses_incomplete_catalog_without_partial_promotion(tmp_path):
    database = Database(tmp_path / "not-ready.db")
    database.initialize()
    month = next_month(current_month())
    actor = AdminPrincipal("admin-id", "admin", "Admin", "admin", "session", "csrf", False, False, False)
    manager = BillingManager(database)
    readiness = manager.platform_cutover_readiness(month)
    assert readiness["ready"] is False
    with pytest.raises(Exception, match="计量规则或价目未就绪"):
        manager.activate_platform_cutover(month, actor)
    with database.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM platform_meter_cutovers").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM billing_sales_rates WHERE effective_month=?", (month,)).fetchone()[0] == 0


def test_platform_operation_rollback_is_reauthenticated_audited_and_reversible(tmp_path):
    app = create_app(build_settings(tmp_path / "rollback.db"))
    with TestClient(app) as client:
        create_project(client)
        key_id, _ = create_key(client)
        with app.state.database.connect() as connection:
            connection.execute("INSERT INTO platform_meter_cutovers(effective_month) VALUES (?)", (current_month(),))
            connection.execute("INSERT INTO provider_channels(id,project_name,name,provider) VALUES ('rollback-channel','drama_prod','Rollback drill','volcengine_ark')")
            connection.execute("INSERT INTO inference_usage(id,request_id,api_key_id,project_name,model_alias,channel_id,status) "
                               "VALUES ('rollback-usage','rollback-request',?,'drama_prod','glm-5.2','rollback-channel','succeeded')", (key_id,))
            record_platform_measurement(connection, usage_id="rollback-usage", model_alias="glm-5.2",
                channel_id="rollback-channel", operation="chat", meter_version="text-v2",
                tokenizer_version="tok-v1", measurement_method="platform_tokenizer",
                metrics={"input_tokens": 5, "output_tokens": 2, "total_tokens": 7})
            connection.execute("INSERT INTO billing_statements(id,statement_number,project_name,billing_month,status,total_micros) "
                               "VALUES ('rollback-bill','rollback-number','drama_prod',?,'confirmed',123)", (current_month(),))
        endpoint = "/api/internal/billing/platform-rates/operations/glm-5.2/chat/pause"
        bad = client.post(endpoint, headers=ADMIN_HEADERS,
                          json={"currentPassword": "wrong", "reason": "incident"})
        assert bad.status_code in (401, 403)
        with app.state.database.connect() as connection:
            assert connection.execute("SELECT COUNT(*) FROM platform_meter_operation_controls").fetchone()[0] == 0

        paused = client.post(endpoint, headers=ADMIN_HEADERS,
                             json={"currentPassword": PASSWORD, "reason": "verified rollback drill"})
        assert paused.status_code == 200 and paused.json()["operation"]["status"] == "paused"
        resume = client.post(endpoint.replace("/pause", "/resume"), headers=ADMIN_HEADERS,
                             json={"currentPassword": PASSWORD, "reason": "rollback drill complete"})
        assert resume.status_code == 200 and resume.json()["operation"]["status"] == "active"
        with app.state.database.connect() as connection:
            assert connection.execute("SELECT status FROM platform_meter_operation_controls WHERE model_alias='glm-5.2' AND operation='chat'").fetchone()[0] == "active"
            assert connection.execute("SELECT COUNT(*) FROM admin_audit_logs WHERE action LIKE 'billing.platform_meter.operation.%'").fetchone()[0] == 2
            assert connection.execute("SELECT COUNT(*) FROM platform_usage_measurements WHERE usage_id='rollback-usage'").fetchone()[0] == 1
            assert connection.execute("SELECT status FROM inference_usage WHERE id='rollback-usage'").fetchone()[0] == "succeeded"
            assert connection.execute("SELECT total_micros FROM billing_statements WHERE id='rollback-bill'").fetchone()[0] == 123


def test_cutover_api_reauthenticates_and_exposes_catalog_readiness(tmp_path):
    app = create_app(build_settings(tmp_path / "cutover-api.db"))
    month = next_month(current_month())
    with TestClient(app) as client:
        create_project(client)
        with app.state.database.connect() as connection:
            connection.execute("UPDATE model_catalog SET enabled=0 WHERE alias!='glm-5.2'")
            for metric in ("input_tokens", "output_tokens"):
                connection.execute(
                    "INSERT INTO platform_sales_rate_drafts(model_alias,effective_month,metric,dimension,unit_size,unit_price_micros,updated_by) "
                    "VALUES ('glm-5.2',?,?, '',1000000,1,'admin')", (month, metric),
                )
        readiness = client.get(f"/api/internal/billing/platform-rates/cutover?month={month}", headers=ADMIN_HEADERS)
        assert readiness.status_code == 200 and readiness.json()["readiness"]["ready"] is True
        endpoint = "/api/internal/billing/platform-rates/cutover"
        rejected = client.post(endpoint, headers=ADMIN_HEADERS,
                               json={"effectiveMonth": month, "currentPassword": "wrong"})
        assert rejected.status_code in (401, 403)
        assert client.post(endpoint, headers=ADMIN_HEADERS,
                           json={"effectiveMonth": month, "currentPassword": PASSWORD}).status_code == 200
        with app.state.database.connect() as connection:
            assert connection.execute("SELECT effective_month FROM platform_meter_cutovers").fetchone()[0] == month
