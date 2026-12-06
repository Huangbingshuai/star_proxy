import json
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from app.platform_billing import platform_sales_measurements
from app.billing import BillingManager, current_month, previous_month
from app.database import Database
from app.platform_usage import record_platform_measurement


def _measurement(metrics, *, status="complete", method="platform_tokenizer", pending_reason=None):
    return {"status": status, "measurement_method": method, "metrics_json": json.dumps(metrics),
            "pending_reason": pending_reason}


def test_sales_use_platform_values_without_supplier_or_informational_totals():
    row = _measurement({"input_tokens": 5, "output_tokens": 3, "total_tokens": 8})
    row["provider_usage"] = {"input_tokens": 10000, "output_tokens": 20000}
    rules = [{"metric": "input_tokens", "dimension": ""}, {"metric": "output_tokens", "dimension": ""}]
    quantities, reason = platform_sales_measurements(row, rules)
    assert reason is None
    assert quantities == [("input_tokens", "", Decimal(5)), ("output_tokens", "", Decimal(3))]


def test_media_sales_preserve_decimal_and_dimensions():
    row = _measurement({"image:input": 2, "video_second:output:720p:video": "5.125"})
    rules = [{"metric": "image", "dimension": "input"},
             {"metric": "video_second", "dimension": "output:720p:video"}]
    assert platform_sales_measurements(row, rules) == ([("image", "input", Decimal(2)),
                                                       ("video_second", "output:720p:video", Decimal("5.125"))], None)


def test_video_sales_select_actual_dimension_without_charging_other_tiers():
    row = _measurement({"video_second:input": "2", "video_second:output:720p:video": "5.125"}, method="platform_media")
    rules = [{"metric": "video_second", "dimension": dimension} for dimension in
             ("input", "output:720p:no_video", "output:720p:video", "output:1080p:video")]
    assert platform_sales_measurements(row, rules) == ([("video_second", "input", Decimal(2)),
                                                        ("video_second", "output:720p:video", Decimal("5.125"))], None)
    assert platform_sales_measurements(row, rules[:-2])[1] == "sales_price_missing"


def test_video_sales_do_not_interpret_missing_output_as_zero():
    row = _measurement({"video_second:input": "2"}, method="platform_media")
    rules = [{"metric": "video_second", "dimension": "input"},
             {"metric": "video_second", "dimension": "output:720p:video"}]
    assert platform_sales_measurements(row, rules)[1] == "platform_usage_unknown"


@pytest.mark.parametrize("row,rules,reason", [
    (None, [{"metric": "input_tokens"}], "platform_usage_unknown"),
    (_measurement({}, method="shadow_tokenizer"), [{"metric": "input_tokens"}], "platform_usage_shadow"),
    (_measurement({}, status="pending", pending_reason="media_unavailable"), [{"metric": "image"}], "media_unavailable"),
    (_measurement({"input_tokens": 2}), [], "sales_price_missing"),
    (_measurement({"input_tokens": 2}), [{"metric": "cached_input_tokens"}], "platform_usage_unknown"),
    (_measurement({"input_tokens": 2}), [{"metric": "input_tokens"}, {"metric": "input_tokens"}], "sales_price_invalid"),
    (_measurement({"input_tokens": 2.5}), [{"metric": "input_tokens"}], "platform_usage_invalid"),
    (_measurement({"input_tokens": True}), [{"metric": "input_tokens"}], "platform_usage_invalid"),
    (_measurement({"input_tokens": "NaN"}), [{"metric": "input_tokens"}], "platform_usage_invalid"),
    (_measurement({"input_tokens": -1}), [{"metric": "input_tokens"}], "platform_usage_invalid"),
])
def test_missing_unverified_or_invalid_values_remain_pending(row, rules, reason):
    assert platform_sales_measurements(row, rules) == (None, reason)


