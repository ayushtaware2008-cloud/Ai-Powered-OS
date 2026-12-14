import time
from typing import Type, Optional
from pydantic import BaseModel
from src.ai.llm.base import BaseLLMClient
from src.ai.llm.utils import parse_structured_json, sanitize_exception_message
from src.core.config.config import settings
from src.core.exceptions.base import ConfigurationException
from src.core.logging.logger import logger

class AnthropicLLMClient(BaseLLMClient):
    """Client for Anthropic Claude services using the official anthropic SDK."""

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        self.api_key = api_key or settings.ANTHROPIC_API_KEY or settings.LLM_API_KEY
        if not self.api_key:
            raise ConfigurationException("ANTHROPIC_API_KEY (or LLM_API_KEY) is not configured in settings.")

        self.model = model or settings.ANTHROPIC_MODEL or settings.LLM_MODEL or "claude-3-5-sonnet-20241022"

        try:
            from anthropic import Anthropic
            self.client = Anthropic(
                api_key=self.api_key,
                timeout=float(settings.LLM_TIMEOUT_SECONDS),
                max_retries=0  # Handled explicitly with exponential backoff
            )
        except ImportError:
            raise ImportError(
                "The 'anthropic' package is required to use the Anthropic provider. "
                "Install it using: pip install anthropic"
            )

    def generate(self, prompt: str) -> str:
        """Send a free-form text prompt to Anthropic Claude and return the text response."""
        last_err = None
        for attempt in range(settings.LLM_MAX_RETRIES):
            try:
                response = self.client.messages.create(
                    model=self.model,
                    max_tokens=4096,
                    temperature=settings.LLM_TEMPERATURE,
                    messages=[{"role": "user", "content": prompt}]
                )
                if not response.content:
                    raise ValueError("Anthropic returned empty content.")
                # Concatenate all text blocks
                text_parts = [block.text for block in response.content if hasattr(block, "text")]
                text = "".join(text_parts).strip()
                if not text:
                    raise ValueError("Anthropic returned empty text response.")
                return text
            except Exception as e:
                last_err = e
                sanitized_err = sanitize_exception_message(e, [self.api_key])
                logger.warning(f"Anthropic generate attempt {attempt + 1} failed: {sanitized_err}")
                if attempt < settings.LLM_MAX_RETRIES - 1:
                    time.sleep(2 ** attempt)

        sanitized_msg = sanitize_exception_message(last_err, [self.api_key]) if last_err else "Unknown error"
        raise RuntimeError(f"Anthropic generation failed after {settings.LLM_MAX_RETRIES} retries. Error: {sanitized_msg}")

    def generate_structured(self, prompt: str, response_schema: Type[BaseModel]) -> BaseModel:
        """Send a prompt requesting structured output conforming to the response_schema."""
        tool_name = f"record_{response_schema.__name__.lower()}"
        tool_schema = {
            "name": tool_name,
            "description": f"Output the structured data conforming to {response_schema.__name__}",
            "input_schema": response_schema.model_json_schema()
        }

        last_err = None
        for attempt in range(settings.LLM_MAX_RETRIES):
            try:
                try:
                    # Attempt tool-calling for deterministic structured outputs
                    response = self.client.messages.create(
                        model=self.model,
                        max_tokens=4096,
                        temperature=settings.LLM_TEMPERATURE,
                        tools=[tool_schema],
                        tool_choice={"type": "tool", "name": tool_name},
                        messages=[{"role": "user", "content": prompt}]
                    )
                    # Check for tool_use block
                    for block in response.content:
                        if hasattr(block, "type") and block.type == "tool_use" and hasattr(block, "input"):
                            return response_schema.model_validate(block.input)
                except Exception:
                    pass

                # Fallback: Plain prompt with JSON instruction
                system_instruction = (
                    f"You are AIOS, an AI-native operating system planner. "
                    f"You MUST output ONLY valid JSON matching the following schema for {response_schema.__name__}:\n"
                    f"{response_schema.model_json_schema()}\n"
                    f"Do not include any other text."
                )
                response = self.client.messages.create(
                    model=self.model,
                    max_tokens=4096,
                    temperature=settings.LLM_TEMPERATURE,
                    system=system_instruction,
                    messages=[{"role": "user", "content": prompt}]
                )
                if not response.content:
                    raise ValueError("Anthropic returned empty response.")
                text_parts = [block.text for block in response.content if hasattr(block, "text")]
                text = "".join(text_parts).strip()
                return parse_structured_json(text, response_schema)

            except Exception as e:
                last_err = e
                sanitized_err = sanitize_exception_message(e, [self.api_key])
                logger.warning(f"Anthropic structured generate attempt {attempt + 1} failed: {sanitized_err}")
                if attempt < settings.LLM_MAX_RETRIES - 1:
                    time.sleep(2 ** attempt)

        sanitized_msg = sanitize_exception_message(last_err, [self.api_key]) if last_err else "Unknown error"
        raise RuntimeError(f"Anthropic structured generation failed after {settings.LLM_MAX_RETRIES} retries. Error: {sanitized_msg}")

    def health_check(self) -> bool:
        """Verify that Anthropic API credentials and endpoint are functional."""
        try:
            self.generate(prompt="ping")
            return True
        except Exception:
            return False
