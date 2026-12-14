import pytest
import json
import time
from unittest.mock import MagicMock, patch
from pydantic import BaseModel, Field

from src.core.config.config import settings
from src.core.exceptions.base import ConfigurationException
from src.ai.llm.base import BaseLLMClient
from src.ai.llm.factory import get_llm_client
from src.ai.llm.mock import MockLLMClient
from src.ai.llm.gemini import GeminiLLMClient
from src.ai.llm.openai import OpenAILLMClient
from src.ai.llm.anthropic import AnthropicLLMClient
from src.ai.llm.local import LocalLLMClient
from src.ai.llm.utils import extract_json_string, parse_structured_json, sanitize_exception_message
from src.planner.models import TaskPlan, PlanStep, RiskLevel, PlanStatus, StepStatus

class DummySchema(BaseModel):
    name: str
    count: int

# ==========================================
# 1. Factory Provider Selection & Errors
# ==========================================

def test_factory_select_mock():
    settings.LLM_PROVIDER = "mock"
    client = get_llm_client()
    assert isinstance(client, MockLLMClient)
    assert client.health_check() is True

def test_factory_select_gemini():
    settings.LLM_PROVIDER = "gemini"
    settings.GEMINI_API_KEY = "test-gemini-key"
    client = get_llm_client()
    assert isinstance(client, GeminiLLMClient)
    settings.GEMINI_API_KEY = None

def test_factory_select_openai():
    settings.LLM_PROVIDER = "openai"
    settings.OPENAI_API_KEY = "sk-test-openai-key"
    client = get_llm_client()
    assert isinstance(client, OpenAILLMClient)
    settings.OPENAI_API_KEY = None

def test_factory_select_anthropic():
    settings.LLM_PROVIDER = "anthropic"
    settings.ANTHROPIC_API_KEY = "sk-ant-test-key"
    client = get_llm_client()
    assert isinstance(client, AnthropicLLMClient)
    settings.ANTHROPIC_API_KEY = None

def test_factory_select_local():
    settings.LLM_PROVIDER = "local"
    settings.LLM_BASE_URL = "http://localhost:11434/v1"
    client = get_llm_client()
    assert isinstance(client, LocalLLMClient)

def test_factory_unknown_provider_rejection():
    settings.LLM_PROVIDER = "unknown_ai_provider"
    with pytest.raises(ConfigurationException, match="Unsupported LLM provider"):
        get_llm_client()
    settings.LLM_PROVIDER = "mock"

def test_missing_api_keys():
    settings.LLM_API_KEY = None
    settings.OPENAI_API_KEY = None
    settings.ANTHROPIC_API_KEY = None
    settings.GEMINI_API_KEY = None

    with pytest.raises(ConfigurationException, match="OPENAI_API_KEY"):
        OpenAILLMClient()

    with pytest.raises(ConfigurationException, match="ANTHROPIC_API_KEY"):
        AnthropicLLMClient()

    with pytest.raises(ConfigurationException, match="GEMINI_API_KEY"):
        GeminiLLMClient()

# ==========================================
# 2. JSON Extraction & Parsing Layer (utils)
# ==========================================

def test_extract_json_raw():
    raw = '{"name": "test", "count": 5}'
    assert extract_json_string(raw) == raw

def test_extract_json_markdown():
    wrapped = '```json\n{"name": "test", "count": 10}\n```'
    assert extract_json_string(wrapped) == '{"name": "test", "count": 10}'

def test_extract_json_embedded():
    text = 'Here is your plan:\n{"name": "test", "count": 3}\nHope this helps!'
    assert extract_json_string(text) == '{"name": "test", "count": 3}'

def test_extract_json_empty_rejection():
    with pytest.raises(ValueError, match="empty response"):
        extract_json_string("")

    with pytest.raises(ValueError, match="empty response"):
        extract_json_string("   \n\t  ")

def test_extract_json_oversized_rejection():
    huge = "a" * 600000
    with pytest.raises(ValueError, match="exceeds maximum"):
        extract_json_string(huge)

def test_parse_structured_json_success():
    res = parse_structured_json('{"name": "unit", "count": 42}', DummySchema)
    assert isinstance(res, DummySchema)
    assert res.name == "unit"
    assert res.count == 42

def test_parse_structured_json_malformed():
    with pytest.raises(ValueError, match="Failed to decode JSON"):
        parse_structured_json('{"name": "unit", "count": ', DummySchema)

