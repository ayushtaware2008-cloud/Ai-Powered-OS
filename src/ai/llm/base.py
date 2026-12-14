from abc import ABC, abstractmethod
from typing import Type
from pydantic import BaseModel

class BaseLLMClient(ABC):
    """Abstract interface defining required client operations for LLM providers."""

    @abstractmethod
    def generate(self, prompt: str) -> str:
        """Send a free-form text prompt to the LLM and return the string response."""
        pass

    @abstractmethod
    def generate_structured(self, prompt: str, response_schema: Type[BaseModel]) -> BaseModel:
        """Send a prompt requesting structured JSON output conforming to the response_schema."""
        pass

    @abstractmethod
    def health_check(self) -> bool:
        """Perform a simple check to verify if the LLM provider is available."""
        pass
