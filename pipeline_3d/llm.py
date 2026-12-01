"""Shared LLM call for the 3D agents.

Claude Opus 5.5 does the modeling decisions (briefing -> 3D spec, reference reading,
visual judging of the Blender renders). Abacus RouteLLM stays as a backup engine.
Inputs use the OpenAI-style content list the agents already build:
  [{"type": "text", "text": ...}, {"type": "image_url", "image_url": {"url": ...}}]
"""
import json
import re
import urllib.request
from typing import Dict, List, Union

from config import ABACUS_API_KEY, ABACUS_BASE_URL, ABACUS_MODEL, ANTHROPIC_API_KEY

CLAUDE_MODELING_MODEL = "claude-opus-5-5"

Content = Union[str, List[Dict]]


def has_llm() -> bool:
    return bool(ANTHROPIC_API_KEY or ABACUS_API_KEY)


def _to_claude_blocks(content: Content) -> List[Dict]:
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    blocks: List[Dict] = []
    for part in content:
        if part.get("type") == "text":
            blocks.append({"type": "text", "text": part["text"]})
        elif part.get("type") == "image_url":
            url = part["image_url"]["url"]
            m = re.match(r"^data:(image/[a-zA-Z+]+);base64,(.*)$", url, flags=re.S)
            if m:
                blocks.append({"type": "image", "source": {"type": "base64", "media_type": m.group(1), "data": m.group(2)}})
            elif url.startswith("http"):
                blocks.append({"type": "image", "source": {"type": "url", "url": url}})
    # Images first, instructions last, works best for vision prompts.
    return sorted(blocks, key=lambda b: 0 if b["type"] == "image" else 1)


def _ask_claude(content: Content, max_tokens: int) -> str:
    import anthropic  # installed by the workflow (pip install anthropic)

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    with client.messages.stream(
        model=CLAUDE_MODELING_MODEL,
        max_tokens=max_tokens,
        thinking={"type": "adaptive"},
        output_config={"effort": "high"},
        messages=[{"role": "user", "content": _to_claude_blocks(content)}],
    ) as stream:
        msg = stream.get_final_message()
    if msg.stop_reason == "refusal":
        raise RuntimeError("Claude refused the request")
    text = "".join(b.text for b in msg.content if b.type == "text").strip()
    if not text:
        raise RuntimeError(f"Empty Claude answer (stop_reason={msg.stop_reason})")
    return text


def _ask_abacus(content: Content, timeout: int) -> str:
    payload = json.dumps({
        "model": ABACUS_MODEL,
        "temperature": 0.1,
        "messages": [{"role": "user", "content": content}],
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{ABACUS_BASE_URL}/chat/completions",
        data=payload,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {ABACUS_API_KEY}"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"]


def ask_json(content: Content, timeout: int = 30, max_tokens: int = 16000) -> Dict:
    """Ask Claude Opus (then Abacus) and parse the first JSON object of the answer."""
    errors = []
    engines = []
    if ANTHROPIC_API_KEY:
        engines.append(("claude-opus", lambda: _ask_claude(content, max_tokens)))
    if ABACUS_API_KEY:
        engines.append(("abacus", lambda: _ask_abacus(content, timeout)))
    for name, call in engines:
        try:
            text = call()
            text = re.sub(r"^```json\s*|\s*```$", "", text.strip(), flags=re.MULTILINE)
            match = re.search(r"\{[\s\S]*\}", text)
            parsed = json.loads(match.group(0) if match else text)
            print(f"[llm] answered by {name}")
            return parsed
        except Exception as e:  # try the next engine
            errors.append(f"{name}: {e}")
    raise RuntimeError("; ".join(errors) or "no LLM key configured")
