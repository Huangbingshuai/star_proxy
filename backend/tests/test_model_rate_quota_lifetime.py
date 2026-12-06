import asyncio
from types import SimpleNamespace

from starlette.requests import Request

from app.security import ApiPrincipal, ModelQuotaLifetimeMiddleware, acquire_model_quota
from test_quota_deep import direct_quota


def test_streaming_quota_is_held_until_asgi_application_finishes(tmp_path):
    db, quota, _ = direct_quota(tmp_path / 'quota.db', project_limit={'write_qpm': 10, 'max_concurrency': 1})
    seen = []
    async def app(scope, receive, send):
        request = Request(scope, receive=receive)
        await acquire_model_quota(request, ApiPrincipal('key-a', 'drama_prod'))
        await send({'type': 'http.response.start', 'status': 200, 'headers': []})
        seen.append(quota._concurrency[('project', 'drama_prod')])
        await send({'type': 'http.response.body', 'body': b'data: x\n\n', 'more_body': True})
        seen.append(quota._concurrency[('project', 'drama_prod')])
        await send({'type': 'http.response.body', 'body': b'', 'more_body': False})
    scope = {'type': 'http', 'method': 'POST', 'path': '/', 'headers': [],
             'app': SimpleNamespace(state=SimpleNamespace(quota=quota, database=db))}
    async def receive():
        return {'type': 'http.request', 'body': b''}
    async def send(_message):
        pass
    asyncio.run(ModelQuotaLifetimeMiddleware(app)(scope, receive, send))
    assert seen == [1, 1]
    assert quota._concurrency[('project', 'drama_prod')] == 0


def test_stream_failure_releases_concurrency_quota(tmp_path):
    import pytest
    db, quota, _ = direct_quota(tmp_path / 'quota.db', project_limit={'max_concurrency': 1})
    async def app(scope, receive, send):
        await acquire_model_quota(Request(scope, receive=receive), ApiPrincipal('key-a', 'drama_prod'))
        raise RuntimeError('client disconnected')
    scope = {'type': 'http', 'method': 'POST', 'path': '/', 'headers': [],
             'app': SimpleNamespace(state=SimpleNamespace(quota=quota, database=db))}
    async def receive(): return {'type': 'http.request', 'body': b''}
    async def send(_message): pass
    with pytest.raises(RuntimeError):
        asyncio.run(ModelQuotaLifetimeMiddleware(app)(scope, receive, send))
    assert quota._concurrency[('project', 'drama_prod')] == 0
