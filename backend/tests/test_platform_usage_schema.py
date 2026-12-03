import sqlite3
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest

from app.database import Database
from app.platform_usage import platform_meter_is_active, record_platform_measurement


def _seed_usage(database):
    with database.connect() as connection:
        connection.execute("INSERT INTO projects(name,display_name) VALUES ('p','Project')")
        connection.execute("INSERT INTO api_keys(id,name,key_prefix,key_hash,project_name) VALUES ('key','key','test','hash','p')")
        connection.execute("INSERT INTO provider_channels(id,project_name,name,provider) VALUES ('ch','p','channel','deepseek')")
        connection.execute(
            "INSERT INTO inference_usage(id,request_id,api_key_id,project_name,model_alias,channel_id,status,input_tokens) "
            "VALUES ('usage','request','key','p','deepseek-v4-pro','ch','succeeded',123)"
        )


def test_upgrade_is_repeatable_and_preserves_supplier_usage(tmp_path):
    database = Database(tmp_path / "legacy.db")
    database.initialize()
    _seed_usage(database)
    with database.connect() as connection:
        connection.execute("DROP TABLE platform_usage_measurements")
        connection.execute("DROP INDEX idx_inference_usage_identity")
    database.initialize()
    database.initialize()
    with database.connect() as connection:
        assert connection.execute("SELECT input_tokens FROM inference_usage WHERE id='usage'").fetchone()[0] == 123
        assert connection.execute("SELECT COUNT(*) FROM platform_usage_measurements").fetchone()[0] == 0
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []


def test_failed_initialization_can_be_retried_without_losing_usage(tmp_path):
    database = Database(tmp_path / "legacy.db")
    database.initialize()
    _seed_usage(database)
    with database.connect() as connection:
        connection.execute("DROP TABLE platform_usage_measurements")
        connection.execute("CREATE TRIGGER fail_init BEFORE INSERT ON model_rate_settings BEGIN SELECT RAISE(ABORT, 'simulated migration failure'); END")
    with pytest.raises(sqlite3.IntegrityError):
        database.initialize()
    with database.connect() as connection:
        connection.execute("DROP TRIGGER fail_init")
    database.initialize()
    with database.connect() as connection:
        assert connection.execute("SELECT input_tokens FROM inference_usage WHERE id='usage'").fetchone()[0] == 123
        assert connection.execute("SELECT COUNT(*) FROM platform_usage_measurements").fetchone()[0] == 0


def test_rate_policy_month_upgrades_existing_billing_rows_without_repricing(tmp_path):
    database = Database(tmp_path / "legacy-billing.db")
    database.initialize()
    _seed_usage(database)
    with database.connect() as connection:
        connection.execute("ALTER TABLE billing_usage_items DROP COLUMN rate_policy_month")
        connection.execute("INSERT INTO billing_usage_items(id,source_type,source_id,api_key_id,project_name,model_alias,"
                           "usage_month,billing_month,occurred_at,status,net_amount_micros) VALUES "
                           "('item','relay','usage','key','p','deepseek-v4-pro','2026-01','2026-01',"
                           "'2026-01-10','rated',1234)")
    database.initialize()
    database.initialize()
    with database.connect() as connection:
        row = connection.execute("SELECT rate_policy_month,net_amount_micros FROM billing_usage_items WHERE id='item'").fetchone()
        assert tuple(row) == (None, 1234)


def test_platform_meter_cutover_is_selected_by_shanghai_request_start_month(tmp_path):
    database = Database(tmp_path / "cutover.db")
    database.initialize()
    assert not platform_meter_is_active(database, 1_798_700_000)
    with database.connect() as connection:
        connection.execute("INSERT INTO platform_meter_cutovers(effective_month) VALUES ('2027-01')")
    # 2026-12-31 16:00 UTC is already January in Asia/Shanghai.
    assert platform_meter_is_active(database, 1_798_732_800)
    assert not platform_meter_is_active(database, 1_798_732_799)
    assert not platform_meter_is_active(database, "invalid")


def test_measurement_identity_and_transaction_rollback(tmp_path):
    database = Database(tmp_path / "ledger.db")
    database.initialize()
    _seed_usage(database)
    sql = ("INSERT INTO platform_usage_measurements "
           "(usage_id,model_alias,channel_id,operation,status,metrics_json,meter_version,measurement_method) "
           "VALUES (?,?,?,?,?,?,?,?)")
    valid = ("usage", "deepseek-v4-pro", "ch", "chat", "complete", '{}', "v1", "tokenizer")
    with pytest.raises(sqlite3.IntegrityError):
        with database.connect() as connection:
            connection.execute(sql, ("usage", "deepseek-v4-pro", "wrong-channel", "chat", "complete", '{}', "v1", "tokenizer"))
    with pytest.raises(RuntimeError):
        with database.connect() as connection:
            connection.execute(sql, valid)
            raise RuntimeError("rollback")
    with database.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM platform_usage_measurements").fetchone()[0] == 0
        connection.execute(sql, valid)
    with pytest.raises(sqlite3.IntegrityError):
        with database.connect() as connection:
            connection.execute(sql, valid)


