"""Thin wrapper over the Anthropic SDK: one call that returns a validated Pydantic object."""
from __future__ import annotations

import logging
import time

import anthropic
from pydantic import BaseModel, ValidationError

log = logging.getLogger(__name__)

FALLBACK_BETA = "server-side-fallback-2026-07-01"

WEB_SEARCH = {"type": "web_search_20260209", "name": "web_search", "max_uses": 8}
WEB_FETCH = {"type": "web_fetch_20260209", "name": "web_fetch", "max_uses": 10}

# The _20260209 web tools (dynamic filtering) need Opus 4.6+/Sonnet 4.6+/Fable/Mythos.
# Haiku models use the basic variants.
BASIC_TOOL_TYPES = {"web_search_20260209": "web_search_20250305", "web_fetch_20260209": "web_fetch_20250910"}


class LLMError(RuntimeError):
    pass


# USD per million tokens (from the Claude pricing page, Dec 2026). Haiku 5.5 bills the whole request at the
# higher rate once the prompt passes 100K tokens; cache rates for long prompts are scaled the same way (estimate).
PRICES = {"claude-haiku-5-5": {"in": 0.10, "out": 0.50, "cache_write": 0.125, "cache_read": 0.01, "long_x": 5.0}}
LONG_PROMPT = 100_000
WEB_SEARCH_USD = 10 / 1000  # per search; web fetch has no fee beyond tokens


def api_cost(model: str, usage: dict) -> float | None:
    """Estimated USD for one API response's usage; None when the model has no price entry."""
    p = PRICES.get(model)
    if not p:
        return None
    inp, cw, cr = usage.get("input_tokens", 0), usage.get("cache_creation_input_tokens", 0), usage.get("cache_read_input_tokens", 0)
    x = p["long_x"] if inp + cw + cr > LONG_PROMPT else 1.0
    tokens = (inp * p["in"] + usage.get("output_tokens", 0) * p["out"] + cw * p["cache_write"] + cr * p["cache_read"]) * x
    searches = (usage.get("server_tool_use") or {}).get("web_search_requests", 0)
    return tokens / 1e6 + searches * WEB_SEARCH_USD


class LLM:
    def __init__(self, model: str = "claude-haiku-5-5", refusal_fallbacks: bool = True, usage: "Usage | None" = None):
        self.model = model
        self.usage = usage
        self.is_haiku = "haiku" in model
        # Haiku has no server-side refusal fallback (a `fallbacks` param is a 400).
        self.refusal_fallbacks = refusal_fallbacks and not self.is_haiku
        self.client = anthropic.Anthropic(max_retries=4)

    def _record(self, stage: str, resp, start: float):
        """Meter one API response in the same log format the Claude Code backend uses."""
        if not self.usage:
            return
        usage = _usage_dict(resp)
        cost = api_cost(self.model, usage)
        if cost is None:
            log.warning("no price for %s; cost not estimated", self.model)
        self.usage.add(stage, {"usage": usage, "total_cost_usd": cost or 0.0}, time.time() - start)

    def structured(
        self,
        system: str,
        prompt: str,
        schema: type[BaseModel],
        *,
        tools: list[dict] | None = None,
        effort: str = "medium",
        max_tokens: int = 16000,
        stage: str = "other",  # used by the Claude Code backend's usage accounting
    ):
        params: dict = dict(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            output_config={
                "effort": effort,
                "format": {"type": "json_schema", "schema": strict_schema(schema)},
            },
        )
        if tools:
            if self.is_haiku:
                tools = [{**t, "type": BASIC_TOOL_TYPES.get(t["type"], t["type"])} for t in tools]
            params["tools"] = tools
        if self.refusal_fallbacks:
            params["betas"] = [FALLBACK_BETA]
            params["fallbacks"] = "default"

        messages: list = [{"role": "user", "content": prompt}]
        start = time.time()
        for _ in range(8):
            resp = self.client.beta.messages.create(messages=messages, **params)
            self._record(stage, resp, start)
            start = time.time()
            if resp.stop_reason != "pause_turn":  # server tools can pause long turns; resume them
                break
            messages = messages + [{"role": "assistant", "content": resp.content}]
        else:
            raise LLMError("model kept pausing; giving up")

        if resp.stop_reason == "refusal":
            raise LLMError(f"request declined ({getattr(resp.stop_details, 'category', None)})")
        if resp.stop_reason == "max_tokens":
            raise LLMError("output hit max_tokens")

        texts = [b.text for b in resp.content if b.type == "text"]
        for candidate in (texts[-1:] or [""]) + ["".join(texts)]:
            try:
                return schema.model_validate_json(candidate)
            except ValidationError:
                continue
        raise LLMError(f"could not parse {schema.__name__} (request {resp._request_id})")


def _usage_dict(resp) -> dict:
    u = getattr(resp, "usage", None)
    if u is None:
        return {}
    d = u.model_dump() if hasattr(u, "model_dump") else dict(u)
    d["server_tool_use"] = d.get("server_tool_use") or {}
    return {k: (v or 0) if k != "server_tool_use" else v for k, v in d.items()}


def strict_schema(model: type[BaseModel]) -> dict:
    """Pydantic JSON schema -> structured-outputs schema (closed objects, every field required)."""
    schema = model.model_json_schema()

    def fix(node):
        if isinstance(node, list):
            for x in node:
                fix(x)
            return
        if not isinstance(node, dict):
            return
        if isinstance(node.get("title"), str):  # schema annotation, not a field named "title"
            del node["title"]
        node.pop("default", None)
        props = node.get("properties")
        if isinstance(props, dict):
            node["additionalProperties"] = False
            node["required"] = list(props)
            for sub in props.values():
                fix(sub)
        for key in ("items", "anyOf", "allOf", "oneOf"):
            if key in node:
                fix(node[key])
        for sub in node.get("$defs", {}).values():
            fix(sub)

    fix(schema)
    return schema


