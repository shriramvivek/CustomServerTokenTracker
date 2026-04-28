"""Instrument Anthropic SDK to auto-track token usage"""

from functools import wraps
from .core import TokenTracker


def instrument_anthropic():
    try:
        from anthropic import Anthropic, AsyncAnthropic
        from anthropic._client import Anthropic as AnthropicClient
        from anthropic._async_client import AsyncAnthropic as AsyncAnthropicClient
    except ImportError:
        print("⚠️  anthropic package not installed")
        return

    tracker = TokenTracker()
    original_create = AnthropicClient.messages.create
    original_async_create = AsyncAnthropicClient.messages.create

    @wraps(original_create)
    def tracked_create(self, **kwargs):
        response = original_create(self, **kwargs)

        model = kwargs.get("model", "unknown")
        usage = getattr(response, "usage", None)

        if usage:
            tracker.log(
                model=model,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                operation="messages",
                metadata={
                    "temperature": kwargs.get("temperature"),
                    "max_tokens": kwargs.get("max_tokens"),
                    "has_tools": "tools" in kwargs,
                },
            )

        return response

    # Monkey patch
    AnthropicClient.messages.create = tracked_create

    return tracker


def get_tracker():
    return TokenTracker()
