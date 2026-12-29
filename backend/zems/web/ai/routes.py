import json
from typing import Literal
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request as URLRequest, build_opener

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from ..auth import require_origin, require_user
from ..preferences import admin
from . import tools
from .settings import Change, Snapshot

router = APIRouter(prefix="/api/v1/ai", dependencies=[Depends(require_user)])


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class Chat(BaseModel):
    model_config = ConfigDict(extra="forbid")
    messages: list[Message] = Field(min_length=1, max_length=20)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def chat_endpoint(url: str) -> str:
    path = urlsplit(url).path.rstrip("/")
    if not path:
        return url.rstrip("/") + "/v1/chat/completions"
    if path.endswith("/v1"):
        return url.rstrip("/") + "/chat/completions"
    return url


def completion(config: Snapshot, messages, *, allow_tools=True):
    settings = config.settings
    data = {"model": settings.ai_model, "messages": messages, "tools": tools.schemas()}
    data.update(config.runtime.model_dump(exclude_none=True, exclude={"timeout_seconds"}))
    if not allow_tools:
        data["tool_choice"] = "none"
    payload = json.dumps(data, ensure_ascii=False).encode()
    headers = {"Content-Type": "application/json"}
    if settings.ai_api_key:
        headers["Authorization"] = "Bearer " + settings.ai_api_key.get_secret_value()
    req = URLRequest(chat_endpoint(settings.ai_chat_url), data=payload, headers=headers, method="POST")
    with build_opener(NoRedirect()).open(req, timeout=config.runtime.timeout_seconds or 15) as response:
        body = response.read(262145)
    if len(body) > 262144:
        raise ValueError("response too large")
    return json.loads(body)["choices"][0]["message"]


@router.get("/status")
def status(request: Request):
    settings = request.app.state.ai_settings.current
    enabled = bool(settings.ai_chat_url and settings.ai_model)
    return {"enabled": enabled, "model": settings.ai_model if enabled else None}


MAX_MODEL_ROUNDS = 4
MAX_CALLS_PER_ROUND = 4
MAX_TOOL_RESULTS_BYTES = 32 * 1024
MAX_TOOL_RESULT_BYTES = 16 * 1024
TOOL_RESULT_LIMIT = '{"error":"Tool result limit reached. Use fewer points, a shorter range, or summarize existing results."}'
RESULT_LIMIT_BYTES = len(TOOL_RESULT_LIMIT.encode("utf-8"))
SUMMARY_INSTRUCTION = (
    "Tool execution is finished for this answer. Summarize the available tool results in the user's language. "
    "Clearly identify any unavailable checks or tool errors, and do not invent readings or conclusions."
)


def summary_messages(messages):
    if messages[0]["role"] == "system":
        instruction = messages[0]["content"] + "\n\n" + SUMMARY_INSTRUCTION
        return [{"role": "system", "content": instruction}, *messages[1:]]
    return [{"role": "system", "content": SUMMARY_INSTRUCTION}, *messages]


def tool_result(request, function, budget):
    if budget <= RESULT_LIMIT_BYTES:
        return TOOL_RESULT_LIMIT
    arguments = function.get("arguments")
    if not isinstance(arguments, str) or len(arguments.encode("utf-8")) > 8192:
        return '{"error":"Tool arguments must be a JSON object within the size limit."}'
    try:
        parsed = json.loads(arguments)
    except ValueError:
        return '{"error":"Tool arguments must be a valid JSON object."}'
    try:
        result = tools.execute(request, function.get("name"), parsed)
    except ValueError as error:
        result = json.dumps({"error": str(error)[:200]}, ensure_ascii=False)
    if len(result.encode("utf-8")) > min(budget, MAX_TOOL_RESULT_BYTES):
        return TOOL_RESULT_LIMIT
    return result


@router.post("/chat")
def chat(request: Request, body: Chat):
    require_origin(request)
    config = request.app.state.ai_settings.snapshot()
    if not config.settings.ai_chat_url or not config.settings.ai_model:
        raise HTTPException(503, "AI 未配置")
    messages = [m.model_dump() for m in body.messages]
    if sum(len(m["content"]) for m in messages) > 16000:
        raise HTTPException(422, "对话过长")
    if config.system_prompt:
        messages.insert(0, {"role": "system", "content": config.system_prompt})
    remaining_bytes = MAX_TOOL_RESULTS_BYTES
    remaining_calls = (MAX_MODEL_ROUNDS - 1) * MAX_CALLS_PER_ROUND
    try:
        for round_number in range(MAX_MODEL_ROUNDS):
            final_round = round_number == MAX_MODEL_ROUNDS - 1
            if final_round:
                answer = completion(config, summary_messages(messages), allow_tools=False)
            else:
                answer = completion(config, messages)
            calls = answer.get("tool_calls") or []
            if not calls:
                content = answer.get("content")
                if not isinstance(content, str) or not content or len(content) > 16000:
                    raise ValueError("invalid answer")
                return {"message": content}
            if final_round:
                raise HTTPException(502, "模型在总结阶段仍请求工具，未能生成最终回复。请缩小查询范围后重试。")
            if len(calls) > MAX_CALLS_PER_ROUND:
                raise HTTPException(502, "模型单轮请求的工具过多。请缩小查询范围后重试。")
            messages.append(answer)
            for call in calls:
                remaining_calls -= 1
                budget = remaining_bytes - remaining_calls * RESULT_LIMIT_BYTES
                result = tool_result(request, call["function"], budget)
                remaining_bytes -= len(result.encode("utf-8"))
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})
    except HTTPError as error:
        detail = {
            400: "AI 服务拒绝请求，请检查模型是否支持 Chat Completions 和工具调用。",
            401: "AI 服务认证失败，请检查 API Key。",
            403: "AI 服务拒绝访问，请检查 API Key 权限。",
            404: "AI 服务未找到对话端点或模型，请检查设置。",
            429: "AI 服务触发限流或额度限制，请稍后重试。",
        }.get(error.code, f"AI 服务返回 HTTP {error.code}，请稍后重试。")
        raise HTTPException(502, detail) from None
    except (URLError, OSError):
        raise HTTPException(502, "无法连接 AI 服务，请检查端点和网络。") from None
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise HTTPException(502, "AI 服务未返回可用回复，请检查模型和工具调用支持。") from None


@router.get("/settings", dependencies=[Depends(admin)])
def read_settings(request: Request):
    return request.app.state.ai_settings.describe()


@router.put("/settings", dependencies=[Depends(admin)])
async def update_settings(request: Request):
    require_origin(request)
    try:
        body = Change.model_validate(await request.json())
    except (ValueError, TypeError):
        raise HTTPException(422, "AI 设置无效") from None
    try:
        return await run_in_threadpool(request.app.state.ai_settings.save, body)
    except ValueError:
        raise HTTPException(422, "更换端点时请输入新端点的 API Key") from None
    except OSError:
        raise HTTPException(500, "无法保存 AI 设置") from None
