import json
import os
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ...config import Settings


class Runtime(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    reasoning_effort: Literal["none", "minimal", "low", "medium", "high", "xhigh"] | None = None
    temperature: float | None = Field(default=None, ge=0, le=2, allow_inf_nan=False)
    max_completion_tokens: int | None = Field(default=None, ge=1, le=131072)
    timeout_seconds: int | None = Field(default=None, ge=1, le=180)


@dataclass(frozen=True)
class Snapshot:
    settings: Settings
    runtime: Runtime
    system_prompt: str


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    chat_url: str = Field(max_length=2048)
    model: str = Field(max_length=256)
    api_key: str | None = Field(default=None, max_length=4096)
    runtime: Runtime = Field(default_factory=Runtime)
    system_prompt: str = Field(default="", max_length=8000)

    @model_validator(mode="after")
    def validate_values(self):
        if bool(self.chat_url) != bool(self.model) or (self.model and not self.model.strip()):
            raise ValueError("URL 和模型必须同时填写或同时为空")
        Settings.validate_ai_url(self.chat_url)
        return self


class AISettings:
    def __init__(self, defaults, path):
        self.path = Path(path)
        self.lock = Lock()
        self.current = defaults
        self.runtime = Runtime()
        self.system_prompt = ""
        try:
            data = json.loads(self.path.read_text())
        except FileNotFoundError:
            return
        change = Change.model_validate(data)
        self.current = self._apply(defaults, change, from_disk=True)
        self.runtime = change.runtime
        self.system_prompt = change.system_prompt if change.system_prompt.strip() else ""

    @staticmethod
    def _apply(current, change, *, from_disk=False):
        data = current.model_dump()
        data.update(ai_chat_url=change.chat_url or None, ai_model=change.model or None)
        # A stored null can override an environment default from an older release.
        if change.api_key or (from_disk and "api_key" in change.model_fields_set):
            data["ai_api_key"] = change.api_key or None
        return Settings.model_validate(data)

    def snapshot(self):
        with self.lock:
            return Snapshot(self.current, self.runtime, self.system_prompt)

    @staticmethod
    def _describe(current, runtime, system_prompt):
        return {"chat_url": current.ai_chat_url or "", "model": current.ai_model or "",
                "key_configured": bool(current.ai_api_key and current.ai_api_key.get_secret_value()),
                "runtime": runtime.model_dump(), "system_prompt": system_prompt}

    def describe(self):
        snapshot = self.snapshot()
        return self._describe(snapshot.settings, snapshot.runtime, snapshot.system_prompt)

    def save(self, change):
        with self.lock:
            if (change.chat_url and change.chat_url != self.current.ai_chat_url
                    and self.current.ai_api_key and not change.api_key):
                raise ValueError("更换端点时请输入新端点的 API Key")
            current = self._apply(self.current, change)
            runtime = change.runtime if "runtime" in change.model_fields_set else self.runtime
            system_prompt = self.system_prompt
            if "system_prompt" in change.model_fields_set:
                system_prompt = change.system_prompt if change.system_prompt.strip() else ""
            data = {"chat_url": current.ai_chat_url or "", "model": current.ai_model or "",
                    "runtime": runtime.model_dump(), "system_prompt": system_prompt,
                    "api_key": current.ai_api_key.get_secret_value() if current.ai_api_key else None}
            with NamedTemporaryFile(dir=self.path.parent, prefix=".ai-settings-", delete=False) as tmp:
                try:
                    os.fchmod(tmp.fileno(), 0o600)
                    tmp.write(json.dumps(data, ensure_ascii=False).encode())
                    tmp.flush()
                    os.fsync(tmp.fileno())
                    os.replace(tmp.name, self.path)
                finally:
                    Path(tmp.name).unlink(missing_ok=True)
            self.current = current
            self.runtime = runtime
            self.system_prompt = system_prompt
            return self._describe(current, runtime, system_prompt)
