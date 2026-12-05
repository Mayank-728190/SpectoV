import httpx
import pytest

from neuroroute.config import Settings
from neuroroute.gateway import HTTPModelGateway


async def test_missing_credentials():
    with pytest.raises(ValueError, match="unavailable"):
        await HTTPModelGateway(Settings(_env_file=None)).complete("test", "task", 20)


async def test_transport_records_usage(monkeypatch):
    original = httpx.AsyncClient
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "model": "exact-test-model",
                "choices": [{"message": {"content": "transport fixture, not live inference"}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 7},
            },
        )

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs),
    )
    settings = Settings(allow_external_models=True, model_api_key="test-only", _env_file=None)
    result = await HTTPModelGateway(settings).complete("test", "task", 20)
    assert result.input_tokens == 10 and result.output_tokens == 7
    assert result.cost_usd is None and result.model_id == "exact-test-model"
    assert len(seen) == 1


async def test_timeout_opens_circuit_no_fallback(monkeypatch):
    original = httpx.AsyncClient

    def handler(request):
        raise httpx.ReadTimeout("fixture")

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs),
    )
    gateway = HTTPModelGateway(
        Settings(allow_external_models=True, model_api_key="test-only", _env_file=None)
    )
    for _ in range(3):
        with pytest.raises(ValueError, match="Provider failed"):
            await gateway.complete("invalid-model", "task", 20)
    with pytest.raises(ValueError, match="circuit open"):
        await gateway.complete("test", "task", 20)
