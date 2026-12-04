import json
import sqlite3
from collections import Counter
from pathlib import Path

from app.billing import BillingManager
from app.database import BUILTIN_MODEL_CATALOG, Database
from app.maxmodel_catalog import (
    MANUFACTURER_KEYS,
    MAXMODEL_ALIBABA_MODEL_IDS,
    MAXMODEL_MANUFACTURERS,
    MAXMODEL_MODEL_CATALOG,
    MAXMODEL_SNAPSHOT,
)
from app.aliyun_bailian_catalog import ALIYUN_BAILIAN_MODELS, ALIYUN_BAILIAN_MODEL_IDS
from app.platform_meter_readiness import catalog_operations, platform_operation_ready
from app.platform_meter_registry import get_meter_rule
from app.provider_relay import _model_manufacturer, _model_providers


SNAPSHOT = Path(__file__).parents[1] / "app" / "model_catalog" / "maxmodel-2026-12-04.json"
EXPECTED_ENDPOINTS = {
    "chat": "/v1/chat/completions",
    "responses": "/v1/responses",
    "image": "/v1/images/generations",
    "video": "/v1/video/generations",
    "embedding": "/v1/embeddings",
    "tts": "/v1/audio/speech",
    "transcription": "/v1/audio/transcriptions",
}
EXPECTED_GROUPS = {
    "Anthropic", "DeepSeek", "Google", "OpenAI", "xAI",
    "字节跳动", "智谱", "百度", "阿里巴巴",
}


def test_versioned_maxmodel_snapshot_has_complete_unique_supported_entries():
    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    models = snapshot["models"]

    assert snapshot["updated_at"] == 1796313611
    assert snapshot["count"] == len(models) == 113
    assert snapshot["endpoint_paths"] == EXPECTED_ENDPOINTS
    assert set(model["group"] for model in models) == EXPECTED_GROUPS
    assert len({model["id"] for model in models}) == len(models)

    for model in models:
        assert {"id", "name", "group", "capabilities", "endpoint"} <= model.keys()
        assert isinstance(model["id"], str) and model["id"].strip()
        assert isinstance(model["name"], str) and model["name"].strip()
        assert isinstance(model["group"], str) and model["group"].strip()
        assert model["endpoint"] in EXPECTED_ENDPOINTS
        assert isinstance(model["capabilities"], list)
        assert all(isinstance(capability, str) and capability for capability in model["capabilities"])
        assert "params" not in model or isinstance(model["params"], dict)

    assert Counter(model["endpoint"] for model in models) == {
        "chat": 89, "image": 8, "embedding": 5, "responses": 5,
        "tts": 3, "transcription": 2, "video": 1,
    }


def test_all_snapshot_models_are_registered_with_endpoint_capabilities_and_manufacturer():
    catalog = {row[0]: row for row in MAXMODEL_MODEL_CATALOG}
    builtin_aliases = {row[0] for row in BUILTIN_MODEL_CATALOG}

    assert len(MAXMODEL_MODEL_CATALOG) == MAXMODEL_SNAPSHOT["count"]
    assert set(catalog) == {model["id"] for model in MAXMODEL_SNAPSHOT["models"]}
    assert set(catalog) <= builtin_aliases
    assert set(MAXMODEL_MANUFACTURERS) == set(catalog)
    for model in MAXMODEL_SNAPSHOT["models"]:
        alias = model["id"]
        row = catalog[alias]
        assert row[2] == "maxmodel"
        assert row[3] == {
            "chat": "text", "responses": "text", "image": "image", "video": "video",
            "embedding": "embedding", "tts": "audio", "transcription": "audio",
        }[model["endpoint"]]
        assert row[6]["maxmodelEndpoint"] == model["endpoint"]
        assert row[6]["maxmodelDirectoryCapabilities"] == model["capabilities"]
        assert _model_manufacturer(alias) == MANUFACTURER_KEYS[model["group"]]
        assert "maxmodel" in _model_providers(alias, row[2])