def test_parse_structured_json_schema_mismatch():
    with pytest.raises(ValueError, match="Schema validation failed"):
        parse_structured_json('{"name": "unit", "count": "not_an_int"}', DummySchema)

def test_sanitize_exception_message():
    secret = "sk-super-secret-key-12345"
    err = Exception(f"Failed to connect using key {secret} to server")
    sanitized = sanitize_exception_message(err, [secret])
    assert secret not in sanitized
    assert "[REDACTED_API_KEY]" in sanitized

# ==========================================
# 3. OpenAI Client Tests (Mocked SDK)
# ==========================================

def test_openai_generate_success():
    client = OpenAILLMClient(api_key="sk-test-mock-key")
    mock_choice = MagicMock()
    mock_choice.message.content = "Hello from OpenAI!"
    mock_response = MagicMock(choices=[mock_choice])
    
    with patch.object(client.client.chat.completions, "create", return_value=mock_response):
        out = client.generate("Hello")
        assert out == "Hello from OpenAI!"

def test_openai_generate_structured_success():
    client = OpenAILLMClient(api_key="sk-test-mock-key")
    mock_choice = MagicMock()
    mock_choice.message.content = '{"name": "OpenAI Plan", "count": 1}'
    mock_response = MagicMock(choices=[mock_choice])
    
    with patch.object(client.client.chat.completions, "create", return_value=mock_response):
        res = client.generate_structured("Plan request", DummySchema)
        assert isinstance(res, DummySchema)
        assert res.name == "OpenAI Plan"
        assert res.count == 1

def test_openai_auth_failure_no_secret_leak():
    client = OpenAILLMClient(api_key="sk-secret-token-abcdef123456")
    
    def raise_auth_err(*args, **kwargs):
        raise Exception("AuthenticationError: Invalid token sk-secret-token-abcdef123456 for org")
        
    with patch.object(client.client.chat.completions, "create", side_effect=raise_auth_err):
        with pytest.raises(RuntimeError) as exc_info:
            client.generate("ping")
        err_msg = str(exc_info.value)
        assert "sk-secret-token-abcdef123456" not in err_msg
        assert "[REDACTED_API_KEY]" in err_msg

def test_openai_rate_limit_and_timeout_retry():
    client = OpenAILLMClient(api_key="sk-test-mock-key")
    old_retries = settings.LLM_MAX_RETRIES
    settings.LLM_MAX_RETRIES = 2
    
    attempts = [0]
    def rate_limit_then_success(*args, **kwargs):
        attempts[0] += 1
        if attempts[0] == 1:
            raise Exception("RateLimitError: 429 Too Many Requests")
        choice = MagicMock()
        choice.message.content = "Recovered after rate limit"
        return MagicMock(choices=[choice])
        
    with patch.object(client.client.chat.completions, "create", side_effect=rate_limit_then_success):
        with patch("time.sleep", return_value=None):
            out = client.generate("test")
            assert out == "Recovered after rate limit"
            assert attempts[0] == 2
            
    settings.LLM_MAX_RETRIES = old_retries

def test_openai_health_check():
    client = OpenAILLMClient(api_key="sk-test-mock-key")
    with patch.object(client, "generate", return_value="pong"):
        assert client.health_check() is True
    with patch.object(client, "generate", side_effect=Exception("Unreachable")):
        assert client.health_check() is False

# ==========================================
# 4. Anthropic Client Tests (Mocked SDK)
# ==========================================

def test_anthropic_generate_success():
    client = AnthropicLLMClient(api_key="sk-ant-test-mock-key")
    mock_block = MagicMock()
    mock_block.text = "Hello from Claude!"
    mock_response = MagicMock(content=[mock_block])
    
    with patch.object(client.client.messages, "create", return_value=mock_response):
        out = client.generate("Hello")
        assert out == "Hello from Claude!"

def test_anthropic_generate_structured_tool_use():
    client = AnthropicLLMClient(api_key="sk-ant-test-mock-key")
    mock_block = MagicMock()
    mock_block.type = "tool_use"
    mock_block.input = {"name": "Anthropic Plan", "count": 7}
    mock_response = MagicMock(content=[mock_block])
    
    with patch.object(client.client.messages, "create", return_value=mock_response):
        res = client.generate_structured("Plan objective", DummySchema)
        assert isinstance(res, DummySchema)
        assert res.name == "Anthropic Plan"
        assert res.count == 7

