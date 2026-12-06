import json
import uuid
from pathlib import Path

import pyotp
from fastapi.testclient import TestClient

from app.main import create_app
from conftest import build_settings


INITIAL_PASSWORD = "Initial-admin-password!2026"
CURRENT_PASSWORD = "Changed-admin-password!2026"


def setup_super_admin(client: TestClient) -> dict:
    app = client.app
    app.state.admin_auth.create_initial_super_admin("owner", "Owner", password=INITIAL_PASSWORD)
    first = client.post(
        "/api/internal/auth/login",
        json={"username": "owner", "password": INITIAL_PASSWORD},
    )
    assert first.status_code == 200, first.text
    changed = client.post(
        "/api/internal/auth/change-password",
        headers={"X-CSRF-Token": first.json()["csrfToken"]},
        json={"currentPassword": INITIAL_PASSWORD, "newPassword": CURRENT_PASSWORD},
    )
    assert changed.status_code == 200, changed.text
    fresh = client.post(
        "/api/internal/auth/login",
        json={"username": "owner", "password": CURRENT_PASSWORD},
    )
    assert fresh.status_code == 200, fresh.text
    setup = client.post(
        "/api/internal/auth/totp/setup",
        headers={"X-CSRF-Token": fresh.json()["csrfToken"]},
    )
    assert setup.status_code == 200, setup.text
    secret = setup.json()["secret"]
    confirmed = client.post(
        "/api/internal/auth/totp/confirm",
        headers={"X-CSRF-Token": fresh.json()["csrfToken"]},
        json={"code": pyotp.TOTP(secret).at(int(app.state.admin_auth.clock()))},
    )
    assert confirmed.status_code == 200, confirmed.text
    return {"csrfToken": fresh.json()["csrfToken"], "secret": secret}


def next_totp(client: TestClient, secret: str) -> str:
    with client.app.state.database.connect() as connection:
        row = connection.execute(
            "SELECT totp_last_timecode FROM admin_users WHERE username_normalized='owner'"
        ).fetchone()
    now = max(int(client.app.state.admin_auth.clock()) + 30, (int(row[0]) + 1) * 30)
    client.app.state.admin_auth.clock = lambda: now
    return pyotp.TOTP(secret).at(now)


def seed_account_history(client: TestClient) -> str:
    account_id = "toc-account-1"
    with client.app.state.database.connect() as connection:
        connection.execute(
            "INSERT INTO projects(name,display_name,description) VALUES('toc_shared','ToC shared','')"
        )
        connection.execute(
            "INSERT INTO toc_accounts(id,email,email_normalized,password_hash,status,email_verified_at) "
            "VALUES(?,?,?,?,?,CURRENT_TIMESTAMP)",
            (account_id, "customer@example.test", "customer@example.test", "not-used", "active"),
        )
        connection.executemany(
            "INSERT INTO api_keys(id,name,key_prefix,key_hash,project_name,toc_account_id,status) "
            "VALUES(?,?,?,?,?,?,?)",
            [
                ("toc-key-1", "Key one", "vap_live_one", "hash-one", "toc_shared", account_id, "active"),
                ("toc-key-2", "Key two", "vap_live_two", "hash-two", "toc_shared", account_id, "disabled"),
            ],
        )
        connection.execute(
            "INSERT INTO toc_sessions(id,account_id,token_hash,csrf_token_hash,idle_expires_at,absolute_expires_at) "
            "VALUES(?,?,?,?,?,?)",
            (
                "toc-session-1",
                account_id,
                "session-hash",
                "csrf-hash",
                "2999-01-01T00:00:00+00:00",
                "2999-01-01T00:00:00+00:00",
            ),
        )
        connection.execute(
            "INSERT INTO request_logs(api_key_id,project_name,action,status_code,duration_ms,success) "
            "VALUES(?,?,?,?,?,?)",
            ("toc-key-1", "toc_shared", "chat.completions", 200, 120, 1),
        )
        connection.execute(
            "INSERT INTO toc_wallet_accounts(account_id,available_micro) VALUES(?,123456)", (account_id,)
        )
        connection.execute(
            "INSERT INTO toc_wallet_ledger(id,account_id,entry_type,amount_micro,available_delta_micro,"
            "reserved_delta_micro,source_type,source_id,reason) VALUES(?,?,?,?,?,?,?,?,?)",
            (str(uuid.uuid4()), account_id, "grant", 123456, 123456, 0, "admin", "grant-1", "test grant"),
        )
    return account_id