def test_aliyun_bailian_provider_set_exactly_matches_maxmodel_alibaba_group():
    expected = {
        "qwen3.7-max", "qwen3.7-plus", "qwen3.8-flash", "qwen3.8-max",
        "qwen3-coder-flash", "qwen3-vl-plus", "qwen-flash", "qwen-max", "qwen-plus",
        "text-embedding-v3", "text-embedding-v4",
    }
    maxmodel_alibaba = {model["id"] for model in MAXMODEL_SNAPSHOT["models"] if model["group"] == "阿里巴巴"}
    actual = {
        alias for alias in MAXMODEL_MANUFACTURERS
        if "aliyun_bailian" in _model_providers(alias, "maxmodel")
    }

    assert len(maxmodel_alibaba) == 15
    assert set(MAXMODEL_ALIBABA_MODEL_IDS) == maxmodel_alibaba
    assert set(ALIYUN_BAILIAN_MODEL_IDS) == expected
    assert actual == expected
    assert not (expected & {"qwen-image-edit", "qwen-image-max", "qwen-image-plus", "qwen-turbo"})


def test_aliyun_bailian_catalog_has_verified_api_capabilities_and_region_gates():
    assert set(ALIYUN_BAILIAN_MODELS) == {
        "qwen3.7-max", "qwen3.7-plus", "qwen3.8-flash", "qwen3.8-max",
        "qwen3-coder-flash", "qwen3-vl-plus", "qwen-flash", "qwen-max", "qwen-plus",
        "text-embedding-v3", "text-embedding-v4",
    }
    assert ALIYUN_BAILIAN_MODELS["qwen3.8-max"]["capabilities"] == {
        "chat": True, "responses": True, "stream": True, "imageInput": True, "maxInputImages": 1,
    }
    assert ALIYUN_BAILIAN_MODELS["qwen3.7-max"]["capabilities"].get("imageInput") is not True
    assert "responses" not in ALIYUN_BAILIAN_MODELS["qwen3-vl-plus"]["capabilities"]
    assert ALIYUN_BAILIAN_MODELS["qwen3-vl-plus"]["capabilities"]["imageInput"] is True
    assert ALIYUN_BAILIAN_MODELS["text-embedding-v4"]["capabilities"] == {"embeddings": True}
    assert ALIYUN_BAILIAN_MODELS["qwen-max"]["regions"] == ("cn-beijing",)
    assert "eu-central-1" not in ALIYUN_BAILIAN_MODELS["text-embedding-v3"]["regions"]


def test_catalog_seed_does_not_create_project_model_bindings(tmp_path: Path):
    database = Database(tmp_path / "catalog.sqlite3")
    database.initialize()

    with database.connect() as connection:
        rows = connection.execute(
            "SELECT alias,enabled FROM model_catalog WHERE alias IN (%s)" % ",".join("?" for _ in MAXMODEL_MANUFACTURERS),
            tuple(MAXMODEL_MANUFACTURERS),
        ).fetchall()
        bindings = connection.execute(
            "SELECT COUNT(*) FROM project_model_bindings WHERE model_alias IN (%s)" % ",".join("?" for _ in MAXMODEL_MANUFACTURERS),
            tuple(MAXMODEL_MANUFACTURERS),
        ).fetchone()[0]

    assert len(rows) == 113
    assert all(row["enabled"] == 1 for row in rows)
    assert bindings == 0


def test_snapshot_operations_have_meter_rules_but_no_default_sale_prices(tmp_path: Path):
    database = Database(tmp_path / "meter-readiness.sqlite3")
    database.initialize()
    billing = BillingManager(database)
    sales_placeholders = ",".join("?" for _ in MAXMODEL_MANUFACTURERS)

    with database.connect() as connection:
        sales_rate_count = connection.execute(
            f"SELECT COUNT(*) FROM billing_sales_rates WHERE model_alias IN ({sales_placeholders})",
            tuple(MAXMODEL_MANUFACTURERS),
        ).fetchone()[0]

    for alias, _, _, modality, protocol, _, capabilities in MAXMODEL_MODEL_CATALOG:
        model_operations = catalog_operations({
            "alias": alias, "modality": modality, "protocol": protocol, "capabilities": capabilities,
        })
        assert model_operations
        for operation in model_operations:
            assert get_meter_rule(alias, operation) is not None
            assert not platform_operation_ready(billing, alias, operation, "2026-12")

    assert sales_rate_count == 0


