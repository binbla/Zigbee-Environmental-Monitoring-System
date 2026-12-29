import json

import pytest
from unittest.mock import patch
from urllib.error import HTTPError

from fastapi.testclient import TestClient
from zems.web.app import create_app
from zems.web.auth import require_user
from zems.config import Settings
from zems.web.ai import tools
from zems.web.ai.routes import chat_endpoint


def client(tmp_path):
    settings = Settings(database_url="postgresql+psycopg://u:p@localhost/db", ai_chat_url="http://localhost:9000/v1/chat/completions", ai_model="test")
    app = create_app(settings=settings, ai_settings_path=tmp_path / "ai.json")
    app.dependency_overrides[require_user] = lambda: {"role": "viewer"}
    return TestClient(app)


def test_status_chat_and_origin(tmp_path):
    c = client(tmp_path)
    assert c.get('/api/v1/ai/status').json() == {"enabled": True, "model": "test"}
    assert c.post('/api/v1/ai/chat', json={"messages": [{"role": "user", "content": "hello"}]}).status_code == 403
    with patch('zems.web.ai.routes.completion', return_value={"content": "hello"}):
        r = c.post('/api/v1/ai/chat', headers={"origin": "http://testserver"}, json={"messages": [{"role": "user", "content": "hello"}]})
    assert r.json() == {"message": "hello"}
    assert c.post('/api/v1/ai/chat', headers={"origin": "http://testserver"}, json={"messages": [{"role": "system", "content": "x"}]}).status_code == 422


def test_tools_reject_unknown_and_invalid():
    with pytest.raises(ValueError):
        tools.execute(None, 'sql', {})
    with pytest.raises(ValueError):
        tools.execute(None, 'history_summary', {'hours': 25})


def test_tool_round_limit(tmp_path):
    c = client(tmp_path)
    response = {"tool_calls": [{"id": "1", "type": "function", "function": {"name": "list_nodes", "arguments": "{}"}}]}
    with patch('zems.web.ai.routes.completion', return_value=response), patch('zems.web.ai.tools.execute', return_value='{}'):
        r = c.post('/api/v1/ai/chat', headers={"origin": "http://testserver"}, json={"messages": [{"role": "user", "content": "hello"}]})
    assert r.status_code == 502


def test_chat_consumes_read_only_tool_result(database, tmp_path):
    settings = Settings(database_url="postgresql+psycopg://u:p@localhost/db",
                        ai_chat_url="http://localhost:9000/v1/chat/completions", ai_model="test")
    app = create_app(settings=settings, engine=database, preferences_path=tmp_path / "web.json", ai_settings_path=tmp_path / "ai.json")
    app.dependency_overrides[require_user] = lambda: {"role": "viewer"}
    tool_call = {"id": "test-call", "type": "function",
                 "function": {"name": "realtime_summary", "arguments": "{}"}}
    with patch("zems.web.ai.routes.completion") as complete:
        def reply(settings, messages):
            if messages[-1]["role"] == "user":
                return {"role": "assistant", "tool_calls": [tool_call]}
            reply = messages[-1]
            assert reply["tool_call_id"] == "test-call"
            assert json.loads(reply["content"])["totals"]["devices"] == 0
            return {"content": "当前没有监测节点。"}

        complete.side_effect = reply
        response = TestClient(app).post(
            "/api/v1/ai/chat", headers={"origin": "http://testserver"},
            json={"messages": [{"role": "user", "content": "现在有多少监测节点？"}]},
        )
    assert response.json() == {"message": "当前没有监测节点。"}


