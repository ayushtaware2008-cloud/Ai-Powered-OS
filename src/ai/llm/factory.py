from src.ai.llm.base import BaseLLMClient
from src.ai.llm.mock import MockLLMClient
from src.ai.llm.gemini import GeminiLLMClient
from src.ai.llm.openai import OpenAILLMClient
from src.ai.llm.anthropic import AnthropicLLMClient
from src.ai.llm.local import LocalLLMClient
from src.core.config.config import settings
from src.core.exceptions.base import ConfigurationException

def get_llm_client() -> BaseLLMClient:
    """Resolve and return the configured LLM client instance."""
    provider = settings.LLM_PROVIDER.lower().strip()
    
    if provider == "mock":
        return MockLLMClient()
    elif provider == "gemini":
        return GeminiLLMClient()
    elif provider == "openai":
        return OpenAILLMClient()
    elif provider == "anthropic":
        return AnthropicLLMClient()
    elif provider == "local":
        return LocalLLMClient()
    else:
        raise ConfigurationException(
            f"Unsupported LLM provider: '{provider}'. Supported providers are: "
            f"'mock', 'gemini', 'openai', 'anthropic', 'local'."
        )