def test_legacy_maxmodel_channel_migration_is_one_time_and_preserves_history(tmp_path: Path):
    database = Database(tmp_path / "legacy.sqlite3")
    database.initialize()
    migration = "maxmodel-existing-channels-history-v1"

    with database.connect() as connection:
        connection.execute("DELETE FROM app_migrations WHERE id=?", (migration,))
        connection.execute("INSERT INTO projects(name,display_name) VALUES ('legacy-project','Legacy')")
        connection.execute(
            "INSERT INTO api_keys(id,name,key_prefix,key_hash,project_name) VALUES ('key','Key','vap_live_x','hash','legacy-project')"
        )
        connection.execute(
            "INSERT INTO provider_channels(id,project_name,name,provider,status) VALUES ('legacy-channel','legacy-project','Old','maxmodel','active')"
        )
        connection.execute(
            "INSERT INTO provider_credentials(id,channel_id,secret_ciphertext,secret_hint) VALUES ('legacy-credential','legacy-channel','ciphertext','secret…hint')"
        )
        connection.execute(
            "INSERT INTO inference_tasks(id,api_key_id,project_name,model_alias,channel_id,credential_id,upstream_model,operation,status,request_hash,created_at) "
            "VALUES ('legacy-task','key','legacy-project','gpt-image-2','legacy-channel','legacy-credential','gpt-image-2','image','succeeded','hash',1)"
        )
        connection.execute(
            "INSERT INTO inference_usage(id,request_id,task_id,api_key_id,project_name,model_alias,channel_id,status,generated_images) "
            "VALUES ('legacy-usage','legacy-request','legacy-task','key','legacy-project','gpt-image-2','legacy-channel','succeeded',1)"
        )
        connection.execute(
            "INSERT INTO billing_statements(id,statement_number,project_name,billing_month,status,total_micros) "
            "VALUES ('legacy-bill','LEGACY-1','legacy-project','2025-01','confirmed',300000)"
        )
        connection.execute(
            "INSERT INTO billing_usage_items(id,source_type,source_id,api_key_id,project_name,model_alias,usage_month,billing_month,occurred_at,status,net_amount_micros,statement_id) "
            "VALUES ('legacy-item','relay','legacy-usage','key','legacy-project','gpt-image-2','2025-01','2025-01','2025-01-01','rated',300000,'legacy-bill')"
        )
        connection.execute("ALTER TABLE provider_channels DROP COLUMN legacy_retired_at")

    database.initialize()
    database.initialize()
    with database.connect() as connection:
        channel = connection.execute(
            "SELECT status,legacy_retired_at FROM provider_channels WHERE id='legacy-channel'"
        ).fetchone()
        assert channel["status"] == "disabled"
        assert channel["legacy_retired_at"]
        assert tuple(connection.execute(
            "SELECT channel_id,credential_id FROM inference_tasks WHERE id='legacy-task'"
        ).fetchone()) == ("legacy-channel", "legacy-credential")
        assert connection.execute(
            "SELECT channel_id FROM inference_usage WHERE id='legacy-usage'"
        ).fetchone()[0] == "legacy-channel"
        assert tuple(connection.execute(
            "SELECT status,total_micros FROM billing_statements WHERE id='legacy-bill'"
        ).fetchone()) == ("confirmed", 300000)
        assert tuple(connection.execute(
            "SELECT source_id,net_amount_micros FROM billing_usage_items WHERE id='legacy-item'"
        ).fetchone()) == ("legacy-usage", 300000)
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        connection.execute(
            "INSERT INTO provider_channels(id,project_name,name,provider,status) VALUES ('new-channel','legacy-project','New','maxmodel','active')"
        )

    database.initialize()
    restored_path = tmp_path / "restored.sqlite3"
    with database.connect() as source, sqlite3.connect(restored_path) as destination:
        source.backup(destination)
    Database(restored_path).initialize()
    with Database(restored_path).connect() as connection:
        new_channel = connection.execute(
            "SELECT status,legacy_retired_at FROM provider_channels WHERE id='new-channel'"
        ).fetchone()
        assert tuple(new_channel) == ("active", None)
        assert connection.execute(
            "SELECT COUNT(*) FROM billing_usage_items WHERE id='legacy-item' AND net_amount_micros=300000"
        ).fetchone()[0] == 1