def test_platform_writer_replays_and_completes_pending_once(tmp_path):
    database = Database(tmp_path / "ledger.db")
    database.initialize()
    _seed_usage(database)
    base = dict(usage_id="usage", model_alias="deepseek-v4-pro", channel_id="ch", operation="chat",
                meter_version="text-v1", tokenizer_version="tok-v1", measurement_method="tokenizer")
    with database.connect() as connection:
        record_platform_measurement(connection, **base, metrics={}, pending_reason="unavailable")
        record_platform_measurement(connection, **base, metrics={}, pending_reason="unavailable")
        record_platform_measurement(connection, **base, metrics={"input_tokens": 5})
        record_platform_measurement(connection, **base, metrics={"input_tokens": 5})
        row = connection.execute("SELECT status,metrics_json,pending_reason FROM platform_usage_measurements").fetchone()
        assert tuple(row) == ("complete", '{"input_tokens":5}', None)
    with pytest.raises(ValueError, match="冲突"):
        with database.connect() as connection:
            record_platform_measurement(connection, **base, metrics={"input_tokens": 6})


def test_platform_writer_rejects_invalid_and_failed_usage(tmp_path):
    database = Database(tmp_path / "ledger.db")
    database.initialize()
    _seed_usage(database)
    base = dict(usage_id="usage", model_alias="deepseek-v4-pro", channel_id="ch", operation="chat",
                meter_version="text-v1", measurement_method="tokenizer")
    for invalid in (-1, float("nan"), float("inf"), True, 2**64, "not-a-number", "NaN", " 5"):
        with pytest.raises(ValueError):
            with database.connect() as connection:
                record_platform_measurement(connection, **base, metrics={"input_tokens": invalid})
    with database.connect() as connection:
        connection.execute("UPDATE inference_usage SET status='failed' WHERE id='usage'")
    with pytest.raises(ValueError, match="成功"):
        with database.connect() as connection:
            record_platform_measurement(connection, **base, metrics={"input_tokens": 5})


def test_pending_known_metrics_cannot_be_replaced(tmp_path):
    database = Database(tmp_path / "ledger.db")
    database.initialize()
    _seed_usage(database)
    base = dict(usage_id="usage", model_alias="deepseek-v4-pro", channel_id="ch", operation="chat",
                meter_version="text-v1", measurement_method="tokenizer")
    with database.connect() as connection:
        record_platform_measurement(connection, **base, metrics={"input_tokens": 5}, pending_reason="output_unknown")
    with pytest.raises(ValueError, match="冲突"):
        with database.connect() as connection:
            record_platform_measurement(connection, **base, metrics={"input_tokens": 6, "output_tokens": 1})
    with database.connect() as connection:
        record_platform_measurement(connection, **base, metrics={"input_tokens": 5, "output_tokens": 1})


def test_duration_precision_is_preserved_for_pricing(tmp_path):
    database = Database(tmp_path / "ledger.db")
    database.initialize()
    _seed_usage(database)
    with database.connect() as connection:
        record_platform_measurement(connection, usage_id="usage", model_alias="deepseek-v4-pro",
                                    channel_id="ch", operation="video", meter_version="video-v1",
                                    measurement_method="media_probe", metrics={"video_seconds": Decimal("5.125")})
        assert connection.execute("SELECT metrics_json FROM platform_usage_measurements").fetchone()[0] == '{"video_seconds":"5.125"}'


def test_decimal_metrics_round_trip_through_task_metadata_json(tmp_path):
    database = Database(tmp_path / "ledger.db")
    database.initialize()
    _seed_usage(database)
    with database.connect() as connection:
        record_platform_measurement(connection, usage_id="usage", model_alias="deepseek-v4-pro",
                                    channel_id="ch", operation="video", meter_version="video-v1",
                                    measurement_method="media_probe",
                                    metrics={"video_second:output": "5.125", "audio_second:input": "0"})
        row = connection.execute("SELECT metrics_json FROM platform_usage_measurements").fetchone()
        assert row[0] == '{"audio_second:input":"0","video_second:output":"5.125"}'


def test_concurrent_replays_create_only_one_measurement(tmp_path):
    database = Database(tmp_path / "ledger.db")
    database.initialize()
    _seed_usage(database)

    def submit(_):
        with database.connect() as connection:
            record_platform_measurement(connection, usage_id="usage", model_alias="deepseek-v4-pro",
                channel_id="ch", operation="chat", meter_version="text-v2", measurement_method="tokenizer",
                tokenizer_version="tok-v1", metrics={"input_tokens": 5, "output_tokens": 2})

    with ThreadPoolExecutor(max_workers=6) as executor:
        list(executor.map(submit, range(12)))
    with database.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM platform_usage_measurements").fetchone()[0] == 1