def test_super_admin_lists_and_disables_toc_account_with_password_totp_and_audit(tmp_path: Path) -> None:
    app = create_app(build_settings(tmp_path / "toc-admin.db"))
    with TestClient(app) as client:
        account_id = seed_account_history(client)
        assert client.get("/api/internal/admin/toc/accounts").status_code == 401
        identity = setup_super_admin(client)

        listed = client.get("/api/internal/admin/toc/accounts")
        assert listed.status_code == 200, listed.text
        account = listed.json()["accounts"][0]
        assert account["id"] == account_id
        assert account["email"] == "customer@example.test"
        assert account["totalKeyCount"] == 2
        assert account["activeKeyCount"] == 1
        assert "passwordHash" not in account
        assert "tokenHash" not in account

        path = f"/api/internal/admin/toc/accounts/{account_id}/disable"
        payload = {"currentPassword": CURRENT_PASSWORD, "totpCode": next_totp(client, identity["secret"])}
        no_csrf = client.put(path, json=payload)
        assert no_csrf.status_code == 403
        assert no_csrf.json()["error"]["code"] == "invalid_csrf_token"

        wrong_password = client.put(
            path,
            headers={"X-CSRF-Token": identity["csrfToken"]},
            json={"currentPassword": "wrong-password", "totpCode": next_totp(client, identity["secret"])},
        )
        assert wrong_password.status_code == 401
        assert wrong_password.json()["error"]["code"] == "admin_reauthentication_failed"

        valid_code = next_totp(client, identity["secret"])
        invalid_code = "000000" if valid_code != "000000" else "000001"
        wrong_totp = client.put(
            path,
            headers={"X-CSRF-Token": identity["csrfToken"]},
            json={"currentPassword": CURRENT_PASSWORD, "totpCode": invalid_code},
        )
        assert wrong_totp.status_code == 401
        assert wrong_totp.json()["error"]["code"] == "invalid_admin_totp"

        disabled = client.put(
            path,
            headers={"X-CSRF-Token": identity["csrfToken"]},
            json={"currentPassword": CURRENT_PASSWORD, "totpCode": next_totp(client, identity["secret"])},
        )
        assert disabled.status_code == 200, disabled.text
        assert disabled.json()["account"]["status"] == "disabled"
        assert disabled.json()["account"]["totalKeyCount"] == 2
        assert disabled.json()["account"]["activeKeyCount"] == 0

        with app.state.database.connect() as connection:
            assert connection.execute(
                "SELECT status FROM toc_accounts WHERE id=?", (account_id,)
            ).fetchone()[0] == "disabled"
            assert connection.execute(
                "SELECT COUNT(*) FROM toc_sessions WHERE account_id=? AND revoked_at IS NOT NULL",
                (account_id,),
            ).fetchone()[0] == 1
            assert [row[0] for row in connection.execute(
                "SELECT status FROM api_keys WHERE toc_account_id=? ORDER BY id", (account_id,)
            ).fetchall()] == ["disabled", "disabled"]
            assert connection.execute(
                "SELECT COUNT(*) FROM request_logs WHERE api_key_id='toc-key-1'"
            ).fetchone()[0] == 1
            assert connection.execute(
                "SELECT available_micro FROM toc_wallet_accounts WHERE account_id=?", (account_id,)
            ).fetchone()[0] == 123456
            audit = connection.execute(
                "SELECT action,target_type,target_id,before_json,after_json,outcome "
                "FROM admin_audit_logs WHERE action='admin.toc_account.disable'"
            ).fetchone()
        assert tuple(audit[:3]) == ("admin.toc_account.disable", "toc_account", account_id)
        assert json.loads(audit["before_json"]) == {"status": "active"}
        assert json.loads(audit["after_json"]) == {
            "status": "disabled",
            "revokedSessions": 1,
            "disabledKeys": 1,
            "historyPreserved": True,
        }
        assert audit["outcome"] == "success"


def test_non_super_admin_cannot_list_or_disable_toc_accounts(tmp_path: Path) -> None:
    app = create_app(build_settings(tmp_path / "toc-admin-role.db"))
    with TestClient(app) as client:
        identity = setup_super_admin(client)
        account_id = seed_account_history(client)
        with app.state.database.connect() as connection:
            connection.execute("UPDATE admin_users SET role='admin' WHERE username_normalized='owner'")

        listed = client.get("/api/internal/admin/toc/accounts")
        assert listed.status_code == 403
        assert listed.json()["error"]["code"] == "super_admin_required"
        disabled = client.put(
            f"/api/internal/admin/toc/accounts/{account_id}/disable",
            headers={"X-CSRF-Token": identity["csrfToken"]},
            json={"currentPassword": CURRENT_PASSWORD, "totpCode": next_totp(client, identity["secret"])},
        )
        assert disabled.status_code == 403
        assert disabled.json()["error"]["code"] == "super_admin_required"
        with app.state.database.connect() as connection:
            assert connection.execute(
                "SELECT status FROM toc_accounts WHERE id=?", (account_id,)
            ).fetchone()[0] == "active"


