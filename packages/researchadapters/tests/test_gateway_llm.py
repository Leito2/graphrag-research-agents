import json

import httpx
import pytest

from researchadapters.gateway_llm import (
    GatewayLLM,
    GatewayRequestError,
    GatewayUnavailable,
    InvalidStructuredOutput,
)


def gateway(handler):
    return GatewayLLM("http://gw.test/v1", "gw_agents-p4_secret", transport=httpx.MockTransport(handler),
                      retry_delays=())


def ok(content="hello", provider="google:gemma-4-31b-it", degraded="false", usage=(12, 3)):
    def handler(request: httpx.Request) -> httpx.Response:
        handler.seen = request
        body = {"choices": [{"message": {"role": "assistant", "content": content}}],
                "usage": {"prompt_tokens": usage[0], "completion_tokens": usage[1]}}
        return httpx.Response(200, json=body, headers={"X-Gateway-Provider": provider,
                                                       "X-Gateway-Degraded": degraded})
    return handler


def test_a_completion_reports_text_provider_model_and_tokens():
    handler = ok()
    completion = gateway(handler).complete("smart", [{"role": "user", "content": "hi"}], max_tokens=50)
    assert (completion.text, completion.provider, completion.model) == ("hello", "google", "gemma-4-31b-it")
    assert (completion.prompt_tokens, completion.completion_tokens, completion.degraded) == (12, 3, False)
    sent = json.loads(handler.seen.content)
    assert sent == {"model": "smart", "messages": [{"role": "user", "content": "hi"}], "max_tokens": 50}
    assert handler.seen.headers["Authorization"] == "Bearer gw_agents-p4_secret"
    assert str(handler.seen.url) == "http://gw.test/v1/chat/completions"


def test_json_schema_is_sent_as_response_format():
    handler = ok(content='{"a": 1}')
    gateway(handler).complete("fast", [{"role": "user", "content": "x"}], json_schema={"type": "object"})
    sent = json.loads(handler.seen.content)
    assert sent["response_format"] == {"type": "json_schema",
                                       "json_schema": {"name": "output", "schema": {"type": "object"}}}


def test_degraded_comes_from_the_header_and_the_mock_is_always_degraded():
    assert gateway(ok(degraded="true", provider="ollama:gemma3:1b")).complete("smart", []).degraded
    assert gateway(ok(degraded="false", provider="mock:mock-judge")).complete("judge", []).degraded
    assert gateway(ok(provider="ollama:qwen3:1.7b")).complete("smart", []).model == "qwen3:1.7b"


@pytest.mark.parametrize("status,code", [(503, "all_providers_unavailable"), (504, "upstream_timeout"),
                                         (402, "budget_exceeded")])
def test_req_07_gateway_without_provider_raises_gateway_unavailable(status, code):
    def handler(request):
        return httpx.Response(status, json={"error": {"message": "nothing left", "code": code}})

    with pytest.raises(GatewayUnavailable, match=f"llm-gateway.*{code}"):
        gateway(handler).complete("smart", [])


def test_req_07_an_unreachable_gateway_is_unavailable_too():
    def handler(request):
        raise httpx.ConnectError("connection refused")

    with pytest.raises(GatewayUnavailable, match="llm-gateway"):
        gateway(handler).complete("smart", [])


def test_other_errors_keep_their_status_and_code_and_never_leak_the_key():
    def handler(request):
        error = {"message": "alias not allowed", "code": "alias_forbidden"}
        return httpx.Response(403, json={"error": error})

    with pytest.raises(GatewayRequestError) as info:
        gateway(handler).complete("vision", [])
    assert info.value.status == 403 and info.value.code == "alias_forbidden"
    assert "secret" not in str(info.value)


def test_req_61_a_rejected_request_is_the_core_port_error_with_its_status():
    from researchcore.ports import LLMRequestRejected

    def handler(request):
        error = {"message": "Failed to validate JSON", "code": "invalid_request"}
        return httpx.Response(400, json={"error": error})

    with pytest.raises(LLMRequestRejected) as info:
        gateway(handler).complete("extract", [])
    assert info.value.status == 400 and isinstance(info.value, GatewayRequestError)


