import re

def clean_text(text: str) -> str:
    """Basic text cleanup: normalize spaces, strip trailing quotes and weird characters."""
    if not isinstance(text, str):
        return ""
    text = re.sub(r"\s+", " ", text).strip()
    return text

def format_input_text(subject: str, description: str) -> str:
    """
    Format subject and description into a single unified input text for the transformer model.
    Format: 'Subject: <subject> | Description: <description>'
    """
    cleaned_sub = clean_text(subject)
    cleaned_desc = clean_text(description)
    return f"Subject: {cleaned_sub} | Description: {cleaned_desc}"
