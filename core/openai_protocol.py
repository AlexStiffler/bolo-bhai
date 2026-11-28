import json

from core.writing import PRESERVE_SYSTEM

MODEL = "gpt-4.1-mini"
ENDPOINT = "https://api.openai.com/v1/responses"


def request_body(text, custom=""):
    return {
        "model": MODEL,
        "store": False,
        "instructions": PRESERVE_SYSTEM + ("\n" + custom if custom else ""),
        "input": text,
        "max_output_tokens": min(4096, len(text) + 160),
        "text": {
            "format": {
                "type": "json_schema",
                "name": "proofread_transcript",
                "strict": True,
                "schema": {
                    "type": "object",
                    "properties": {"output": {"type": "string"}},
                    "required": ["output"],
                    "additionalProperties": False,
                },
            }
        },
    }


def read_edit(raw):
    try:
        response = json.loads(raw)
        if response.get("status") != "completed":
            return None
        for message in response.get("output", []):
            if message.get("type") == "message":
                for content in message.get("content", []):
                    if content.get("type") == "output_text":
                        edit = json.loads(content["text"]).get("output")
                        if isinstance(edit, str) and edit.strip():
                            return edit.strip()
    except (AttributeError, KeyError, TypeError, ValueError):
        pass
    return None