def test_cutover_uses_only_final_platform_usage_and_keeps_old_bills(tmp_path):
    database = Database(tmp_path / "billing.db")
    database.initialize()
    database.create_project("p", "Project", "")
    database.create_api_key("key", "key", "prefix", "hash", "p")
    with database.connect() as connection:
        connection.execute("INSERT INTO provider_channels(id,project_name,name,provider) VALUES ('ch','p','channel','deepseek')")
        connection.execute("INSERT INTO project_billing_terms(id,project_name,effective_month,enabled,updated_by) VALUES ('terms','p','2026-01',1,'admin')")
        connection.execute("DELETE FROM billing_sales_rates WHERE model_alias='glm-5.2'")
        for metric in ("input_tokens", "output_tokens"):
            connection.execute("INSERT INTO billing_sales_rates(id,model_alias,metric,dimension,effective_month,unit_size,unit_price_micros,created_by) "
                               "VALUES (?, 'glm-5.2', ?, '', '2026-01', 1, 10, 'admin')", (metric, metric))
            connection.execute("INSERT INTO billing_sales_rates(id,model_alias,metric,dimension,effective_month,unit_size,unit_price_micros,created_by) "
                               "VALUES (?, 'glm-5.2', ?, '', '2026-02', 1, 20, 'admin')", (metric + "-new", metric))
            connection.execute("INSERT INTO billing_sales_rates(id,model_alias,metric,dimension,effective_month,unit_size,unit_price_micros,created_by) "
                               "VALUES (?, 'glm-5.2', ?, '', '2026-03', 1, 30, 'admin')", (metric + "-later", metric))
        connection.execute("INSERT INTO billing_sales_card_resets(model_alias,effective_month) VALUES ('glm-5.2','2026-02')")
        connection.execute("INSERT INTO billing_sales_card_resets(model_alias,effective_month) VALUES ('glm-5.2','2026-03')")
        for name, timestamp in (("old", "2026-01-15 12:00:00"), ("new", "2026-02-15 12:00:00"),
                                ("shadow", "2026-02-15 12:00:01"), ("missing", "2026-02-15 12:00:02"),
                                ("started-before", "2026-02-01 00:00:00"), ("task-before", "2026-02-01 00:00:00"),
                                ("platform-cross-month", "2026-03-01 00:00:00")):
            connection.execute("INSERT INTO inference_usage(id,request_id,api_key_id,project_name,model_alias,channel_id,status,input_tokens,output_tokens,created_at) "
                               "VALUES (?,?,'key','p','glm-5.2','ch','succeeded',100,10,?)", (name, name, timestamp))
        before = int(datetime(2026, 1, 31, 15, 59, tzinfo=timezone.utc).timestamp())
        connection.execute("UPDATE inference_usage SET meter_policy_started_at=? WHERE id='started-before'", (before,))
        february = int(datetime(2026, 2, 28, 15, 59, tzinfo=timezone.utc).timestamp())
        connection.execute("UPDATE inference_usage SET meter_policy_started_at=? WHERE id='platform-cross-month'", (february,))
        connection.execute("INSERT INTO provider_credentials(id,channel_id,secret_ciphertext,secret_hint) VALUES ('cred','ch','encrypted','hint')")
        connection.execute("INSERT INTO inference_tasks(id,api_key_id,project_name,model_alias,channel_id,credential_id,upstream_model,operation,status,request_hash,created_at) "
                           "VALUES ('task','key','p','glm-5.2','ch','cred','upstream','image','succeeded','hash',?)", (before,))
        connection.execute("UPDATE inference_usage SET task_id='task' WHERE id='task-before'")
        connection.execute("INSERT INTO platform_meter_cutovers(effective_month) VALUES ('2026-02')")
        for name, method in (("new", "platform_tokenizer"), ("shadow", "shadow_tokenizer"),
                             ("platform-cross-month", "platform_tokenizer")):
            record_platform_measurement(connection, usage_id=name, model_alias="glm-5.2", channel_id="ch",
                operation="chat", meter_version="text-v2", tokenizer_version="tok-v1", measurement_method=method,
                metrics={"input_tokens": 5, "output_tokens": 2, "total_tokens": 7})
    manager = BillingManager(database)
    with database.connect() as connection:
        manager._collect_sources(connection)
        manager._collect_sources(connection)
        items = {row["source_id"]: dict(row) for row in connection.execute("SELECT * FROM billing_usage_items")}
        assert items["old"]["net_amount_micros"] == 1100
        assert items["new"]["net_amount_micros"] == 140
        assert items["shadow"]["pending_reason"] == "platform_usage_shadow"
        assert items["missing"]["pending_reason"] == "platform_usage_unknown"
        assert items["started-before"]["net_amount_micros"] == 1100
        assert items["task-before"]["net_amount_micros"] == 1100
        assert items["platform-cross-month"]["net_amount_micros"] == 140
        assert items["platform-cross-month"]["rate_policy_month"] == "2026-02"
        assert len(items) == 7
        statement = manager._ensure_statement(connection, "p", "2026-01")
        connection.execute("UPDATE billing_usage_items SET statement_id=? WHERE source_id='old'", (statement["id"],))
        connection.execute("UPDATE billing_statements SET status='confirmed' WHERE id=?", (statement["id"],))
    with database.connect() as connection:
        connection.execute("UPDATE inference_usage SET input_tokens=500 WHERE id='old'")
        manager._collect_sources(connection)
        assert connection.execute("SELECT net_amount_micros FROM billing_usage_items WHERE source_id='old'").fetchone()[0] == 1100
    with pytest.raises(Exception, match="immutable"):
        with database.connect() as connection:
            connection.execute("DELETE FROM platform_meter_cutovers")