def test_anthropic_generate_structured_text_fallback():
    client = AnthropicLLMClient(api_key="sk-ant-test-mock-key")
    # First attempt fails tool calling, falls back to plain prompt
    mock_block = MagicMock()
    mock_block.text = '```json\n{"name": "Fallback Claude", "count": 9}\n```'
    mock_response = MagicMock(content=[mock_block])
    
    attempts = [0]
    def tool_fail_then_text(*args, **kwargs):
        attempts[0] += 1
        if "tools" in kwargs:
            raise Exception("Tool calling not supported on model")
        return mock_response

    with patch.object(client.client.messages, "create", side_effect=tool_fail_then_text):
        res = client.generate_structured("Plan objective", DummySchema)
        assert res.name == "Fallback Claude"
        assert res.count == 9

def test_anthropic_auth_failure_no_secret_leak():
    client = AnthropicLLMClient(api_key="sk-ant-sensitive-key-999")
    
    with patch.object(client.client.messages, "create", side_effect=Exception("Invalid api_key sk-ant-sensitive-key-999")):
        with pytest.raises(RuntimeError) as exc_info:
            client.generate("ping")
        err_msg = str(exc_info.value)
        assert "sk-ant-sensitive-key-999" not in err_msg
        assert "[REDACTED_API_KEY]" in err_msg

# ==========================================
# 5. Local LLM Client Tests (Mocked SDK)
# ==========================================

def test_local_llm_generate_success():
    client = LocalLLMClient(base_url="http://localhost:11434/v1", model="llama3.2")
    mock_choice = MagicMock()
    mock_choice.message.content = "Hello from local Ollama!"
    mock_response = MagicMock(choices=[mock_choice])
    
    with patch.object(client.client.chat.completions, "create", return_value=mock_response):
        out = client.generate("Hello")
        assert out == "Hello from local Ollama!"

def test_local_llm_generate_structured_success():
    client = LocalLLMClient(base_url="http://localhost:11434/v1", model="llama3.2")
    mock_choice = MagicMock()
    mock_choice.message.content = '```json\n{"name": "Local Task", "count": 3}\n```'
    mock_response = MagicMock(choices=[mock_choice])
    
    with patch.object(client.client.chat.completions, "create", return_value=mock_response):
        res = client.generate_structured("Plan task", DummySchema)
        assert isinstance(res, DummySchema)
        assert res.name == "Local Task"
        assert res.count == 3

def test_local_llm_unreachable_endpoint():
    client = LocalLLMClient(base_url="http://localhost:9999/v1", model="llama3.2")
    old_retries = settings.LLM_MAX_RETRIES
    settings.LLM_MAX_RETRIES = 1
    
    with patch.object(client.client.chat.completions, "create", side_effect=ConnectionRefusedError("Connection refused to 9999")):
        with pytest.raises(RuntimeError, match="Local LLM generation failed"):
            client.generate("ping")
            
    settings.LLM_MAX_RETRIES = old_retries

# ==========================================
# 6. Gemini Client Tests (Mocked SDK)
# ==========================================

def test_gemini_generate_success():
    client = GeminiLLMClient(api_key="AIzaSyMockGeminiKey")
    mock_response = MagicMock(text="Hello from Gemini!")
    
    with patch.object(client.client.models, "generate_content", return_value=mock_response):
        out = client.generate("Hello")
        assert out == "Hello from Gemini!"

def test_gemini_generate_structured_success():
    client = GeminiLLMClient(api_key="AIzaSyMockGeminiKey")
    mock_response = MagicMock(text='{"name": "Gemini Plan", "count": 2}')
    
    with patch.object(client.client.models, "generate_content", return_value=mock_response):
        res = client.generate_structured("Plan task", DummySchema)
        assert isinstance(res, DummySchema)
        assert res.name == "Gemini Plan"
        assert res.count == 2

def test_gemini_auth_failure_no_secret_leak():
    client = GeminiLLMClient(api_key="AIzaSySecretGemini12345")
    
    with patch.object(client.client.models, "generate_content", side_effect=Exception("API key AIzaSySecretGemini12345 expired")):
        with pytest.raises(RuntimeError) as exc_info:
            client.generate("ping")
        err_msg = str(exc_info.value)
        assert "AIzaSySecretGemini12345" not in err_msg
        assert "[REDACTED_API_KEY]" in err_msg
