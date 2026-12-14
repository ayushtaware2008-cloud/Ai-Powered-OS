import time
from typing import Type, Optional
from pydantic import BaseModel
from src.ai.llm.base import BaseLLMClient
from src.ai.llm.utils import parse_structured_json, sanitize_exception_message
from src.core.config.config import settings
from src.core.exceptions.base import ConfigurationException
from src.core.logging.logger import logger

class OpenAILLMClient(BaseLLMClient):
    """Client for OpenAI LLM services using the official openai SDK."""

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None, base_url: Optional[str] = None):
        self.api_key = api_key or settings.OPENAI_API_KEY or settings.LLM_API_KEY
        if not self.api_key:
            raise ConfigurationException("OPENAI_API_KEY (or LLM_API_KEY) is not configured in settings.")
            
        self.model = model or settings.OPENAI_MODEL or settings.LLM_MODEL or "gpt-4o-mini"
        self.base_url = base_url
        
        try:
            from openai import OpenAI
            self.client = OpenAI(
                api_key=self.api_key,
                base_url=self.base_url,
                timeout=float(settings.LLM_TIMEOUT_SECONDS),
                max_retries=0  # Handled explicitly with exponential backoff
            )
        except ImportError:
            raise ImportError(
                "The 'openai' package is required to use the OpenAI provider. "
                "Install it using: pip install openai"
            )

    def generate(self, prompt: str) -> str:
        """Send a free-form text prompt to OpenAI and return the text response."""
        last_err = None
        for attempt in range(settings.LLM_MAX_RETRIES):
            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=settings.LLM_TEMPERATURE
                )
                if not response.choices or not response.choices[0].message.content:
                    raise ValueError("OpenAI returned empty text response.")
                return response.choices[0].message.content
            except Exception as e:
                last_err = e
                sanitized_err = sanitize_exception_message(e, [self.api_key])
                logger.warning(f"OpenAI generate attempt {attempt + 1} failed: {sanitized_err}")
                if attempt < settings.LLM_MAX_RETRIES - 1:
                    time.sleep(2 ** attempt)
                    
        sanitized_msg = sanitize_exception_message(last_err, [self.api_key]) if last_err else "Unknown error"
        raise RuntimeError(f"OpenAI generation failed after {settings.LLM_MAX_RETRIES} retries. Error: {sanitized_msg}")

    def generate_structured(self, prompt: str, response_schema: Type[BaseModel]) -> BaseModel:
        """Send a prompt and return a structured Pydantic model response."""
        system_instruction = (
            f"You are AIOS, an AI-native operating system planner. "
            f"You MUST output ONLY valid JSON matching the following JSON Schema for {response_schema.__name__}:\n"
            f"{response_schema.model_json_schema()}\n"
            f"Do not include any commentary outside the JSON object."
        )

        full_prompt = f"{system_instruction}\n\n{prompt}"
        last_err = None

        for attempt in range(settings.LLM_MAX_RETRIES):
            try:
                # Use response_format json_object for reliability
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
                    # Fallback without response_format if model/endpoint does not support json_object mode
                    response = self.client.chat.completions.create(
                        model=self.model,
                        messages=[{"role": "user", "content": full_prompt}],
                        temperature=settings.LLM_TEMPERATURE
                    )

                if not response.choices or not response.choices[0].message.content:
                    raise ValueError("OpenAI returned empty structured response.")
                    
                content = response.choices[0].message.content
                return parse_structured_json(content, response_schema)
            except Exception as e:
                last_err = e
                sanitized_err = sanitize_exception_message(e, [self.api_key])
                logger.warning(f"OpenAI structured generate attempt {attempt + 1} failed: {sanitized_err}")
                if attempt < settings.LLM_MAX_RETRIES - 1:
                    time.sleep(2 ** attempt)

        sanitized_msg = sanitize_exception_message(last_err, [self.api_key]) if last_err else "Unknown error"
        raise RuntimeError(f"OpenAI structured generation failed after {settings.LLM_MAX_RETRIES} retries. Error: {sanitized_msg}")

    def health_check(self) -> bool:
        """Verify that OpenAI API credentials and endpoint are functional."""
        try:
            self.generate(prompt="ping")
            return True
        except Exception:
            return False