def test_a_reply_without_valid_json_is_an_llm_output_error():
    from researchcore.ports import LLMOutputError

    def handler(request):
        error = {"message": "mock: invalid structured output", "code": "invalid_structured_output"}
        return httpx.Response(502, json={"error": error})

    with pytest.raises(LLMOutputError, match="smart"):
        gateway(handler).complete("smart", [], json_schema={"type": "object"})


def test_req_09_untrusted_content_is_marked_with_a_header_and_only_then():
    handler = ok()
    gateway(handler).complete("smart", [], untrusted=True)
    assert handler.seen.headers["X-Untrusted-Content"] == "true"
    gateway(handler).complete("smart", [])
    assert "X-Untrusted-Content" not in handler.seen.headers


def test_req_09_guardrail_flags_are_parsed_from_the_response_header():
    def handler(request):
        body = {"choices": [{"message": {"content": "x"}}], "usage": {}}
        headers = {"X-Gateway-Provider": "google:gemma", "X-Guardrail-Flags": "injection, pii-email,,"}
        return httpx.Response(200, json=body, headers=headers)

    assert gateway(handler).complete("smart", [], untrusted=True).flags == ("injection", "pii-email")
    assert gateway(ok()).complete("smart", []).flags == ()


def test_req_61_a_blocked_injection_raises_untrusted_content_blocked():
    from researchcore.ports import UntrustedContentBlocked

    def handler(request):
        error = {"message": "prompt injection detected", "code": "guardrail_blocked"}
        return httpx.Response(400, json={"error": error})

    with pytest.raises(UntrustedContentBlocked, match="injection"):
        gateway(handler).complete("smart", [], untrusted=True)


def replies(*responses):
    """A gateway that answers each request with the next response, so retries can be scripted."""
    queue = list(responses)

    def handler(request):
        return queue.pop(0)

    return handler


def rate_limited():
    return httpx.Response(429, json={"error": {"message": "over 60 rpm", "code": "rate_limit_exceeded"}})


def bad_json():
    return httpx.Response(502, json={"error": {"message": "not JSON", "code": "invalid_structured_output"}})


def test_a_rate_limit_or_a_failed_structured_output_is_retried_after_a_growing_wait():
    waits = []
    good = ok()(httpx.Request("POST", "http://gw.test"))
    transport = httpx.MockTransport(replies(rate_limited(), bad_json(), good))
    llm = GatewayLLM("http://gw.test/v1", "k", transport=transport, retry_delays=(30, 60, 120),
                     sleep=waits.append)
    assert llm.complete("answer", []).model == "gemma-4-31b-it"
    assert waits == [30, 60]


def test_retries_run_out_and_the_last_error_is_raised():
    waits = []
    llm = GatewayLLM("http://gw.test/v1", "k", transport=httpx.MockTransport(replies(*[bad_json()] * 3)),
                     retry_delays=(30, 60), sleep=waits.append)
    with pytest.raises(InvalidStructuredOutput):
        llm.complete("answer", [])
    assert waits == [30, 60]


def test_by_default_a_client_waits_before_giving_up_on_a_busy_gateway():
    waits = []
    llm = GatewayLLM("http://gw.test/v1", "k", transport=httpx.MockTransport(replies(*[rate_limited()] * 4)),
                     sleep=waits.append)
    with pytest.raises(GatewayRequestError, match="429"):
        llm.complete("answer", [])
    assert waits == [30, 60, 120]


def test_a_gateway_timeout_is_retried_too_and_the_client_outwaits_the_gateway():
    waits = []
    slow = httpx.Response(504, json={"error": {"message": "no answer in 120 s", "code": "upstream_timeout"}})
    good = ok()(httpx.Request("POST", "http://gw.test"))
    llm = GatewayLLM("http://gw.test/v1", "k", transport=httpx.MockTransport(replies(slow, good)),
                     sleep=waits.append)
    assert llm.complete("answer", []).model == "gemma-4-31b-it"
    assert waits == [30]
    assert llm._client.timeout.read > 120  # the gateway's own total timeout answers first, with a 504