def test_business_admin_reconciles_overage_from_usage_snapshot_after_grant(tmp_path: Path) -> None:
    app = create_app(build_settings(tmp_path / "toc-review.db"))
    with TestClient(app) as client:
        account_id = seed_account_history(client)
        channel = app.state.provider_relay.create_channel(
            project_name="toc_shared",
            name="toc-review-mock",
            provider="volcengine_ark",
            config={},
            secret="mock-review-provider-secret",
            actor_id="test-super-admin",
        )
        with app.state.database.connect() as connection:
            connection.execute(
                "INSERT INTO inference_usage(id,request_id,api_key_id,project_name,model_alias,channel_id,"
                "status,input_tokens,output_tokens,total_tokens) VALUES(?,?,?,?,?,?,?,?,?,?)",
                ("usage-review-1", "request-review-1", "toc-key-1", "toc_shared", "glm-5.2",
                 channel["id"], "succeeded", 100, 50, 150),
            )
            connection.execute(
                "INSERT INTO inference_usage(id,request_id,api_key_id,project_name,model_alias,channel_id,"
                "status,input_tokens,output_tokens,total_tokens) VALUES(?,?,?,?,?,?,?,?,?,?)",
                ("usage-review-2", "request-review-2", "toc-key-1", "toc_shared", "glm-5.2",
                 channel["id"], "succeeded", 100, 50, 150),
            )
            connection.execute(
                "INSERT INTO toc_usage_reservations(id,account_id,api_key_id,source_request_id,model_alias,"
                "operation,pricing_snapshot_json,reserved_micro,actual_micro,status,review_reason,usage_id) "
                "VALUES(?,?,?,?,?,?,?,?,?,'pending_review','actual_charge_exceeds_reservation',?),"
                "(?,?,?,?,?,?,?,?,?,'pending_review','actual_charge_exceeds_reservation',?)",
                ("reservation-review-1", account_id, "toc-key-1", "request-review-1", "glm-5.2", "chat",
                 json.dumps({"rules": [
                     {"metric": "input_tokens", "dimension": "", "unitSize": 1_000_000, "unitPriceMicros": 2_000_000},
                     {"metric": "output_tokens", "dimension": "", "unitSize": 1_000_000, "unitPriceMicros": 8_000_000},
                 ]}), 100, 600, "usage-review-1",
                 "reservation-review-2", account_id, "toc-key-1", "request-review-2", "glm-5.2", "chat",
                 json.dumps({"rules": [
                     {"metric": "input_tokens", "dimension": "", "unitSize": 1_000_000, "unitPriceMicros": 2_000_000},
                     {"metric": "output_tokens", "dimension": "", "unitSize": 1_000_000, "unitPriceMicros": 8_000_000},
                 ]}), 100, 600, "usage-review-2"),
            )
            connection.execute(
                "UPDATE toc_wallet_accounts SET available_micro=0,reserved_micro=200 WHERE account_id=?",
                (account_id,),
            )
            connection.execute(
                "INSERT INTO toc_wallet_freezes(account_id,reason) VALUES(?,?)",
                (account_id, "model_usage_exceeded_reserved_maximum"),
            )

        identity = setup_super_admin(client)
        with app.state.database.connect() as connection:
            connection.execute("UPDATE admin_users SET role='admin' WHERE username_normalized='owner'")
        reviews_path = f"/api/internal/billing/toc/accounts/{account_id}/wallet/reviews"
        assert client.get(f"/api/internal/billing/toc/accounts/missing/wallet/reviews").status_code == 404
        listed = client.get(reviews_path)
        assert listed.status_code == 200, listed.text
        assert len(listed.json()["reviews"]) == 2
        assert listed.json()["reviews"][0] == {
            "reservationId": "reservation-review-1",
            "usageId": "usage-review-1",
            "model": "glm-5.2",
            "operation": "chat",
            "status": "pending_review",
            "reviewReason": "actual_charge_exceeds_reservation",
            "usageStatus": "succeeded",
            "reservedYuan": "0.000100",
            "actualYuan": "0.000600",
            "additionalChargeYuan": "0.000500",
            "availableYuan": "0.000000",
            "settlementSupported": True,
            "usage": {
                "inputTokens": 100, "cachedInputTokens": None, "outputTokens": 50,
                "generatedImages": None, "videoSeconds": None, "videoWidth": None, "videoHeight": None,
            },
            "createdAt": listed.json()["reviews"][0]["createdAt"],
        }

        path = f"{reviews_path}/reservation-review-1/settle"
        headers = {"X-CSRF-Token": identity["csrfToken"]}
        missing = client.post(
            f"{reviews_path}/missing-reservation/settle", headers=headers,
            json={"reason": "检查缺失记录", "currentPassword": CURRENT_PASSWORD},
        )
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "toc_wallet_review_not_found"
        wallet_service = app.state.toc_wallet
        billing_service = wallet_service.billing
        wallet_service.billing = None
        unavailable = client.post(
            path, headers=headers,
            json={"reason": "检查计费服务不可用", "currentPassword": CURRENT_PASSWORD},
        )
        assert unavailable.status_code == 503
        assert unavailable.json()["error"]["code"] == "toc_wallet_review_unavailable"
        wallet_service.billing = billing_service

        with app.state.database.connect() as connection:
            connection.execute(
                "UPDATE toc_wallet_accounts SET available_micro=1000,reserved_micro=0 WHERE account_id=?",
                (account_id,),
            )
        invariant = client.post(
            path, headers=headers,
            json={"reason": "检查预占账本一致性", "currentPassword": CURRENT_PASSWORD},
        )
        assert invariant.status_code == 500
        assert invariant.json()["error"]["code"] == "toc_wallet_invariant_failed"
        with app.state.database.connect() as connection:
            connection.execute(
                "UPDATE toc_wallet_accounts SET available_micro=0,reserved_micro=200 WHERE account_id=?",
                (account_id,),
            )

        insufficient = client.post(
            path, headers=headers,
            json={"reason": "已核对供应商用量", "currentPassword": CURRENT_PASSWORD},
        )
        assert insufficient.status_code == 409
        assert insufficient.json()["error"]["code"] == "toc_wallet_balance_insufficient"
        with app.state.database.connect() as connection:
            assert connection.execute(
                "SELECT status FROM toc_usage_reservations WHERE id='reservation-review-1'"
            ).fetchone()[0] == "pending_review"
            assert connection.execute(
                "SELECT COUNT(*) FROM toc_wallet_ledger WHERE source_type='model_usage_review'"
            ).fetchone()[0] == 0

        def settle_error(expected_code: str) -> None:
            response = client.post(
                path, headers=headers,
                json={"reason": "检查核对边界", "currentPassword": CURRENT_PASSWORD},
            )
            assert response.status_code in {400, 404, 409, 500, 503}, response.text
            assert response.json()["error"]["code"] == expected_code

        with app.state.database.connect() as connection:
            connection.execute(
                "UPDATE toc_usage_reservations SET status='reserved',review_reason=NULL "
                "WHERE id='reservation-review-1'"
            )
        settle_error("toc_wallet_review_not_settleable")
        with app.state.database.connect() as connection:
            connection.execute(
                "UPDATE toc_usage_reservations SET status='pending_review',"
                "review_reason='actual_charge_exceeds_reservation',usage_id='missing-usage' "
                "WHERE id='reservation-review-1'"
            )
        settle_error("toc_wallet_review_usage_unavailable")
        with app.state.database.connect() as connection:
            connection.execute(
                "UPDATE toc_usage_reservations SET usage_id='usage-review-1',pricing_snapshot_json='{' "
                "WHERE id='reservation-review-1'"
            )
        settle_error("toc_wallet_review_usage_unknown")
        with app.state.database.connect() as connection:
            connection.execute(
                "UPDATE toc_usage_reservations SET pricing_snapshot_json=?,actual_micro=601 "
                "WHERE id='reservation-review-1'",
                (json.dumps({"rules": [
                    {"metric": "input_tokens", "dimension": "", "unitSize": 1_000_000,
                     "unitPriceMicros": 2_000_000},
                    {"metric": "output_tokens", "dimension": "", "unitSize": 1_000_000,
                     "unitPriceMicros": 8_000_000},
                ]}),),
            )
        settle_error("toc_wallet_review_amount_mismatch")
        with app.state.database.connect() as connection:
            connection.execute(
                "UPDATE toc_usage_reservations SET actual_micro=600,pricing_snapshot_json=? "
                "WHERE id='reservation-review-1'",
                (json.dumps({"rules": [
                    {"metric": "input_tokens", "dimension": "", "unitSize": 1_000_000,
                     "unitPriceMicros": 2_000_000},
                ]}),),
            )
        settle_error("toc_wallet_review_price_missing")
        with app.state.database.connect() as connection:
            connection.execute(
                "UPDATE toc_usage_reservations SET pricing_snapshot_json=? "
                "WHERE id='reservation-review-1'",
                (json.dumps({"rules": [
                    {"metric": "input_tokens", "dimension": "", "unitSize": 1_000_000,
                     "unitPriceMicros": 2_000_000},
                    {"metric": "output_tokens", "dimension": "", "unitSize": 0,
                     "unitPriceMicros": 8_000_000},
                ]}),),
            )
        settle_error("toc_wallet_review_price_invalid")
        with app.state.database.connect() as connection:
            connection.execute(
                "UPDATE toc_usage_reservations SET pricing_snapshot_json=? "
                "WHERE id='reservation-review-1'",
                (json.dumps({"rules": [
                    {"metric": "input_tokens", "dimension": "", "unitSize": 1_000_000,
                     "unitPriceMicros": 2_000_000},
                    {"metric": "output_tokens", "dimension": "", "unitSize": 1_000_000,
                     "unitPriceMicros": 8_000_000},
                ]}),),
            )

        grant = client.post(
            f"/api/internal/billing/toc/accounts/{account_id}/wallet/grants",
            headers=headers,
            json={
                "amountYuan": "0.001000", "sourceId": "review-topup-1",
                "reason": "补足已核对模型费用", "currentPassword": CURRENT_PASSWORD,
            },
        )
        assert grant.status_code == 200, grant.text

        settled = client.post(
            path, headers=headers,
            json={"reason": "已核对供应商成功用量，按受理时快照结算", "currentPassword": CURRENT_PASSWORD},
        )
        assert settled.status_code == 200, settled.text
        result = settled.json()["review"]
        assert result["status"] == "settled"
        assert result["actualYuan"] == "0.000600"
        assert result["wallet"] == {
            "availableMicros": "500", "availableYuan": "0.000500",
            "reservedMicros": "100", "reservedYuan": "0.000100",
        }
        assert result["reviewRequired"] is True
        with app.state.database.connect() as connection:
            assert connection.execute(
                "SELECT 1 FROM toc_wallet_freezes WHERE account_id=?", (account_id,)
            ).fetchone() is not None

        second_settled = client.post(
            f"{reviews_path}/reservation-review-2/settle", headers=headers,
            json={"reason": "核对第二条成功用量", "currentPassword": CURRENT_PASSWORD},
        )
        assert second_settled.status_code == 200, second_settled.text
        assert second_settled.json()["review"]["reviewRequired"] is False
        assert second_settled.json()["review"]["wallet"] == {
            "availableMicros": "0", "availableYuan": "0.000000",
            "reservedMicros": "0", "reservedYuan": "0.000000",
        }

        repeated = client.post(
            path, headers=headers,
            json={"reason": "重复请求应幂等", "currentPassword": CURRENT_PASSWORD},
        )
        assert repeated.status_code == 200, repeated.text
        with app.state.database.connect() as connection:
            reservation = connection.execute(
                "SELECT status,actual_micro FROM toc_usage_reservations WHERE id='reservation-review-1'"
            ).fetchone()
            charge = connection.execute(
                "SELECT amount_micro,available_delta_micro,reserved_delta_micro,actor_admin_id,usage_id "
                "FROM toc_wallet_ledger WHERE source_type='model_usage_review' AND source_id='reservation-review-1'"
            ).fetchall()
            freeze = connection.execute(
                "SELECT 1 FROM toc_wallet_freezes WHERE account_id=?", (account_id,)
            ).fetchone()
            audit_count = connection.execute(
                "SELECT COUNT(*) FROM admin_audit_logs WHERE action='toc.wallet.review.settle'"
            ).fetchone()[0]
        assert (reservation["status"], reservation["actual_micro"]) == ("settled", 600)
        assert len(charge) == 1
        assert tuple(charge[0])[:3] == (600, -500, -100)
        assert charge[0]["actor_admin_id"]
        assert charge[0]["usage_id"] == "usage-review-1"
        assert freeze is None
        assert audit_count == 2