def test_ai_settings_permissions_and_hot_reload(tmp_path):
    settings = Settings(database_url="postgresql+psycopg://u:p@localhost/db")
    path = tmp_path / "ai.json"
    app = create_app(settings=settings, ai_settings_path=path)
    app.dependency_overrides[require_user] = lambda: {"role": "viewer"}
    c = TestClient(app)
    assert c.get('/api/v1/ai/settings').status_code == 403
    app.dependency_overrides[require_user] = lambda: {"role": "admin"}
    assert c.get('/api/v1/ai/settings').json() == {"chat_url": "", "model": "", "key_configured": False, "system_prompt": "", "runtime": {"reasoning_effort": None, "temperature": None, "max_completion_tokens": None, "timeout_seconds": None}}
    data = {"chat_url": "http://localhost:9000/v1/chat/completions", "model": "m", "api_key": "dummy-secret"}
    assert c.put('/api/v1/ai/settings', json=data).status_code == 403
    headers = {"origin": "http://testserver"}
    result = c.put('/api/v1/ai/settings', headers=headers, json=data)
    assert result.json() == {"chat_url": data['chat_url'], "model": "m", "key_configured": True, "system_prompt": "", "runtime": {"reasoning_effort": None, "temperature": None, "max_completion_tokens": None, "timeout_seconds": None}}
    assert 'dummy-secret' not in result.text
    assert path.stat().st_mode & 0o777 == 0o600
    assert c.get('/api/v1/ai/status').json() == {"enabled": True, "model": "m"}
    with patch('zems.web.ai.routes.completion', return_value={"content": "ok"}) as complete:
        assert c.post('/api/v1/ai/chat', headers=headers, json={"messages": [{"role": "user", "content": "x"}]}).json() == {"message": "ok"}
        assert complete.call_args.args[0].settings.ai_model == 'm'
    data.pop('api_key')
    data['model'] = 'm2'
    assert c.put('/api/v1/ai/settings', headers=headers, json=data).json()['key_configured']
    assert c.get('/api/v1/ai/status').json()['model'] == 'm2'
    switched = {**data, "chat_url": "http://localhost:9001/v1/chat/completions"}
    assert c.put('/api/v1/ai/settings', headers=headers, json=switched).status_code == 422
    assert c.get('/api/v1/ai/settings').json()['chat_url'] == data['chat_url']
    for blank in ("", None):
        assert c.put('/api/v1/ai/settings', headers=headers, json={**data, "api_key": blank}).json()["key_configured"]
        assert c.put('/api/v1/ai/settings', headers=headers, json={**switched, "api_key": blank}).status_code == 422
        assert json.loads(path.read_text())["api_key"] == "dummy-secret"
    replacement = c.put('/api/v1/ai/settings', headers=headers, json={**switched, "api_key": "new-dummy-key"})
    assert replacement.status_code == 200 and "new-dummy-key" not in replacement.text
    assert json.loads(path.read_text())["api_key"] == "new-dummy-key"
    data.update(chat_url='', model='', api_key=None)
    assert c.put('/api/v1/ai/settings', headers=headers, json=data).json()['key_configured'] is True
    assert not c.get('/api/v1/ai/status').json()['enabled']
    assert c.post('/api/v1/ai/chat', headers=headers, json={"messages": [{"role": "user", "content": "x"}]}).status_code == 503
    assert create_app(settings=settings, ai_settings_path=path).state.ai_settings.describe()['model'] == ''
    assert c.put('/api/v1/ai/settings', headers=headers, json={"chat_url": "bad", "model": "x", "api_key": "dummy-secret"}).status_code == 422


@pytest.mark.parametrize(("configured", "expected"), [
    ("https://example.test/", "https://example.test/v1/chat/completions"),
    ("https://example.test/proxy/v1/", "https://example.test/proxy/v1/chat/completions"),
    ("https://example.test/v1/chat/completions", "https://example.test/v1/chat/completions"),
    ("https://example.test/custom", "https://example.test/custom"),
])
def test_chat_endpoint(configured, expected):
    assert chat_endpoint(configured) == expected


def test_upstream_error_uses_safe_hint(tmp_path):
    error = HTTPError("https://example.test/v1/chat/completions", 401, "provider secret response", None, None)
    with patch("zems.web.ai.routes.completion", side_effect=error):
        response = client(tmp_path).post(
            "/api/v1/ai/chat", headers={"origin": "http://testserver"},
            json={"messages": [{"role": "user", "content": "hello"}]},
        )
    assert response.status_code == 502
    assert response.json() == {"detail": "AI 服务认证失败，请检查 API Key。"}


def test_runtime_persistence_validation_and_legacy(tmp_path):
    settings = Settings(database_url="postgresql+psycopg://u:p@localhost/db")
    path = tmp_path / "ai.json"
    path.write_text(json.dumps({"chat_url": "http://localhost:9000", "model": "m", "api_key": "dummy"}))
    app = create_app(settings=settings, ai_settings_path=path)
    app.dependency_overrides[require_user] = lambda: {"role": "admin"}
    c = TestClient(app)
    headers = {"origin": "http://testserver"}
    base = {"chat_url": "http://localhost:9000", "model": "m"}
    assert all(value is None for value in c.get('/api/v1/ai/settings').json()['runtime'].values())
    runtime = {"reasoning_effort": "high", "temperature": 0.5, "max_completion_tokens": 100, "timeout_seconds": 30}
    assert c.put('/api/v1/ai/settings', headers=headers, json={**base, "runtime": runtime}).json()['runtime'] == runtime
    assert c.put('/api/v1/ai/settings', headers=headers, json=base).json()['runtime'] == runtime
    assert json.loads(path.read_text())['api_key'] == 'dummy'
    assert create_app(settings=settings, ai_settings_path=path).state.ai_settings.describe()['runtime'] == runtime
    for bad in [{"temperature": 2.1}, {"temperature": True}, {"max_completion_tokens": 1.5}, {"timeout_seconds": 181}, {"reasoning_effort": "bad"}, None]:
        assert c.put('/api/v1/ai/settings', headers=headers, json={**base, "runtime": bad}).status_code == 422
    replaced = c.put('/api/v1/ai/settings', headers=headers, json={**base, "runtime": {"temperature": 0}}).json()['runtime']
    assert replaced == {"reasoning_effort": None, "temperature": 0, "max_completion_tokens": None, "timeout_seconds": None}


