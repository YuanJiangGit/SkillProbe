#!/usr/bin/env python3
"""Shared utilities for the contract-based SkillGauge experiments."""

from __future__ import annotations

import hashlib
import json
import os
import re
import signal
import shutil
import subprocess
import time
import urllib.error
import urllib.request
import copy
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence

try:
    import tomllib  # type: ignore[attr-defined]
except ModuleNotFoundError:  # pragma: no cover - Python <3.11 fallback
    tomllib = None


DEFAULT_OPENCLAW_BIN = "openclaw"
DEFAULT_OPENCLAW_AGENT = "main"
DEFAULT_OPENCLAW_THINKING = "low"
DEFAULT_OPENCLAW_VERBOSE = "off"
DEFAULT_OPENCLAW_SESSION_ROOT = Path(__file__).resolve().parent / ".openclaw_state" / "agents"
DEFAULT_CODEX_CONFIG_PATH = Path.home() / ".codex" / "config.toml"
DEFAULT_CODEX_AUTH_PATH = Path.home() / ".codex" / "auth.json"
DEFAULT_GPT_MODEL = "gpt-6-luna"
DEFAULT_OPENCLAW_EXPERIMENT_PROVIDER = "codex"


def raw_skill_extra_dirs() -> List[str]:
    root = Path(__file__).resolve().parent / "raw_skill_packages"
    candidates: List[Path] = []
    github_root = root / "github"
    if github_root.exists():
        candidates.append(github_root)
    skillsauth_root = root / "skillsauth"
    if skillsauth_root.exists():
        owner_dirs = [path for path in skillsauth_root.iterdir() if path.is_dir()]
        candidates.extend(sorted(owner_dirs))
    return [str(path.resolve()) for path in candidates if path.exists()]


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def dump_json(path: Path, payload: Any) -> None:
    ensure_dir(path.parent)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=True) + "\n", encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    ensure_dir(path.parent)
    path.write_text(text, encoding="utf-8")


def collapse_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def stable_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def normalize_slug(text: str) -> str:
    lowered = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return lowered or "item"


def choose_nonempty(*values: Any) -> str:
    for value in values:
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def normalize_openai_api_base_url(value: str) -> str:
    stripped = str(value).strip().rstrip("/")
    if re.match(r"^https?://[^/]+$", stripped):
        return stripped + "/v1"
    return stripped


def validate_q_only_test_case(test_case: Dict[str, Any], label: str = "test_case") -> None:
    if not isinstance(test_case, dict):
        raise TypeError("{0} must be a JSON object.".format(label))
    if not str(test_case.get("q", "")).strip():
        raise ValueError("{0} must contain a non-empty q field.".format(label))
    legacy = [key for key in ["c", "e", "r"] if key in test_case]
    if legacy:
        raise ValueError(
            "{0} uses legacy test input fields {1}. Test inputs must be q-only; put all user-facing content in q.".format(
                label,
                ", ".join(legacy),
            )
        )


def fingerprint_test(test_case: Dict[str, Any]) -> str:
    material = {
        "q": test_case.get("q", ""),
    }
    return stable_hash(json.dumps(material, sort_keys=True, ensure_ascii=True))


def extract_json_object(text: str) -> Dict[str, Any]:
    stripped = text.strip()
    if not stripped:
        raise ValueError("No JSON content found in model output.")
    try:
        payload = json.loads(stripped)
        if isinstance(payload, dict):
            return payload
    except json.JSONDecodeError:
        pass
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", stripped, flags=re.DOTALL)
    if fenced:
        payload = json.loads(fenced.group(1))
        if isinstance(payload, dict):
            return payload
    decoder = json.JSONDecoder()
    for start in [idx for idx, char in enumerate(stripped) if char == "{"]:
        try:
            payload, _end = decoder.raw_decode(stripped[start:])
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            return payload
    raise ValueError("Could not parse a JSON object from model output.")


def parse_openclaw_cli_json(stdout: str) -> Dict[str, Any]:
    decoder = json.JSONDecoder()
    stripped = stdout.strip()
    for start in [idx for idx, char in enumerate(stripped) if char == "{"]:
        try:
            payload, _end = decoder.raw_decode(stripped[start:])
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict) and "payloads" in payload and "meta" in payload:
            return payload
    raise ValueError("Could not parse OpenClaw --json response.")


def collect_payload_texts(payloads: Sequence[Dict[str, Any]]) -> str:
    chunks: List[str] = []
    for item in payloads:
        if not isinstance(item, dict):
            continue
        text = item.get("text")
        if isinstance(text, str) and text.strip():
            chunks.append(text)
            continue
        for key in ["content", "message", "output"]:
            value = item.get(key)
            if isinstance(value, str) and value.strip():
                chunks.append(value)
    return "\n".join(chunks).strip()


def collect_json_candidates(value: Any, candidates: List[str] | None = None) -> List[str]:
    if candidates is None:
        candidates = []
    if isinstance(value, str):
        stripped = value.strip()
        if stripped:
            candidates.append(stripped)
        return candidates
    if isinstance(value, list):
        for item in value:
            collect_json_candidates(item, candidates)
        return candidates
    if isinstance(value, dict):
        # Visit the fields that most often carry model text first.
        for key in ["text", "content", "message", "output", "aggregated", "result"]:
            if key in value:
                collect_json_candidates(value.get(key), candidates)
        for key, item in value.items():
            if key in {"text", "content", "message", "output", "aggregated", "result"}:
                continue
            collect_json_candidates(item, candidates)
    return candidates


