import re

def sanitize_string(val: str) -> str:
    """Sanitizes dynamic system strings to prevent prompt injection and control characters."""
    if not val:
        return ""
    # Strip non-printable or control characters
    sanitized = "".join(ch for ch in val if ch.isprintable())
    # Defang common prompt injection delimiters / commands
    sanitized = re.sub(r'(?i)ignore\s+all\s+previous\s+instructions', "[DEFANGED_INSTRUCTION]", sanitized)
    sanitized = re.sub(r'(?i)system\s+instruction', "[DEFANGED_INSTRUCTION]", sanitized)
    # Neutralize dangerous boundary markdown symbols
    sanitized = sanitized.replace("`", "'").replace("<", "&lt;").replace(">", "&gt;")
    return sanitized