def test_runtime_applies_to_every_tool_round_and_snapshot(tmp_path):
    c = client(tmp_path)
    app = c.app
    app.dependency_overrides[require_user] = lambda: {"role": "admin"}
    headers = {"origin": "http://testserver"}
    base = {"chat_url": "http://localhost:9000/v1/chat/completions", "model": "test"}
    runtime = {"reasoning_effort": "low", "temperature": 0.3, "max_completion_tokens": 42, "timeout_seconds": 33}
    assert c.put('/api/v1/ai/settings', headers=headers, json={**base, "runtime": runtime}).status_code == 200
    bodies, timeouts = [], []
    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self, size):
            answer = ({"tool_calls": [{"id": "1", "function": {"name": "list_nodes", "arguments": "{}"}}]}
                      if len(bodies) == 1 else {"content": "ok"})
            return json.dumps({"choices": [{"message": answer}]}).encode()
    def opened(request, timeout):
        bodies.append(json.loads(request.data))
        timeouts.append(timeout)
        if len(bodies) == 1:
            from zems.web.ai.settings import Change
            app.state.ai_settings.save(Change.model_validate({**base, "runtime": {"timeout_seconds": 1}}))
        return Response()
    with patch('zems.web.ai.routes.build_opener') as opener, patch('zems.web.ai.tools.execute', return_value='{}'):
        opener.return_value.open.side_effect = opened
        result = c.post('/api/v1/ai/chat', headers=headers, json={"messages": [{"role": "user", "content": "x"}]})
    assert result.json() == {"message": "ok"}
    assert timeouts == [33, 33]
    for body in bodies:
        assert all(body[k] == runtime[k] for k in ('reasoning_effort', 'temperature', 'max_completion_tokens'))
        assert 'timeout_seconds' not in body
    assert c.put('/api/v1/ai/settings', headers=headers, json={**base, "runtime": {}}).status_code == 200
    with patch('zems.web.ai.routes.build_opener') as opener:
        opener.return_value.open.return_value = Response()
        bodies.clear()
        # Avoid the configuration mutation in opened; inspect default timeout and payload directly.
        opener.return_value.open.side_effect = None
        c.post('/api/v1/ai/chat', headers=headers, json={"messages": [{"role": "user", "content": "x"}]})
        request = opener.return_value.open.call_args.args[0]
        assert opener.return_value.open.call_args.kwargs['timeout'] == 15
        assert not ({'reasoning_effort', 'temperature', 'max_completion_tokens', 'timeout_seconds'} & json.loads(request.data).keys())


def test_system_prompt_persists_and_applies_to_chat(tmp_path):
    c = client(tmp_path)
    app = c.app
    headers = {"origin": "http://testserver"}
    settings_url = "/api/v1/ai/settings"
    request = {"chat_url": "http://localhost:9000/v1/chat/completions", "model": "test"}
    prompt = "Use monitoring tools.\n  Keep answers concise."
    messages = [{"role": "user", "content": "What is the temperature?"}]
    assert c.put(settings_url, headers=headers, json={**request, "system_prompt": prompt}).status_code == 403
    app.dependency_overrides[require_user] = lambda: {"role": "admin"}
    assert c.get(settings_url).json()["system_prompt"] == ""
    assert c.put(settings_url, headers=headers, json={**request, "system_prompt": prompt}).json()["system_prompt"] == prompt
    assert c.put(settings_url, headers=headers, json=request).json()["system_prompt"] == prompt
    assert c.put(settings_url, headers=headers, json={**request, "system_prompt": "x" * 8001}).status_code == 422
    assert json.loads((tmp_path / "ai.json").read_text())["system_prompt"] == prompt
    assert "system_prompt" not in c.get("/api/v1/ai/status").json()
    with patch("zems.web.ai.routes.completion", return_value={"content": "ok"}) as complete:
        assert c.post("/api/v1/ai/chat", headers=headers, json={"messages": messages}).json() == {"message": "ok"}
        assert complete.call_args.args[1] == [{"role": "system", "content": prompt}, *messages]
        assert c.put(settings_url, headers=headers, json={**request, "system_prompt": "  "}).json()["system_prompt"] == ""
        assert c.post("/api/v1/ai/chat", headers=headers, json={"messages": messages}).json() == {"message": "ok"}
        assert complete.call_args.args[1] == messages