def extract_json_from_payload_candidates(payloads: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    seen = set()
    for candidate in collect_json_candidates(list(payloads)):
        if candidate in seen:
            continue
        seen.add(candidate)
        try:
            return extract_json_object(candidate)
        except ValueError:
            continue
    raise ValueError("Could not parse a JSON object from OpenClaw payload candidates.")


def extract_json_from_session_log(session_path: Path) -> Dict[str, Any]:
    if not session_path.exists():
        raise ValueError("Session log does not exist: {0}".format(session_path))
    text_candidates: List[str] = []
    for line in session_path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(entry, dict):
            continue
        message = entry.get("message", {})
        if not isinstance(message, dict):
            continue
        role = str(message.get("role", ""))
        if role not in {"assistant", "toolResult"}:
            continue
        for content in message.get("content", []):
            if not isinstance(content, dict):
                continue
            content_type = str(content.get("type", ""))
            if content_type == "text":
                value = str(content.get("text", ""))
                if value.strip():
                    text_candidates.append(value)
            elif content_type == "toolResult":
                value = str(content.get("aggregated", ""))
                if value.strip():
                    text_candidates.append(value)
    for candidate in reversed(text_candidates):
        try:
            return extract_json_object(candidate)
        except ValueError:
            continue
    raise ValueError("Could not recover JSON object from session log: {0}".format(session_path))


def extract_text_from_session_log(session_path: Path) -> str:
    if not session_path.exists():
        return ""
    texts: List[str] = []
    for line in session_path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(entry, dict):
            continue
        message = entry.get("message", {})
        if not isinstance(message, dict):
            continue
        if str(message.get("role", "")).strip() != "assistant":
            continue
        for content in message.get("content", []):
            if not isinstance(content, dict):
                continue
            if str(content.get("type", "")).strip() != "text":
                continue
            value = str(content.get("text", "")).strip()
            if value:
                texts.append(value)
    return texts[-1] if texts else ""


def parse_iso_timestamp_millis(value: str) -> int:
    match = re.match(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?Z$", value)
    if not match:
        return 0
    import datetime as _dt

    year, month, day, hour, minute, second, millis = match.groups()
    dt = _dt.datetime(
        int(year),
        int(month),
        int(day),
        int(hour),
        int(minute),
        int(second),
        tzinfo=_dt.timezone.utc,
    )
    return int(dt.timestamp() * 1000) + int((millis or "0")[:3].ljust(3, "0"))


def summarize_json_schema(name: str, schema: Dict[str, Any]) -> str:
    return "JSON Schema name: {0}\nJSON Schema:\n{1}".format(name, json.dumps(schema, indent=2, ensure_ascii=True))


def _extract_toml_string(text: str, key: str) -> str:
    match = re.search(r'(?m)^\s*{0}\s*=\s*"([^"]*)"\s*(?:#.*)?$'.format(re.escape(key)), text)
    return match.group(1).strip() if match else ""


def _extract_toml_section_string(text: str, section: str, key: str) -> str:
    pattern = r"(?ms)^\[{0}\]\s*(.*?)^(?:\[|\Z)".format(re.escape(section))
    match = re.search(pattern, text)
    if not match:
        return ""
    return _extract_toml_string(match.group(1), key)


def _load_codex_config(config_path: Path = DEFAULT_CODEX_CONFIG_PATH) -> Dict[str, Any]:
    if not config_path.exists():
        raise FileNotFoundError("Codex config not found: {0}".format(config_path))
    text = config_path.read_text(encoding="utf-8")
    if tomllib is not None:
        return tomllib.loads(text)
    provider = _extract_toml_string(text, "model_provider")
    model = _extract_toml_string(text, "model")
    section = "model_providers.{0}".format(provider) if provider else ""
    base_url = _extract_toml_section_string(text, section, "base_url") if section else ""
    wire_api = _extract_toml_section_string(text, section, "wire_api") if section else ""
    return {
        "model_provider": provider,
        "model": model,
        "model_providers": {
            provider: {"base_url": base_url, "wire_api": wire_api},
        }
        if provider
        else {},
    }


def load_codex_api_config(
    config_path: Path = DEFAULT_CODEX_CONFIG_PATH,
    auth_path: Path = DEFAULT_CODEX_AUTH_PATH,
    model: str = DEFAULT_GPT_MODEL,
) -> Dict[str, str]:
    config = _load_codex_config(Path(config_path).expanduser())
    auth = load_json(Path(auth_path).expanduser())
    provider = str(config.get("model_provider", "")).strip() or "openai"
    providers = config.get("model_providers", {})
    provider_config = providers.get(provider, {}) if isinstance(providers, dict) else {}
    base_url = normalize_openai_api_base_url(str(provider_config.get("base_url", "")).strip())
    wire_api = str(provider_config.get("wire_api", "")).strip()
    api_key = str(auth.get("OPENAI_API_KEY", "")).strip()
    if not base_url:
        raise ValueError("Codex config does not define a base_url for provider '{0}'.".format(provider))
    if not api_key:
        raise ValueError("Codex auth does not define OPENAI_API_KEY.")
    configured_model = str(config.get("model", "")).strip()
    selected_model = configured_model if model == DEFAULT_GPT_MODEL and configured_model else model
    return {
        "provider": provider,
        "base_url": base_url.rstrip("/"),
        "api_key": api_key,
        "model": selected_model,
        "wire_api": wire_api or "responses",
    }


def current_codex_model(config_path: Path = DEFAULT_CODEX_CONFIG_PATH) -> str:
    """Return the model selected in the local Codex config."""
    config = _load_codex_config(Path(config_path).expanduser())
    return str(config.get("model", "")).strip() or DEFAULT_GPT_MODEL


def codex_wire_api_to_openclaw_api(wire_api: str) -> str:
    normalized = str(wire_api).strip().lower()
    if normalized in {"", "responses"}:
        return "openai-responses"
    if normalized in {"openai-responses", "openai-codex-responses", "openai-completions"}:
        return normalized
    return "openai-completions"


def load_openclaw_experiment_model_config(
    config_path: Path = DEFAULT_CODEX_CONFIG_PATH,
    auth_path: Path = DEFAULT_CODEX_AUTH_PATH,
    model: str = DEFAULT_GPT_MODEL,
) -> Dict[str, Any]:
    """Return the OpenClaw backend used by the skill-under-test agent.

    The default mirrors the local Codex default-model setup. Backend-sensitivity
    experiments can override only the OpenClaw agent model via environment
    variables, while keeping SkillGauge's generation/judgment code on its default model
    unchanged:
    OPENCLAW_EXPERIMENT_PROVIDER, OPENCLAW_EXPERIMENT_MODEL,
    OPENCLAW_EXPERIMENT_BASE_URL, OPENCLAW_EXPERIMENT_API_KEY, and optionally
    OPENCLAW_EXPERIMENT_API.
    """
    override_model = os.environ.get("OPENCLAW_EXPERIMENT_MODEL", "").strip()
    override_base_url = os.environ.get("OPENCLAW_EXPERIMENT_BASE_URL", "").strip()
    override_api_key = os.environ.get("OPENCLAW_EXPERIMENT_API_KEY", "").strip()
    override_provider = os.environ.get("OPENCLAW_EXPERIMENT_PROVIDER", "").strip()
    override_api = os.environ.get("OPENCLAW_EXPERIMENT_API", "").strip()
    if override_model or override_base_url or override_api_key or override_provider:
        if not (override_model and override_base_url and override_api_key):
            raise ValueError(
                "OPENCLAW_EXPERIMENT_MODEL, OPENCLAW_EXPERIMENT_BASE_URL, and "
                "OPENCLAW_EXPERIMENT_API_KEY must be set together."
            )
        return {
            "provider": override_provider or "openclaw-experiment",
            "base_url": normalize_openai_api_base_url(override_base_url).rstrip("/"),
            "api_key": override_api_key,
            "api": override_api or "openai-responses",
            "model": override_model,
            "reasoning": os.environ.get("OPENCLAW_EXPERIMENT_REASONING", "").strip().lower()
            in {"1", "true", "yes", "on"},
            "context_window": int(os.environ.get("OPENCLAW_EXPERIMENT_CONTEXT_WINDOW", "131072")),
            "max_tokens": int(os.environ.get("OPENCLAW_EXPERIMENT_MAX_TOKENS", "32768")),
        }
    api = load_codex_api_config(config_path=config_path, auth_path=auth_path, model=model)
    return {
        "provider": DEFAULT_OPENCLAW_EXPERIMENT_PROVIDER,
        "base_url": api["base_url"],
        "api_key": api["api_key"],
        "api": codex_wire_api_to_openclaw_api(api.get("wire_api", "")),
        "model": api["model"],
        "reasoning": True,
        "context_window": 262144,
        "max_tokens": 32768,
    }


def openclaw_default_minimal_config(
    config_path: Path = DEFAULT_CODEX_CONFIG_PATH,
    auth_path: Path = DEFAULT_CODEX_AUTH_PATH,
) -> Dict[str, Any]:
    api = load_openclaw_experiment_model_config(config_path=config_path, auth_path=auth_path, model=DEFAULT_GPT_MODEL)
    model_key = "{0}/{1}".format(api["provider"], api["model"])
    return {
        "models": {
            "mode": "merge",
            "providers": {
            api["provider"]: {
                "baseUrl": api["base_url"],
                "apiKey": api["api_key"],
                    "api": api["api"],
                    "models": [
                        {
                            "id": api["model"],
                            "name": api["model"],
                            "reasoning": bool(api["reasoning"]),
                            "input": ["text", "image"],
                            "cost": {
                                "input": 0,
                                "output": 0,
                                "cacheRead": 0,
                                "cacheWrite": 0,
                            },
                            "contextWindow": int(api["context_window"]),
                            "maxTokens": int(api["max_tokens"]),
                        }
                    ],
                }
            },
        },
        "agents": {
            "defaults": {
                "model": {
                    "primary": model_key,
                    "fallbacks": [model_key],
                },
                "models": {
                    model_key: {},
                },
            },
            "list": [
                {
                    "id": "main",
                }
            ],
        },
        "tools": {
            "profile": "coding",
        },
        "commands": {
            "native": "auto",
            "nativeSkills": "auto",
            "restart": True,
            "ownerDisplay": "raw",
        },
        "session": {
            "dmScope": "per-channel-peer",
        },
    }


def _drop_legacy_openclaw_timeout_ms(value: Any) -> None:
    if isinstance(value, dict):
        value.pop("timeoutMs", None)
        for item in value.values():
            _drop_legacy_openclaw_timeout_ms(item)
    elif isinstance(value, list):
        for item in value:
            _drop_legacy_openclaw_timeout_ms(item)


def _extract_text_from_chat_completion(payload: Dict[str, Any]) -> str:
    for choice in payload.get("choices", []):
        if not isinstance(choice, dict):
            continue
        message = choice.get("message", {})
        if not isinstance(message, dict):
            continue
        content = message.get("content", "")
        if isinstance(content, str) and content.strip():
            return content.strip()
        if isinstance(content, list):
            parts: List[str] = []
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    text = str(item.get("text", "")).strip()
                    if text:
                        parts.append(text)
            if parts:
                return "\n".join(parts).strip()
    raise ValueError("Could not recover assistant text from chat completion payload.")


def _extract_text_from_responses(payload: Dict[str, Any]) -> str:
    output_text = payload.get("output_text")
    if isinstance(output_text, str) and output_text.strip():
        return output_text.strip()
    chunks: List[str] = []
    for item in payload.get("output", []):
        if not isinstance(item, dict):
            continue
        for content in item.get("content", []):
            if isinstance(content, dict) and content.get("type") in {"output_text", "text"}:
                value = content.get("text")
                if isinstance(value, str) and value.strip():
                    chunks.append(value.strip())
    if chunks:
        return "\n".join(chunks)
    raise ValueError("Could not recover assistant text from Responses API payload.")


class GPTJsonRunner:
    """OpenAI-compatible JSON runner backed by the local Codex config."""

    def __init__(
        self,
        model: str = DEFAULT_GPT_MODEL,
        timeout_seconds: int = 180,
        max_retries: int = 3,
        config_path: Path = DEFAULT_CODEX_CONFIG_PATH,
        auth_path: Path = DEFAULT_CODEX_AUTH_PATH,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_retries = max(1, int(max_retries))
        self.config = load_codex_api_config(config_path=Path(config_path), auth_path=Path(auth_path), model=model)

    def _request_chat_completion(self, prompt: str, schema_name: str, schema: Dict[str, Any]) -> Dict[str, Any]:
        wire_api = str(self.config.get("wire_api", "responses")).strip().lower()
        is_responses = wire_api in {"responses", "openai-responses", "openai-codex-responses", "openai-chatgpt-responses"}
        instructions = (
            "You are being called by an automated SkillGauge experiment. "
            "Return exactly one JSON object matching the requested schema. "
            "Do not include Markdown fences or explanatory prose."
        )
        user_text = summarize_json_schema(schema_name, schema) + "\n\nPrompt:\n" + prompt
        if is_responses:
            url = "{0}/responses".format(self.config["base_url"])
            request_payload = {
                "model": self.config["model"],
                "instructions": instructions,
                "input": user_text,
                "temperature": 0,
                "top_p": 1,
            }
        else:
            url = "{0}/chat/completions".format(self.config["base_url"])
            request_payload = {
                "model": self.config["model"],
                "temperature": 0,
                "top_p": 1,
                "messages": [{"role": "user", "content": instructions + "\n\n" + user_text}],
            }
        request = urllib.request.Request(
            url=url,
            data=json.dumps(request_payload).encode("utf-8"),
            headers={
                "Authorization": "Bearer {0}".format(self.config["api_key"]),
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError("GPT JSON runner request failed with HTTP {0}: {1}".format(exc.code, detail[:2000])) from exc
        except urllib.error.URLError as exc:
            raise RuntimeError("GPT JSON runner network error: {0}".format(exc.reason)) from exc
        if not raw.strip():
            raise RuntimeError("GPT JSON runner returned an empty response body.")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError("GPT JSON runner returned non-JSON response: {0}".format(raw[:1000])) from exc
        payload["_raw_text"] = _extract_text_from_responses(payload) if is_responses else _extract_text_from_chat_completion(payload)
        return payload

    def run_json(
        self,
        prompt: str,
        schema_name: str,
        schema: Dict[str, Any],
        output_path: Path | None = None,
        workdir_hint: Path | None = None,
        session_prefix: str = "skillgauge",
    ) -> Dict[str, Any]:
        del workdir_hint
        del session_prefix
        last_error: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                response_payload = self._request_chat_completion(prompt, schema_name, schema)
                payload = extract_json_object(str(response_payload.get("_raw_text", "")))
                break
            except Exception as exc:
                last_error = exc
                if attempt >= self.max_retries:
                    raise
                retry_delay = min(5 * attempt, 15)
                if isinstance(exc, RuntimeError):
                    exc_text = str(exc).lower()
                    if (
                        "http 524" in exc_text
                        or "http 429" in exc_text
                        or "http 500" in exc_text
                        or "empty response body" in exc_text
                        or "non-json response" in exc_text
                    ):
                        retry_delay = min(10 * attempt, 30)
                time.sleep(retry_delay)
        else:  # pragma: no cover
            assert last_error is not None
            raise last_error
        payload["_gpt"] = {
            "provider": self.config["provider"],
            "base_url": self.config["base_url"],
            "model": self.config["model"],
        }
        if self.max_retries > 1:
            payload["_gpt"]["max_retries"] = self.max_retries
        if output_path is not None:
            dump_json(output_path, payload)
            dump_json(output_path.with_name(output_path.stem + "_gpt_response.json"), response_payload)
        return payload


class OpenClawRunner:
    """Minimal OpenClaw JSON runner used across experiment modules."""

    def __init__(
        self,
        openclaw_bin: str = DEFAULT_OPENCLAW_BIN,
        agent: str = DEFAULT_OPENCLAW_AGENT,
        thinking: str = DEFAULT_OPENCLAW_THINKING,
        timeout_seconds: int = 180,
        verbose: str = DEFAULT_OPENCLAW_VERBOSE,
        session_root: Path = DEFAULT_OPENCLAW_SESSION_ROOT,
    ) -> None:
        self.openclaw_bin = openclaw_bin
        self.agent = agent
        self.thinking = self._normalize_thinking_level(thinking)
        self.timeout_seconds = timeout_seconds
        self.verbose = verbose
        self.session_root = Path(session_root).expanduser()

    @staticmethod
    def _normalize_thinking_level(value: str) -> str:
        normalized = str(value).strip().lower() or "low"
        if normalized == "xhigh":
            return "adaptive"
        if normalized in {"off", "minimal", "low", "medium", "high", "adaptive"}:
            return normalized
        return normalized

    def run_json(
        self,
        prompt: str,
        schema_name: str,
        schema: Dict[str, Any],
        output_path: Path | None = None,
        workdir_hint: Path | None = None,
        session_prefix: str = "skillgauge",
    ) -> Dict[str, Any]:
        wrapped_prompt = (
            "You are being called by an automated SkillGauge experiment.\n"
            "Return only one valid JSON object. Do not wrap it in Markdown.\n"
        )
        if workdir_hint is not None:
            wrapped_prompt += "If repository access is needed, use this repository path as the task context:\n{0}\n\n".format(
                workdir_hint
            )
        wrapped_prompt += summarize_json_schema(schema_name, schema) + "\n\nPrompt:\n" + prompt
        session_id = "{0}_{1}".format(session_prefix, stable_hash("{0}|{1}".format(schema_name, time.time_ns())))
        command = [
            self.openclaw_bin,
            "agent",
            "--local",
            "--json",
            "--agent",
            self.agent,
            "--session-id",
            session_id,
            "--thinking",
            self.thinking,
            "--timeout",
            str(self.timeout_seconds),
            "--verbose",
            self.verbose,
            "--message",
            wrapped_prompt,
        ]
        ensure_dir(self.session_root)
        base_state_dir = self.session_root.parent
        ensure_dir(base_state_dir)
        isolated_state_dir, isolated_session_root, isolated_config_path = self._prepare_isolated_state(
            base_state_dir,
            session_id,
            workspace_dir=workdir_hint.resolve() if workdir_hint is not None else None,
        )
        env = os.environ.copy()
        env["OPENCLAW_STATE_DIR"] = str(isolated_state_dir)
        env["OPENCLAW_CONFIG_PATH"] = str(isolated_config_path)
        result = self._run_openclaw_command(
            command,
            env=env,
            cwd=str(workdir_hint.resolve()) if workdir_hint is not None else None,
        )
        if result.returncode != 0:
            raise RuntimeError(
                "OpenClaw CLI failed:\n"
                + json.dumps(
                    {
                        "cmd": command,
                        "stdout_tail": result.stdout[-4000:],
                        "stderr_tail": result.stderr[-4000:],
                    },
                    indent=2,
                )
            )
        response_json = parse_openclaw_cli_json(result.stdout)
        meta = response_json.get("meta", {})
        system_prompt_report = meta.get("systemPromptReport", {}) if isinstance(meta, dict) else {}
        if not isinstance(system_prompt_report, dict):
            system_prompt_report = {}
        actual_session_id = str(system_prompt_report.get("sessionId") or session_id)
        fallback_agent_session_id = ""
        agent_meta = meta.get("agentMeta", {}) if isinstance(meta, dict) else {}
        if isinstance(agent_meta, dict):
            fallback_agent_session_id = str(agent_meta.get("sessionId") or "")
        session_candidates = []
        for candidate in [actual_session_id, fallback_agent_session_id, session_id]:
            if candidate and candidate not in session_candidates:
                session_candidates.append(candidate)
        session_path = isolated_session_root / self.agent / "sessions" / "{0}.jsonl".format(actual_session_id)
        text = collect_payload_texts(response_json.get("payloads", []))
        payload = None
        if text.strip():
            try:
                payload = extract_json_object(text)
            except ValueError:
                payload = None
        if payload is None:
            try:
                payload = extract_json_from_payload_candidates(response_json.get("payloads", []))
            except ValueError:
                payload = None
        if payload is None:
            for candidate in session_candidates:
                candidate_path = isolated_session_root / self.agent / "sessions" / "{0}.jsonl".format(candidate)
                if not candidate_path.exists():
                    continue
                try:
                    payload = extract_json_from_session_log(candidate_path)
                    session_path = candidate_path
                    actual_session_id = candidate
                    break
                except ValueError:
                    continue
        if payload is None:
            raise ValueError(
                "Could not recover JSON output from OpenClaw response or session logs.\n"
                + json.dumps(
                    {
                        "session_candidates": session_candidates,
                        "stdout_tail": result.stdout[-4000:],
                    },
                    indent=2,
                )
            )
        payload["_openclaw"] = {
            "agent": self.agent,
            "session_id": actual_session_id,
            "session_path": str(session_path),
            "isolated_state_dir": str(isolated_state_dir),
            "thinking": self.thinking,
            "response_meta": response_json.get("meta", {}),
        }
        if output_path is not None:
            dump_json(output_path, payload)
            dump_json(output_path.with_name(output_path.stem + "_openclaw_response.json"), response_json)
        return payload

    def run_text(
        self,
        prompt: str,
        output_path: Path | None = None,
        workdir_hint: Path | None = None,
        session_prefix: str = "skillgauge",
    ) -> Dict[str, Any]:
        session_id = "{0}_{1}".format(session_prefix, stable_hash("text|{0}".format(time.time_ns())))
        command = [
            self.openclaw_bin,
            "agent",
            "--local",
            "--json",
            "--agent",
            self.agent,
            "--session-id",
            session_id,
            "--thinking",
            self.thinking,
            "--timeout",
            str(self.timeout_seconds),
            "--verbose",
            self.verbose,
            "--message",
            prompt,
        ]
        ensure_dir(self.session_root)
        base_state_dir = self.session_root.parent
        ensure_dir(base_state_dir)
        isolated_state_dir, isolated_session_root, isolated_config_path = self._prepare_isolated_state(
            base_state_dir,
            session_id,
            workspace_dir=workdir_hint.resolve() if workdir_hint is not None else None,
        )
        env = os.environ.copy()
        env["OPENCLAW_STATE_DIR"] = str(isolated_state_dir)
        env["OPENCLAW_CONFIG_PATH"] = str(isolated_config_path)
        result = self._run_openclaw_command(
            command,
            env=env,
            cwd=str(workdir_hint.resolve()) if workdir_hint is not None else None,
        )
        if result.returncode != 0:
            raise RuntimeError(
                "OpenClaw CLI failed:\n"
                + json.dumps(
                    {
                        "cmd": command,
                        "stdout_tail": result.stdout[-4000:],
                        "stderr_tail": result.stderr[-4000:],
                    },
                    indent=2,
                )
            )
        response_json = parse_openclaw_cli_json(result.stdout)
        meta = response_json.get("meta", {})
        system_prompt_report = meta.get("systemPromptReport", {}) if isinstance(meta, dict) else {}
        if not isinstance(system_prompt_report, dict):
            system_prompt_report = {}
        actual_session_id = str(system_prompt_report.get("sessionId") or session_id)
        fallback_agent_session_id = ""
        agent_meta = meta.get("agentMeta", {}) if isinstance(meta, dict) else {}
        if isinstance(agent_meta, dict):
            fallback_agent_session_id = str(agent_meta.get("sessionId") or "")
        session_candidates = []
        for candidate in [actual_session_id, fallback_agent_session_id, session_id]:
            if candidate and candidate not in session_candidates:
                session_candidates.append(candidate)
        session_path = isolated_session_root / self.agent / "sessions" / "{0}.jsonl".format(actual_session_id)
        text = collect_payload_texts(response_json.get("payloads", []))
        if not text.strip():
            for candidate in session_candidates:
                candidate_path = isolated_session_root / self.agent / "sessions" / "{0}.jsonl".format(candidate)
                if not candidate_path.exists():
                    continue
                text = extract_text_from_session_log(candidate_path)
                if text.strip():
                    session_path = candidate_path
                    actual_session_id = candidate
                    break
        payload = {
            "text": text.strip(),
            "_openclaw": {
                "agent": self.agent,
                "session_id": actual_session_id,
                "session_path": str(session_path),
                "isolated_state_dir": str(isolated_state_dir),
                "thinking": self.thinking,
                "response_meta": response_json.get("meta", {}),
            },
        }
        if output_path is not None:
            dump_json(output_path, payload)
            dump_json(output_path.with_name(output_path.stem + "_openclaw_response.json"), response_json)
        return payload

    def _run_openclaw_command(
        self,
        command: Sequence[str],
        env: Dict[str, str],
        cwd: str | None,
    ) -> subprocess.CompletedProcess[str]:
        """Run OpenClaw with a hard process-group timeout.

        Some native-skill executions leave long-lived node/gateway children.
        `subprocess.run(timeout=...)` can fail to reclaim the full tree on those
        paths, which stalls the experiment instead of turning the case into a
        dropped timeout. Running the CLI in a new process group lets us kill the
        whole OpenClaw subtree deterministically when the budget is exceeded.
        """
        hard_timeout = max(1, int(self.timeout_seconds) + 30)
        process = subprocess.Popen(
            list(command),
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            cwd=cwd,
            start_new_session=True,
        )
        try:
            stdout, stderr = process.communicate(timeout=hard_timeout)
        except subprocess.TimeoutExpired as exc:
            try:
                os.killpg(process.pid, signal.SIGTERM)
                stdout, stderr = process.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                stdout, stderr = process.communicate()
            exc.output = stdout
            exc.stderr = stderr
            raise exc
        return subprocess.CompletedProcess(list(command), process.returncode, stdout, stderr)

    def _prepare_isolated_state(
        self,
        base_state_dir: Path,
        session_id: str,
        workspace_dir: Path | None = None,
    ) -> tuple[Path, Path, Path]:
        runs_root = (base_state_dir / "runs").resolve()
        isolated_state_dir = (runs_root / session_id).resolve()
        isolated_session_root = (isolated_state_dir / "agents").resolve()
        isolated_workspace_dir = workspace_dir.resolve() if workspace_dir is not None else (isolated_state_dir / "workspace").resolve()
        isolated_agent_dir = (isolated_session_root / self.agent / "agent").resolve()
        ensure_dir(isolated_session_root / self.agent / "sessions")
        ensure_dir(isolated_workspace_dir)
        ensure_dir(isolated_agent_dir)
        source_config_path = self._resolve_openclaw_config_path(base_state_dir)
        target_config_path = isolated_state_dir / "openclaw.json"
        if source_config_path is not None:
            self._materialize_isolated_config(
                source_config_path=source_config_path,
                target_config_path=target_config_path,
                isolated_workspace_dir=isolated_workspace_dir,
                isolated_agent_dir=isolated_agent_dir,
            )
        return isolated_state_dir, isolated_session_root, target_config_path

    def _resolve_openclaw_config_path(self, base_state_dir: Path) -> Path | None:
        explicit_config_path = os.environ.get("OPENCLAW_CONFIG_PATH", "").strip()
        if explicit_config_path:
            path = Path(explicit_config_path).expanduser()
            return path if path.exists() else None
        local_config_path = base_state_dir / "openclaw.json"
        if local_config_path.exists():
            return local_config_path
        default_config_path = Path.home() / ".openclaw" / "openclaw.json"
        if default_config_path.exists():
            return default_config_path
        return None

    def _materialize_isolated_config(
        self,
        source_config_path: Path,
        target_config_path: Path,
        isolated_workspace_dir: Path,
        isolated_agent_dir: Path,
    ) -> None:
        payload = load_json(source_config_path)
        if not isinstance(payload, dict):
            payload = {}
        payload = copy.deepcopy(payload)
        _drop_legacy_openclaw_timeout_ms(payload)
        if not payload:
            payload = openclaw_default_minimal_config()
        experiment_api = load_openclaw_experiment_model_config(model=DEFAULT_GPT_MODEL)
        experiment_provider_name = str(experiment_api["provider"])
        experiment_model_name = str(experiment_api["model"])
        experiment_model_key = "{0}/{1}".format(experiment_provider_name, experiment_model_name)
        models = payload.get("models")
        if not isinstance(models, dict):
            models = {}
            payload["models"] = models
        providers = models.get("providers")
        if not isinstance(providers, dict):
            providers = {}
            models["providers"] = providers
        experiment_provider = providers.get(experiment_provider_name)
        if not isinstance(experiment_provider, dict):
            experiment_provider = {}
            providers[experiment_provider_name] = experiment_provider
        experiment_provider["baseUrl"] = experiment_api["base_url"]
        experiment_provider["apiKey"] = experiment_api["api_key"]
        experiment_provider["api"] = experiment_api["api"]
        experiment_provider["models"] = [
            {
                "id": experiment_model_name,
                "name": experiment_model_name,
                "reasoning": bool(experiment_api["reasoning"]),
                "input": ["text", "image"],
                "cost": {
                    "input": 0,
                    "output": 0,
                    "cacheRead": 0,
                    "cacheWrite": 0,
                },
                "contextWindow": int(experiment_api["context_window"]),
                "maxTokens": int(experiment_api["max_tokens"]),
            }
        ]
        agents = payload.get("agents")
        if not isinstance(agents, dict):
            agents = {}
            payload["agents"] = agents
        agent_list = agents.get("list")
        if not isinstance(agent_list, list):
            agent_list = []
            agents["list"] = agent_list

        normalized_list: List[Dict[str, Any]] = []
        found = False
        for item in agent_list:
            if not isinstance(item, dict):
                continue
            entry = dict(item)
            if str(entry.get("id", "")).strip() == self.agent:
                entry["workspace"] = str(isolated_workspace_dir)
                entry["agentDir"] = str(isolated_agent_dir)
                found = True
            normalized_list.append(entry)
        if not found:
            normalized_list.append(
                {
                    "id": self.agent,
                    "workspace": str(isolated_workspace_dir),
                    "agentDir": str(isolated_agent_dir),
                    "model": experiment_model_key,
                }
            )
        for entry in normalized_list:
            if str(entry.get("id", "")).strip() == self.agent:
                entry["model"] = experiment_model_key
        agents["list"] = normalized_list
        defaults = agents.get("defaults")
        if not isinstance(defaults, dict):
            defaults = {}
            agents["defaults"] = defaults
        defaults["timeoutSeconds"] = max(30, int(self.timeout_seconds))
        defaults["skipBootstrap"] = True
        model_defaults = defaults.get("model")
        if not isinstance(model_defaults, dict):
            model_defaults = {}
            defaults["model"] = model_defaults
        model_defaults["primary"] = experiment_model_key
        model_defaults["fallbacks"] = [experiment_model_key]
        models_defaults = defaults.get("models")
        if not isinstance(models_defaults, dict):
            models_defaults = {}
            defaults["models"] = models_defaults
        models_defaults[experiment_model_key] = {
            "params": {
                "transport": "auto",
                "maxTokens": 8192,
                "timeoutMs": max(30, int(self.timeout_seconds)) * 1000,
                "parallel_tool_calls": False,
            }
        }
        defaults["bootstrapMaxChars"] = min(int(defaults.get("bootstrapMaxChars", 4000) or 4000), 4000)
        defaults["bootstrapTotalMaxChars"] = min(int(defaults.get("bootstrapTotalMaxChars", 12000) or 12000), 12000)
        defaults["bootstrapPromptTruncationWarning"] = "once"
        payload["skills"] = {
            "load": {
                "extraDirs": raw_skill_extra_dirs()
            }
        }
        dump_json(target_config_path, payload)


def load_openclaw_session_events(session_path: Path, start_millis: int = 0) -> List[Dict[str, Any]]:
    if not session_path.exists():
        return []
    events: List[Dict[str, Any]] = []
    for line in session_path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(entry, dict):
            continue
        timestamp = parse_iso_timestamp_millis(str(entry.get("timestamp", "")))
        if start_millis and timestamp and timestamp < start_millis - 1000:
            continue
        message = entry.get("message", {})
        if not isinstance(message, dict):
            continue
        role = str(message.get("role", ""))
        if role == "user":
            continue
        for content in message.get("content", []):
            if not isinstance(content, dict):
                continue
            item_type = str(content.get("type", ""))
            if item_type == "thinking":
                # SkillGauge judges contracts from observable behavior only.
                # Hidden/internal thought traces are intentionally excluded.
                continue
            if item_type == "text":
                text = str(content.get("text", ""))
            elif item_type == "toolCall":
                args = content.get("arguments", {})
                command = args.get("command", "") if isinstance(args, dict) else ""
                text = "{0} {1}".format(content.get("name", ""), command)
            else:
                continue
            events.append(
                {
                    "event_id": "ev_{0}".format(len(events) + 1),
                    "type": item_type,
                    "source": "assistant",
                    "timestamp": timestamp,
                    "content": text,
                }
            )
        if role == "toolResult":
            details = message.get("details", {})
            aggregated = str(details.get("aggregated", "")) if isinstance(details, dict) else ""
            if not aggregated:
                aggregated = "\n".join(
                    str(item.get("text", ""))
                    for item in message.get("content", [])
                    if isinstance(item, dict) and item.get("text") is not None
                )
            events.append(
                {
                    "event_id": "ev_{0}".format(len(events) + 1),
                    "type": "toolResult",
                    "source": str(message.get("toolName", "tool")),
                    "timestamp": timestamp,
                    "content": aggregated,
                }
            )
    return events


def event_snippets(events: Sequence[Dict[str, Any]], max_events: int = 40, max_chars: int = 4000) -> str:
    parts: List[str] = []
    total = 0
    for event in events[:max_events]:
        line = "[{0}] {1}: {2}".format(event.get("event_id", ""), event.get("type", ""), collapse_ws(str(event.get("content", ""))))
        if total + len(line) > max_chars:
            break
        parts.append(line)
        total += len(line)
    return "\n".join(parts)


def split_text_units(text: str) -> List[str]:
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = cleaned.split("\n")
    units: List[str] = []
    buffer: List[str] = []

    def flush_buffer() -> None:
        if buffer:
            value = collapse_ws(" ".join(buffer))
            if value:
                units.append(value)
            buffer.clear()

    for line in lines:
        stripped = line.strip()
        if not stripped:
            flush_buffer()
            continue
        if stripped.startswith("#"):
            flush_buffer()
            units.append(collapse_ws(stripped.lstrip("#").strip()))
            continue
        if re.match(r"^[-*]\s+", stripped) or re.match(r"^\d+[.)]\s+", stripped):
            flush_buffer()
            units.append(collapse_ws(re.sub(r"^([-*]|\d+[.)])\s+", "", stripped)))
            continue
        buffer.append(stripped)
    flush_buffer()
    return [unit for unit in units if unit]


def collect_text_files(root: Path, suffixes: Iterable[str] | None = None) -> List[Path]:
    allowed = set(suffixes or [".md", ".txt", ".rst", ".json", ".yaml", ".yml", ".toml", ".ini"])
    files: List[Path] = []
    for path in sorted(root.rglob("*")):
        if path.is_dir():
            continue
        if path.suffix.lower() in allowed:
            files.append(path)
    return files
