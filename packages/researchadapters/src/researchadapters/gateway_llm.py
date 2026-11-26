"""LLM port over the llm-gateway (P0, ADR-008, ADR-017): OpenAI-compatible chat completions, aliases only.

The gateway says who answered in `X-Gateway-Provider: provider:model`, and whether that link is a low-quality
last resort in `X-Gateway-Degraded` (ADR-018). The mock is always treated as degraded.
"""
import httpx

from researchcore.ports import Completion, LLMOutputError, LLMRequestRejected, UntrustedContentBlocked

_UNAVAILABLE = {402, 503, 504}          # budget exhausted, no provider left, total timeout


class GatewayUnavailable(RuntimeError):
    """No provider could answer (REQ-07): the investigation must stop and name the gateway as the cause."""


class InvalidStructuredOutput(LLMOutputError):
    """502 invalid_structured_output: no link produced JSON matching the schema, even after one repair."""


class GatewayRequestError(LLMRequestRejected):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(status, f"llm-gateway rejected the request ({status} {code}): {message}")
        self.code = code


def _error(response: httpx.Response) -> tuple[str, str]:
    try:
        error = response.json().get("error", {})
    except ValueError:
        return "unknown", response.text[:200]
    return error.get("code") or "unknown", error.get("message") or ""


class GatewayLLM:
    def __init__(self, url: str, key: str, timeout: float = 120.0,
                 transport: httpx.BaseTransport | None = None):
        self._url = url.rstrip("/")
        self._client = httpx.Client(base_url=self._url, headers={"Authorization": f"Bearer {key}"},
                                    timeout=timeout, transport=transport)

    def close(self) -> None:
        self._client.close()

    def complete(self, alias: str, messages: list[dict], *, json_schema: dict | None = None,
                 max_tokens: int | None = None, untrusted: bool = False) -> Completion:
        body: dict = {"model": alias, "messages": messages}
        if max_tokens is not None:
            body["max_tokens"] = max_tokens
        if json_schema is not None:
            body["response_format"] = {"type": "json_schema",
                                       "json_schema": {"name": "output", "schema": json_schema}}
        headers = {"X-Untrusted-Content": "true"} if untrusted else {}
        try:
            response = self._client.post("/chat/completions", json=body, headers=headers)
        except httpx.TransportError as error:
            raise GatewayUnavailable(f"llm-gateway unreachable at {self._url}: {error}") from error
        if response.status_code != 200:
            code, message = _error(response)
            if code == "invalid_structured_output":
                raise InvalidStructuredOutput(f"alias {alias!r}: {message}")
            if code == "guardrail_blocked":
                raise UntrustedContentBlocked(f"alias {alias!r}: {message}")
            if response.status_code in _UNAVAILABLE:
                raise GatewayUnavailable(f"llm-gateway could not answer alias {alias!r} ({code}): {message}")
            raise GatewayRequestError(response.status_code, code, message)
        payload = response.json()
        provider, _, model = response.headers.get("X-Gateway-Provider", "unknown:unknown").partition(":")
        usage = payload.get("usage") or {}
        raw_flags = response.headers.get("X-Guardrail-Flags", "")
        return Completion(
            text=payload["choices"][0]["message"].get("content") or "",
            provider=provider, model=model,
            degraded=provider == "mock" or response.headers.get("X-Gateway-Degraded", "").lower() == "true",
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
            flags=tuple(flag.strip() for flag in raw_flags.split(",") if flag.strip()))