def test_new_point_tools_discovery_and_argument_validation():
    from zems.web.ai.tools import schemas

    registered = {schema["function"]["name"]: schema["function"]["parameters"] for schema in schemas()}
    assert {"list_monitoring_points", "get_point_readings", "analyze_point_history"} <= registered.keys()
    assert registered["get_point_readings"]["required"] == ["metric"]
    assert registered["analyze_point_history"]["additionalProperties"] is False
    for name, invalid in [
        ("list_monitoring_points", {"limit": 100}),
        ("get_point_readings", {"metric": "temperature", "probe_ids": ["unknown/id"]}),
        ("analyze_point_history", {"metric": "temperature", "hours": True}),
    ]:
        with pytest.raises(ValueError):
            tools.execute(None, name, invalid)


def test_tool_results_have_a_utf8_budget_across_calls(tmp_path):
    c = client(tmp_path)
    calls = [
        {"id": str(index), "type": "function", "function": {"name": "list_nodes", "arguments": "{}"}}
        for index in range(4)
    ]
    first = {"role": "assistant", "tool_calls": calls}
    reading = "温" * 5000
    received = []

    def upstream(config, messages):
        if not any(message["role"] == "tool" for message in messages):
            return first
        received.extend(message["content"] for message in messages if message["role"] == "tool")
        return {"content": "ok"}

    with patch("zems.web.ai.routes.completion", side_effect=upstream), patch(
        "zems.web.ai.tools.execute", return_value=reading,
    ):
        result = c.post(
            "/api/v1/ai/chat", headers={"origin": "http://testserver"},
            json={"messages": [{"role": "user", "content": "hello"}]},
        )
    assert result.json() == {"message": "ok"}
    assert len(received) == 4
    assert received[:2] == [reading, reading]
    assert all("limit reached" in result for result in received[2:])
    assert sum(len(result.encode("utf-8")) for result in received) <= 32 * 1024


def test_chat_summarizes_at_tool_round_limit(tmp_path):
    c = client(tmp_path)
    responses = []

    def model(config, messages, *, allow_tools=True):
        responses.append((messages.copy(), allow_tools))
        if allow_tools:
            return {"role": "assistant", "tool_calls": [
                {"id": f"call-{len(responses)}", "type": "function",
                 "function": {"name": "list_nodes", "arguments": "{}"}},
            ]}
        return {"role": "assistant", "content": "已检查在线节点，历史情况尚未核实。"}

    with patch("zems.web.ai.routes.completion", side_effect=model), patch(
        "zems.web.ai.routes.tools.execute", return_value='{"devices":[]}',
    ) as execute:
        result = c.post(
            "/api/v1/ai/chat", headers={"origin": "http://testserver"},
            json={"messages": [{"role": "user", "content": "你好，检查一下机房健康情况。"}]},
        )
    assert result.status_code == 200
    assert execute.call_count == 3
    messages, allow_tools = responses[-1]
    assert not allow_tools and messages[0]["role"] == "system"
    assert sum(message["role"] == "tool" for message in messages) == 3


def test_summary_request_disables_tools(tmp_path):
    from zems.web.ai.routes import completion

    config = client(tmp_path).app.state.ai_settings.snapshot()
    with patch("zems.web.ai.routes.build_opener") as opener:
        response = opener.return_value.open.return_value.__enter__.return_value
        response.read.return_value = b'{"choices":[{"message":{"content":"ok"}}]}'
        assert completion(config, [{"role": "user", "content": "hello"}], allow_tools=False) == {"content": "ok"}
    request = opener.return_value.open.call_args.args[0]
    assert json.loads(request.data)["tool_choice"] == "none"


def test_tool_trend_compacts_rows_without_losing_columns():
    from zems.web.ai.tools import TREND_COLUMNS, history_for_model

    bucket = dict(zip(TREND_COLUMNS, range(len(TREND_COLUMNS))))
    with patch("zems.web.ai.tools.point_history", return_value={"mode": "trend", "series": [{"buckets": [bucket]}]}):
        result = history_for_model(None, None)
    assert result["bucket_columns"] == TREND_COLUMNS
    assert dict(zip(result["bucket_columns"], result["series"][0]["buckets"][0])) == bucket
