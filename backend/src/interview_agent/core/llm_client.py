from openai import AsyncOpenAI
from typing import AsyncGenerator
from interview_agent.core.config import AppConfig, get_config
from interview_agent.utils.logger import logger


class LLMClient:
    """Unified LLM client - all providers use OpenAI-compatible protocol."""

    def __init__(self, config: AppConfig | None = None):
        self._config = config or get_config()
        self._clients: dict[str, AsyncOpenAI] = {}
        for name, provider in self._config.llm.providers.items():
            if provider.api_key:
                self._clients[name] = AsyncOpenAI(
                    base_url=provider.base_url,
                    api_key=provider.api_key,
                )
                logger.info(f"Initialized LLM provider: {name} (model={provider.model})")

    def _get_client(self, provider: str | None = None) -> tuple[AsyncOpenAI, str]:
        provider_name = provider or self._config.llm.default_provider
        if provider_name not in self._clients:
            raise ValueError(
                f"LLM provider '{provider_name}' not available. "
                f"Configured: {list(self._clients.keys())}"
            )
        return self._clients[provider_name], self._config.llm.providers[provider_name].model

    async def chat(
        self,
        messages: list[dict],
        provider: str | None = None,
        stream: bool = False,
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> str | AsyncGenerator[str, None]:
        """Send a chat completion request."""
        client, model = self._get_client(provider)
        logger.debug(f"LLM chat request: provider={provider or 'default'}, model={model}")

        if stream:
            return self._stream_chat(client, model, messages, temperature, max_tokens)
        else:
            response = await client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            return response.choices[0].message.content or ""

    async def _stream_chat(
        self,
        client: AsyncOpenAI,
        model: str,
        messages: list[dict],
        temperature: float,
        max_tokens: int | None,
    ) -> AsyncGenerator[str, None]:
        response = await client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=True,
        )
        async for chunk in response:
            if chunk.choices and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content

    def list_providers(self) -> list[str]:
        """List all configured and available providers."""
        return list(self._clients.keys())