# ---------------------------------------------------------------------------
# Claude Code backend: runs on the user's Claude subscription (Pro/Max) through
# `claude -p` (headless Claude Code). No API key; usage counts against plan limits.
# ---------------------------------------------------------------------------
import json  # noqa: E402
import os  # noqa: E402
import subprocess  # noqa: E402
import threading  # noqa: E402
from pathlib import Path  # noqa: E402


class UsageLimitError(LLMError):
    """The subscription's usage limit was reached; stop the run and resume later."""


LIMIT_HINTS = ("usage limit", "rate limit", "limit reached", "limit will reset", "out of extra usage")


def _model_usage(result: dict, key: str) -> int:
    return sum(int(m.get(key) or 0) for m in (result.get("modelUsage") or {}).values())


class Usage:
    """Thread-safe running total of what the calls used (also appended to a JSONL log)."""

    def __init__(self, log_path: Path):
        self.lock = threading.Lock()
        self.log_path = log_path
        self.totals = {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0,
                       "cache_write_tokens": 0, "web_searches": 0, "web_fetches": 0, "cost_equiv_usd": 0.0,
                       "seconds": 0.0}
        self.by_stage: dict[str, dict] = {}

    def add(self, stage: str, result: dict, seconds: float):
        u = result.get("usage") or {}
        stu = u.get("server_tool_use") or {}
        row = {
            "calls": 1,
            "input_tokens": u.get("input_tokens", 0),
            "output_tokens": u.get("output_tokens", 0),
            "cache_read_tokens": u.get("cache_read_input_tokens", 0),
            "cache_write_tokens": u.get("cache_creation_input_tokens", 0),
            # claude -p leaves server_tool_use at 0 and reports searches per model in modelUsage.
            "web_searches": stu.get("web_search_requests", 0) or _model_usage(result, "webSearchRequests"),
            "web_fetches": stu.get("web_fetch_requests", 0) or _model_usage(result, "webFetchRequests"),
            "cost_equiv_usd": result.get("total_cost_usd") or 0.0,
            "seconds": seconds,
        }
        with self.lock:
            for k, v in row.items():
                self.totals[k] += v
                self.by_stage.setdefault(stage, {kk: 0 for kk in row})[k] += v
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.log_path, "a") as fh:
                fh.write(json.dumps({"ts": time.time(), "stage": stage, **row}) + "\n")


class ClaudeCodeLLM:
    """Same interface as LLM.structured, executed by headless Claude Code on the subscription."""

    def __init__(self, model: str = "haiku", workdir: Path | None = None, usage: Usage | None = None,
                 max_turns: int = 40, timeout_s: int = 900):
        self.model = model
        self.workdir = workdir or Path.cwd()
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.usage = usage
        self.max_turns = max_turns
        self.timeout_s = timeout_s
        self.limit_hit = threading.Event()

    def structured(self, system: str, prompt: str, schema: type[BaseModel], *, tools: list[dict] | None = None,
                   effort: str = "medium", max_tokens: int = 16000, stage: str = "other"):
        if self.limit_hit.is_set():
            raise UsageLimitError("subscription usage limit reached earlier in this run")
        tool_names = []
        for t in tools or []:
            if t.get("name") == "web_search":
                tool_names.append("WebSearch")
            elif t.get("name") == "web_fetch":
                tool_names.append("WebFetch")
        cmd = [
            "claude", "-p",
            "--model", self.model,
            "--output-format", "json",
            "--system-prompt", system,
            "--json-schema", json.dumps(strict_schema(schema)),
            "--tools", ",".join(tool_names),  # "" = no tools
            "--no-session-persistence",
            "--strict-mcp-config",
            "--setting-sources", "",
            "--max-turns", str(self.max_turns),
            "--effort", effort,
        ]
        if tool_names:
            cmd += ["--allowedTools", *tool_names]
        env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
        start = time.time()
        try:
            proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True, cwd=self.workdir,
                                  env=env, timeout=self.timeout_s)
        except subprocess.TimeoutExpired:
            raise LLMError(f"claude -p timed out after {self.timeout_s}s")
        try:
            result = json.loads(proc.stdout)
        except json.JSONDecodeError:
            msg = (proc.stderr or proc.stdout or "").strip()[:500]
            if any(h in msg.lower() for h in LIMIT_HINTS):
                self.limit_hit.set()
                raise UsageLimitError(msg)
            raise LLMError(f"claude -p failed (exit {proc.returncode}): {msg}")

        if self.usage:
            self.usage.add(stage, result, time.time() - start)
        text = str(result.get("result", ""))
        if result.get("is_error") or result.get("api_error_status"):
            if result.get("api_error_status") == 429 or any(h in text.lower() for h in LIMIT_HINTS):
                self.limit_hit.set()
                raise UsageLimitError(text[:300] or "usage limit reached")
            raise LLMError(f"claude -p error: {text[:300]} ({result.get('subtype')})")
        data = result.get("structured_output")
        if data is None:
            raise LLMError(f"no structured output ({result.get('subtype')}): {text[:200]}")
        try:
            return schema.model_validate(data)
        except ValidationError as e:
            raise LLMError(f"structured output failed validation: {e}") from e
