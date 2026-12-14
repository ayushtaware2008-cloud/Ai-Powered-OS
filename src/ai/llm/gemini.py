import time
from typing import Type, Optional
from pydantic import BaseModel
from src.ai.llm.base import BaseLLMClient
from src.ai.llm.utils import parse_structured_json, sanitize_exception_message
from src.core.config.config import settings
from src.core.exceptions.base import ConfigurationException
from src.core.logging.logger import logger

class GeminiLLMClient(BaseLLMClient):
    """Client for Google GenAI services using the official google-genai SDK."""

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        self.api_key = api_key or settings.GEMINI_API_KEY or settings.LLM_API_KEY
        if not self.api_key:
            raise ConfigurationException("GEMINI_API_KEY (or LLM_API_KEY) is not configured in settings.")
            
        self.model = model or settings.LLM_MODEL or "gemini-1.5-flash"

        try:
            from google import genai
            self.genai = genai
            self.client = genai.Client(api_key=self.api_key)
        except ImportError:
            raise ImportError(
                "The 'google-genai' package is required to use the Gemini provider. "
                "Install it using: pip install google-genai"
            )

    def generate(self, prompt: str) -> str:
        """Send a free-form text prompt to Gemini and return the text response."""
        from google.genai import types
        
        last_err = None
        for attempt in range(settings.LLM_MAX_RETRIES):
            try:
                response = self.client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=settings.LLM_TEMPERATURE
                    )
                )
                if not response.text:
                    raise ValueError("Gemini returned empty text response.")
                return response.text
            except Exception as e:
                last_err = e
                sanitized_err = sanitize_exception_message(e, [self.api_key])
                logger.warning(f"Gemini generate attempt {attempt + 1} failed: {sanitized_err}")
                if attempt < settings.LLM_MAX_RETRIES - 1:
                    time.sleep(2 ** attempt)

        sanitized_msg = sanitize_exception_message(last_err, [self.api_key]) if last_err else "Unknown error"
        raise RuntimeError(f"Gemini generation failed after {settings.LLM_MAX_RETRIES} retries. Error: {sanitized_msg}")

    def generate_structured(self, prompt: str, response_schema: Type[BaseModel]) -> BaseModel:
        """Send a prompt requesting structured JSON output conforming to the response_schema."""
        from google.genai import types
        
        last_err = None
        for attempt in range(settings.LLM_MAX_RETRIES):
            try:
                response = self.client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=response_schema,
                        temperature=settings.LLM_TEMPERATURE
                    )
                )
                if not response.text:
                    raise ValueError("Gemini returned empty structured response.")
                return parse_structured_json(response.text, response_schema)
            except Exception as e:
                last_err = e
                sanitized_err = sanitize_exception_message(e, [self.api_key])
                logger.warning(f"Gemini structured generate attempt {attempt + 1} failed: {sanitized_err}")
                if attempt < settings.LLM_MAX_RETRIES - 1:
                    time.sleep(2 ** attempt)

        sanitized_msg = sanitize_exception_message(last_err, [self.api_key]) if last_err else "Unknown error"
        raise RuntimeError(f"Gemini structured generation failed after {settings.LLM_MAX_RETRIES} retries. Error: {sanitized_msg}")

    def health_check(self) -> bool:
        """Verify that Gemini credentials and endpoint are functional."""
        try:
            self.generate(prompt="ping")
            return True
        except Exception:
            return False
