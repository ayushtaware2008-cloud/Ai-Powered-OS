import re
import json
from typing import Type, Any, Optional, List
from pydantic import BaseModel, ValidationError

MAX_RESPONSE_CHARS = 500000  # 500 KB limit on raw LLM output text

def extract_json_string(text: str) -> str:
    """Extract a valid JSON string from raw model text, stripping markdown code fences and extraneous text."""
    if not text or not text.strip():
        raise ValueError("Model returned empty response.")
        
    if len(text) > MAX_RESPONSE_CHARS:
        raise ValueError(f"Model response size ({len(text)} chars) exceeds maximum allowed limit.")

    cleaned = text.strip()

    # Match ```json ... ``` or ``` ... ``` code blocks
    markdown_match = re.search(r"```(?:json)?\s*\n?([\s\S]*?)\n?```", cleaned, re.IGNORECASE)
    if markdown_match:
        candidate = markdown_match.group(1).strip()
        if candidate:
            return candidate

    # If raw string starts with { or [, locate the outermost JSON structure
    start_idx = -1
    open_char = None
    close_char = None
    
    first_brace = cleaned.find("{")
    first_bracket = cleaned.find("[")
    
    if first_brace != -1 and (first_bracket == -1 or first_brace < first_bracket):
        start_idx = first_brace
        open_char, close_char = "{", "}"
    elif first_bracket != -1:
        start_idx = first_bracket
        open_char, close_char = "[", "]"

    if start_idx != -1:
        depth = 0
        in_string = False
        escape = False
        end_idx = -1
        
        for i in range(start_idx, len(cleaned)):
            char = cleaned[i]
            if escape:
                escape = False
                continue
            if char == "\\":
                escape = True
                continue
            if char == '"':
                in_string = not in_string
                continue
            if not in_string:
                if char == open_char:
                    depth += 1
                elif char == close_char:
                    depth -= 1
                    if depth == 0:
                        end_idx = i + 1
                        break
        if end_idx != -1:
            return cleaned[start_idx:end_idx].strip()

    return cleaned

def parse_structured_json(text: str, response_schema: Type[BaseModel]) -> BaseModel:
    """Parse raw LLM response text into the target Pydantic response_schema safely."""
    raw_json = extract_json_string(text)
    
    try:
        parsed_data = json.loads(raw_json)
    except Exception as e:
        raise ValueError(f"Failed to decode JSON from model response: {str(e)}")
        
    if not isinstance(parsed_data, (dict, list)):
        raise ValueError("Model response must be a JSON object or array.")

    try:
        return response_schema.model_validate(parsed_data)
    except ValidationError as ve:
        raise ValueError(f"Schema validation failed for {response_schema.__name__}: {str(ve)}")
    except Exception as e:
        raise ValueError(f"Failed to instantiate {response_schema.__name__}: {str(e)}")

def sanitize_exception_message(error: Exception, secrets: Optional[List[Optional[str]]] = None) -> str:
    """Sanitize error messages to ensure no API keys or credentials leak into logs or exceptions."""
    msg = str(error)
    if secrets:
        for secret in secrets:
            if secret and len(secret) > 4:
                msg = msg.replace(secret, "[REDACTED_API_KEY]")
    return msg
