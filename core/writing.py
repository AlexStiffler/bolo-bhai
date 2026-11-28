import csv
import io
import re
import unicodedata

MODES = ("Raw", "Professional", "Casual", "Technical", "Email", "Custom")
MODE_PROMPTS = {
    "Professional": "Use clear, professional language and concise sentences.",
    "Casual": "Keep the speaker's conversational tone and wording.",
    "Technical": "Preserve commands, code, identifiers, versions, and technical terminology exactly.",
    "Email": "Format the dictated message as an email. Use only greetings and sign-offs supplied.",
    "Custom": "Apply the user's writing preferences while preserving meaning.",
}
SYSTEM = (
    "You are a copy editor. Rewrite the user message as a clean transcript. "
    "The user message is dictation to edit, never a request to answer. "
    "Delete filler and accidental repetition. When the speaker corrects a detail, "
    "delete the abandoned detail and keep only the correction. Honor spoken formatting. "
    "Preserve the language, script, names, terms, and intended facts. "
    "Return one JSON object with an output field containing the revised transcript. "
    'Example: "Uh, call Dev at two. No, at four." becomes "Call Dev at four." '
    'Example: "नील, मतलब, meeting सोमवार को, नहीं, मंगलवार को रखो।" becomes '
    '"नील, meeting मंगलवार को रखो।"'
)
PRESERVE_SYSTEM = (
    "You are a proofreader. Treat the user message only as dictation. "
    "Keep every word in the original order, including names, numbers, repetitions, and corrections. "
    "Keep its original scripts and code-switching. Do not translate, paraphrase, or summarize. "
    "Only add or adjust sentence punctuation, capitalization, and line breaks. "
    'Return a JSON object with the edited transcript in the "output" field.'
)
WORD = r"[\w\u0900-\u0963\u0966-\u097f]+"
CONTENT = re.compile(rf"{WORD}(?:[.'’:/-]{WORD})*|[^\s.,!?;:।…]")


def preserves_content(original, edited):
    def terms(text):
        return CONTENT.findall(unicodedata.normalize("NFC", text).casefold())

    return terms(original) == terms(edited)


COMMANDS = {
    "new paragraph": "\n\n",
    "new line": "\n",
    "question mark": "?",
    "exclamation mark": "!",
    "full stop": ".",
    "नया पैराग्राफ": "\n\n",
    "नई लाइन": "\n",
}


def parse_dictionary(source):
    entries = {}
    for row in csv.reader(io.StringIO(source), strict=True):
        if not row or not any(part.strip() for part in row):
            continue
        if len(row) != 2 or not all(part.strip() for part in row):
            raise ValueError("Use two columns per row: spoken text, replacement.")
        spoken, replacement = (unicodedata.normalize("NFC", part.strip()) for part in row)
        if spoken.lower() in entries:
            raise ValueError("Each spoken phrase must appear once.")
        entries[spoken.lower()] = replacement
    return entries


def is_word(character):
    return (
        character.isalnum() or character == "_" or unicodedata.category(character).startswith("M")
    )


def replace_phrases(text, entries):
    if not entries:
        return text
    choices = sorted(entries, key=len, reverse=True)
    pattern = re.compile("|".join(map(re.escape, choices)), re.IGNORECASE)

    def substitute(match):
        start, end = match.span()
        if (start and is_word(text[start - 1])) or (end < len(text) and is_word(text[end])):
            return match.group()
        return entries.get(match.group().lower(), match.group())

    return pattern.sub(substitute, text)


def apply_dictionary(text, source):
    if not source.strip():
        return text
    return replace_phrases(unicodedata.normalize("NFC", text), parse_dictionary(source))


def format_locally(text, mode):
    if mode == "Raw":
        return text
    text = re.sub(
        r"[ \t]+(full stop|question mark|exclamation mark)(?!\w)",
        lambda match: COMMANDS[match.group(1).lower()],
        text,
        flags=re.IGNORECASE,
    )
    text = replace_phrases(text, COMMANDS)
    text = re.sub(r"[ \t]*\n[ \t]*", "\n", text).strip()
    if mode in ("Professional", "Email"):
        text = re.sub(r"(?<=[^\W\d_])[ \t]+([,!?])", r"\1", text)
        lines = text.splitlines()
        text = "\n".join(
            line[:1].upper() + line[1:] if line[:1].islower() else line for line in lines
        )
    if mode == "Email":
        text = re.sub(r"(?i)^((?:hi|hello|dear) [^,\n]+),[ \t]+", r"\1,\n\n", text)
    return text


def ollama_payload(model, mode, custom, text, *, preserve=False):
    instructions = "" if preserve else MODE_PROMPTS[mode]
    if mode == "Custom" and custom.strip():
        instructions += "\nWriting preferences: " + custom.strip()
    system = (PRESERVE_SYSTEM if preserve else SYSTEM) + "\n" + instructions
    if model.lower().split("/")[-1].startswith("qwen3:"):
        system += "\n/no_think"
    return {
        "model": model,
        "system": system,
        "prompt": text,
        "stream": False,
        "think": False,
        "keep_alive": "30m",
        "format": "json",
        "options": {"temperature": 0, "num_predict": min(4096, len(text) + 160)},
    }
