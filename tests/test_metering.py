"""The API backend meters every response: tokens, web searches and estimated cost, in the usage log."""
import json
from types import SimpleNamespace

from sidequest.llm import LLM, Usage, api_cost


def usage(**kw):
    base = {"input_tokens": 0, "output_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
            "server_tool_use": {"web_search_requests": 0, "web_fetch_requests": 0}}
    return {**base, **kw}


def test_haiku_cost_tokens_and_searches():
    # 10K in @ $0.10/M + 2K out @ $0.50/M + 3 searches @ $0.01
    cost = api_cost("claude-haiku-5-5", usage(input_tokens=10_000, output_tokens=2_000,
                                              server_tool_use={"web_search_requests": 3}))
    assert abs(cost - (0.001 + 0.001 + 0.03)) < 1e-9


def test_long_prompts_bill_at_the_higher_rate():
    short = api_cost("claude-haiku-5-5", usage(input_tokens=100_000))
    long = api_cost("claude-haiku-5-5", usage(input_tokens=100_001))
    assert long > 4.9 * short


def test_unknown_model_has_no_estimate():
    assert api_cost("some-other-model", usage(input_tokens=1)) is None


def test_api_backend_writes_the_usage_log(tmp_path):
    u = Usage(tmp_path / "usage.jsonl")
    llm = LLM.__new__(LLM)  # no client needed to meter a response
    llm.model, llm.usage = "claude-haiku-5-5", u
    resp = SimpleNamespace(usage=SimpleNamespace(model_dump=lambda: usage(
        input_tokens=5_000, output_tokens=1_000, server_tool_use={"web_search_requests": 2, "web_fetch_requests": 1})))
    llm._record("sponsorship", resp, 0)
    row = json.loads((tmp_path / "usage.jsonl").read_text())
    assert (row["stage"], row["web_searches"], row["web_fetches"]) == ("sponsorship", 2, 1)
    assert abs(row["cost_equiv_usd"] - (0.0005 + 0.0005 + 0.02)) < 1e-9
    assert u.totals["web_searches"] == 2


def test_claude_code_search_counts_come_from_model_usage(tmp_path):
    # Shape of a real `claude -p --output-format json` result (probed 2026-12-09): cost includes the search fee.
    u = Usage(tmp_path / "usage.jsonl")
    u.add("search", {"usage": {"output_tokens": 227, "server_tool_use": {"web_search_requests": 0}},
                     "modelUsage": {"claude-haiku-5-5": {"webSearchRequests": 1, "costUSD": 0.013}},
                     "total_cost_usd": 0.013}, 1.0)
    assert u.totals["web_searches"] == 1 and u.totals["cost_equiv_usd"] == 0.013
