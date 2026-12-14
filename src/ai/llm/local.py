import time
from typing import Type, Optional
from pydantic import BaseModel
from src.ai.llm.base import BaseLLMClient
from src.ai.llm.utils import parse_structured_json, sanitize_exception_message
from src.core.config.config import settings
from src.core.exceptions.base import ConfigurationException
from src.core.logging.logger import logger

class LocalLLMClient(BaseLLMClient):
    """Client for local, offline OpenAI-compatible inference servers (Ollama, vLLM, LM Studio, llama.cpp)."""

    def __init__(self, base_url: Optional[str] = None, model: Optional[str] = None, api_key: Optional[str] = None):
        self.base_url = base_url or settings.LLM_BASE_URL or "http://localhost:11434/v1"
        if not self.base_url:
            raise ConfigurationException("LLM_BASE_URL must be configured for the local provider.")

        self.model = model or settings.LOCAL_MODEL or settings.LLM_MODEL or "llama3.2"
        # Local endpoints typically do not require authentication, but the OpenAI SDK requires a non-empty string
        self.api_key = api_key or settings.LLM_API_KEY or "local-no-key-required"

        try:
            from openai import OpenAI
            self.client = OpenAI(
                base_url=self.base_url,
                api_key=self.api_key,
                timeout=float(settings.LLM_TIMEOUT_SECONDS),
                max_retries=0  # Handled explicitly with exponential backoff
            )
        except ImportError:
            raise ImportError(
                "The 'openai' package is required to communicate with local endpoints. "
                "Install it using: pip install openai"
            )

    def generate(self, prompt: str) -> str:
        """Send a free-form text prompt to the local endpoint and return the text response."""
        last_err = None
        for attempt in range(settings.LLM_MAX_RETRIES):
            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=settings.LLM_TEMPERATURE
                )
                if not response.choices or not response.choices[0].message.content:
                    raise ValueError("Local LLM endpoint returned empty text response.")
                return response.choices[0].message.content
            except Exception as e:
                last_err = e
                sanitized_err = sanitize_exception_message(e, [self.api_key])
                logger.warning(f"Local LLM generate attempt {attempt + 1} failed: {sanitized_err}")
                if attempt < settings.LLM_MAX_RETRIES - 1:
                    time.sleep(2 ** attempt)

        sanitized_msg = sanitize_exception_message(last_err, [self.api_key]) if last_err else "Unknown error"
        raise RuntimeError(f"Local LLM generation failed after {settings.LLM_MAX_RETRIES} retries. Error: {sanitized_msg}")

    def generate_structured(self, prompt: str, response_schema: Type[BaseModel]) -> BaseModel:
        """Send a prompt and return a structured Pydantic model response parsed from the local LLM output."""
        system_instruction = (
            f"You are AIOS, an AI-native operating system planner. "
            f"You MUST output ONLY valid JSON matching the following JSON Schema for {response_schema.__name__}:\n"
            f"{response_schema.model_json_schema()}\n"
            f"Do not include any other markdown or conversational filler."
        )

        full_prompt = f"{system_instruction}\n\nUser Prompt:\n{prompt}"
        last_err = None

        for attempt in range(settings.LLM_MAX_RETRIES):
            try:
                # Try with response_format json_object first
                try:
                    response = self.client.chat.completions.create(
                        model=self.model,
                        messages=[
                            {"role": "system", "content": system_instruction},
                            {"role": "user", "content": prompt}
                        ],
                        response_format={"type": "json_object"},
                        temperature=settings.LLM_TEMPERATURE
                    )
                except Exception:
                    # Fallback for local models that do not support response_format
                    response = self.client.chat.completions.create(
                        model=self.model,
                        messages=[{"role": "user", "content": full_prompt}],
                        temperature=settings.LLM_TEMPERATURE
                    )

                if not response.choices or not response.choices[0].message.content:
                    raise ValueError("Local LLM returned empty structured response.")

                content = response.choices[0].message.content
                return parse_structured_json(content, response_schema)
            except Exception as e:
                last_err = e
                sanitized_err = sanitize_exception_message(e, [self.api_key])
                logger.warning(f"Local LLM structured generate attempt {attempt + 1} failed: {sanitized_err}")
                if attempt < settings.LLM_MAX_RETRIES - 1:
                    time.sleep(2 ** attempt)

        sanitized_msg = sanitize_exception_message(last_err, [self.api_key]) if last_err else "Unknown error"
        raise RuntimeError(f"Local LLM structured generation failed after {settings.LLM_MAX_RETRIES} retries. Error: {sanitized_msg}")

    def health_check(self) -> bool:
        """Verify that the local endpoint is reachable."""
        try:
            self.generate(prompt="ping")
            return True
        except Exception:
            return False
