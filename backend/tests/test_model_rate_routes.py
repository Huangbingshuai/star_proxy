import httpx

from test_provider_relay import provision, relay_client
from app.model_rate_limit import RateLimiter


def test_text_endpoints_share_bucket_and_reject_before_selecting_channel(tmp_path):
    calls = []
    def upstream(request):
        calls.append(request)
        return httpx.Response(200, json={'id': 'ok', 'choices': [], 'output': []})
    with relay_client(tmp_path) as client:
        _, secret, _ = provision(client, provider='volcengine_ark', alias='glm-5.2', upstream_model='ignored')
        relay = client.app.state.provider_relay
        client.app.state.model_rate.limiter = RateLimiter(clock=lambda: 0.0)
        relay.transport = httpx.MockTransport(upstream)
        relay.routing_random = lambda: 0.0
        headers = {'Authorization': 'Bearer ' + secret}
        for _ in range(5):
            response = client.post('/v1/chat/completions', headers=headers,
                                   json={'model': 'glm-5.2', 'messages': []})
            assert response.status_code == 200, response.text
        def forbidden_selection():
            raise AssertionError('over-limit requests must not select a channel')
        relay.routing_random = forbidden_selection
        response = client.post('/v1/responses', headers=headers, json={'model': 'glm-5.2', 'input': 'hi', 'stream': True})
        assert response.status_code == 429
        assert response.headers['retry-after'] == '1'
        assert response.json()['error']['code'] == 'model_rate_limited'
        assert len(calls) == 5


def test_embeddings_and_speech_requests_are_limited_before_upstream(tmp_path):
    calls = []
    def upstream(request):
        calls.append(request)
        return httpx.Response(200, json={'data': {'embedding': [0.1]}, 'usage': {}})
    with relay_client(tmp_path) as client:
        _, secret, _ = provision(client, provider='volcengine_ark', alias='doubao-embedding-vision', upstream_model='ignored')
        relay = client.app.state.provider_relay
        relay.transport = httpx.MockTransport(upstream)
        client.app.state.model_rate.limiter = RateLimiter(clock=lambda: 0.0)
        headers = {'Authorization': 'Bearer ' + secret}
        for _ in range(5):
            response = client.post('/v1/embeddings', headers=headers, json={'model': 'doubao-embedding-vision', 'input': 'a'})
            assert response.status_code == 200, response.text
        response = client.post('/v1/embeddings', headers=headers, json={'model': 'doubao-embedding-vision', 'input': 'a'})
        assert response.status_code == 429
        assert len(calls) == 5


def test_video_replay_is_rate_limited_after_model_disabled(tmp_path):
    requests = []
    def upstream(request):
        requests.append(request)
        return httpx.Response(200, json={'id': 'upstream-video'})
    with relay_client(tmp_path) as client:
        _, secret, channel = provision(client, provider='volcengine_ark', alias='doubao-seedance-2.0', upstream_model='ignored')
        relay = client.app.state.provider_relay
        relay.transport = httpx.MockTransport(upstream)
        now = [0.0]
        client.app.state.model_rate.limiter = RateLimiter(clock=lambda: now[0])
        headers = {'Authorization': 'Bearer ' + secret, 'Idempotency-Key': 'replay-example'}
        payload = {'model': 'doubao-seedance-2.0', 'content': [{'type': 'text', 'text': 'hello'}]}
        path = '/api/v3/contents/generations/tasks'
        first = client.post(path, headers=headers, json=payload)
        assert first.status_code == 200, first.text
        assert client.post(path, headers=headers, json=payload).status_code == 429
        relay.set_model_channel_group('relay_project', 'doubao-seedance-2.0',
                                      [{'channelId': channel['id'], 'weight': 1}], False, 1, 'admin')
        now[0] = 2.0
        replay = client.post(path, headers=headers, json=payload)
        assert replay.status_code == 200, replay.text
        assert replay.json() == first.json()
        assert len(requests) == 1


def test_image_rate_limit_applies_to_idempotent_replay(tmp_path):
    calls = []
    def upstream(request):
        calls.append(request)
        return httpx.Response(200, json={'created': 1, 'data': [{'url': 'https://example.com/image.png'}]})
    with relay_client(tmp_path) as client:
        _, secret, _ = provision(client, provider='volcengine_ark', alias='doubao-seedream-5.0-pro', upstream_model='ignored')
        client.app.state.provider_relay.transport = httpx.MockTransport(upstream)
        client.app.state.model_rate.limiter = RateLimiter(clock=lambda: 0.0)
        headers = {'Authorization': 'Bearer ' + secret, 'Idempotency-Key': 'image-1'}
        payload = {'model': 'doubao-seedream-5.0-pro', 'prompt': 'hello'}
        path = '/v1/images/generations'
        first = client.post(path, headers=headers, json=payload)
        assert first.status_code == 200, first.text
        assert client.post(path, headers=headers, json=payload).status_code == 200
        assert client.post(path, headers=headers, json=payload).status_code == 429
        assert len(calls) == 1


def test_video_query_uses_separate_bucket_and_preserves_ownership(tmp_path):
    def upstream(request):
        if request.method == 'POST':
            return httpx.Response(200, json={'id': 'upstream-video'})
        return httpx.Response(200, json={'status': 'running'})
    with relay_client(tmp_path) as client:
        _, secret, _ = provision(client, provider='volcengine_ark', alias='doubao-seedance-2.0', upstream_model='ignored')
        client.app.state.provider_relay.transport = httpx.MockTransport(upstream)
        client.app.state.model_rate.limiter = RateLimiter(clock=lambda: 0.0)
        headers = {'Authorization': 'Bearer ' + secret, 'Idempotency-Key': 'query-test'}
        base = '/api/v3/contents/generations/tasks'
        created = client.post(base, headers=headers, json={'model': 'doubao-seedance-2.0', 'content': [{'type': 'text', 'text': 'x'}]})
        assert created.status_code == 200, created.text
        path = base + '/' + created.json()['id']
        for _ in range(5):
            assert client.get(path, headers=headers).status_code == 200
        assert client.get(path, headers=headers).status_code == 429
        assert client.get(base + '/missing', headers=headers).status_code == 404


def test_transcription_replay_consumes_inference_tokens(tmp_path):
    calls = []
    def upstream(request):
        calls.append(request)
        return httpx.Response(200, headers={'x-api-status-code': '20000000'}, json={})
    with relay_client(tmp_path) as client:
        _, secret, _ = provision(client, provider='volcengine_speech', alias='doubao-seedasr-2.0', upstream_model='ignored')
        client.app.state.provider_relay.transport = httpx.MockTransport(upstream)
        client.app.state.model_rate.limiter = RateLimiter(clock=lambda: 0.0)
        headers = {'Authorization': 'Bearer ' + secret, 'Idempotency-Key': 'asr-one'}
        payload = {'model': 'doubao-seedasr-2.0', 'url': 'https://cdn.example/a.mp3'}
        for _ in range(2):
            response = client.post('/v1/audio/transcriptions', headers=headers, json=payload)
            assert response.status_code == 202, response.text
        assert client.post('/v1/audio/transcriptions', headers=headers, json=payload).status_code == 429
        assert len(calls) == 1
