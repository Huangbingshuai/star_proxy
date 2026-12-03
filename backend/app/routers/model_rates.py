"""Business-administrator controls for model rate limits."""
from typing import Any

from fastapi import APIRouter, Body, Request

from ..errors import ApiError
from ..model_rate_limit import canonical_model, rate_policy
from ..security import BusinessAdminDependency

router = APIRouter(prefix='/api/internal/model-rate', tags=['模型限流'])


def audit_context(request, admin):
    return {'actor_id': admin.id, 'source_ip': request.client.host if request.client else None,
            'user_agent': request.headers.get('user-agent')}


@router.get('/settings')
def get_settings(request: Request, admin: BusinessAdminDependency):
    with request.app.state.database.connect() as c:
        rows = c.execute('SELECT o.api_key_id AS keyId,k.project_name AS projectName,o.model_alias AS model,'
                         'o.operation,o.qps FROM model_rate_overrides o JOIN api_keys k ON k.id=o.api_key_id '
                         'ORDER BY k.project_name,o.api_key_id,o.model_alias,o.operation').fetchall()
    with request.app.state.database.connect() as c:
        keys = c.execute("SELECT id,key_prefix AS keyPrefix,name,project_name AS projectName,status FROM api_keys "
                         "WHERE deleted_at IS NULL ORDER BY project_name,name").fetchall()
        models = c.execute("SELECT alias AS model,display_name AS displayName,modality FROM model_catalog "
                           "WHERE enabled=1 ORDER BY modality,alias").fetchall()
    model_items = [dict(row) for row in models]
    for item in model_items:
        item['limits'] = {
            'inference': dict(zip(('defaultQps', 'maxQps'), rate_policy(item['model'], item['modality'], 'inference'))),
            'query': {'defaultQps': 5, 'maxQps': 20},
            'cancel': {'defaultQps': 2, 'maxQps': 20},
        }
    return {'enabled': request.app.state.model_rate.settings.enabled(), 'overrides': [dict(row) for row in rows],
            'keys': [dict(row) for row in keys], 'models': model_items}


@router.get('/monitor')
def get_monitor(request: Request, _: BusinessAdminDependency, project: str | None = None,
                key: str | None = None, model: str | None = None):
    if any(value is not None and (not value or len(value) > 128) for value in (project, key, model)):
        raise ApiError('监控筛选值无效', 422, 'model_rate_invalid')
    return request.app.state.model_rate.monitor.query(project=project, key=key, model=model)


@router.put('/settings')
def update_settings(request: Request, admin: BusinessAdminDependency, body: dict[str, Any] = Body(...)):
    enabled = body.get('enabled')
    if set(body) != {'enabled'} or type(enabled) is not bool:
        raise ApiError('enabled必须为布尔值', 422, 'model_rate_invalid')
    request.app.state.model_rate.set_enabled(enabled, actor=admin.username, audit_context=audit_context(request, admin))
    return {'enabled': enabled}


@router.put('/override')
def update_override(request: Request, admin: BusinessAdminDependency, body: dict[str, Any] = Body(...)):
    if set(body) != {'keyId', 'model', 'operation', 'qps'}:
        raise ApiError('限流配置字段无效', 422, 'model_rate_invalid')
    key_id, alias, operation, qps = (body[name] for name in ('keyId', 'model', 'operation', 'qps'))
    if not all(isinstance(x, str) and x for x in (key_id, alias, operation)):
        raise ApiError('限流配置字段无效', 422, 'model_rate_invalid')
    alias = canonical_model(alias)
    with request.app.state.database.connect() as c:
        key = c.execute('SELECT id FROM api_keys WHERE id=? AND deleted_at IS NULL', (key_id,)).fetchone()
        model = c.execute('SELECT modality FROM model_catalog WHERE alias=?', (alias,)).fetchone()
    if not key or not model:
        raise ApiError('Key或模型不存在', 404, 'model_rate_target_not_found')
    try:
        request.app.state.model_rate.set_override(key_id, alias, model['modality'], operation, qps,
                                                  actor=admin.username, audit_context=audit_context(request, admin))
    except ValueError as error:
        raise ApiError('限流值或操作超出允许范围', 422, 'model_rate_invalid') from error
    return {'keyId': key_id, 'model': alias, 'operation': operation, 'qps': qps}
