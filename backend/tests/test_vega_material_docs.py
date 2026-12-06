"""Public material documentation describes the VOD retirement contract."""
from pathlib import Path


def test_client_docs_mark_legacy_resource_routes_retired():
    backend = Path(__file__).resolve().parents[1]
    material = (backend / "docs/client-api/vega-materials.md").read_text(encoding="utf-8")
    api = (backend / "CLIENT_API.md").read_text(encoding="utf-8")
    assert "410" in material and "legacy_vod_retired" in material
    assert "旧未完成任务" in material and "不再查询" in material
    assert "素材资源记录、任务记录、用量和账单保留" in material
    assert "已退役" in api and "/v1/vega/" in api
    assert "X-TC-Action" not in material