def test_late_platform_usage_is_idempotent_and_keeps_confirmed_bill(tmp_path):
    database = Database(tmp_path / "late.db")
    database.initialize()
    database.create_project("p", "Project", "")
    database.create_api_key("key", "key", "prefix", "hash", "p")
    old_month = previous_month(current_month())
    with database.connect() as connection:
        connection.execute("INSERT INTO provider_channels(id,project_name,name,provider) VALUES ('ch','p','channel','deepseek')")
        connection.execute("INSERT INTO project_billing_terms(id,project_name,effective_month,enabled,updated_by) VALUES ('terms','p','2020-01',1,'admin')")
        connection.execute("DELETE FROM billing_sales_rates WHERE model_alias='glm-5.2'")
        for metric in ("input_tokens", "output_tokens"):
            connection.execute("INSERT INTO billing_sales_rates(id,model_alias,metric,dimension,effective_month,unit_size,unit_price_micros,created_by) "
                               "VALUES (?, 'glm-5.2', ?, '', '2020-01', 1, 10, 'admin')", (metric, metric))
        connection.execute("INSERT INTO platform_meter_cutovers(effective_month) VALUES ('2020-01')")
        connection.execute("INSERT INTO billing_statements(id,statement_number,project_name,billing_month,status,total_micros) "
                           "VALUES ('confirmed','number','p',?,'confirmed',500)", (old_month,))
        connection.execute("INSERT INTO inference_usage(id,request_id,api_key_id,project_name,model_alias,channel_id,status,created_at) "
                           "VALUES ('late','late','key','p','glm-5.2','ch','succeeded',?)", (old_month + "-15 12:00:00",))
        record_platform_measurement(connection, usage_id="late", model_alias="glm-5.2", channel_id="ch",
            operation="chat", meter_version="text-v2", tokenizer_version="tok-v1", measurement_method="platform_tokenizer",
            metrics={"input_tokens": 5, "output_tokens": 2})
    manager = BillingManager(database)
    with database.connect() as connection:
        manager._collect_sources(connection)
        manager._collect_sources(connection)
        assert connection.execute("SELECT total_micros FROM billing_statements WHERE id='confirmed'").fetchone()[0] == 500
        adjustments = connection.execute("SELECT amount_micros FROM billing_adjustments WHERE adjustment_type='late_usage'").fetchall()
        assert [row[0] for row in adjustments] == [70]
