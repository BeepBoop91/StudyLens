"""
StudyLens Ollama integration.

Provides the interface between StudyLens and a local Ollama model.

The Ollama request uses dynamic context sizing so long lectures do not
silently lose large portions of their input because Ollama falls back
to a small default context window.

Context sizing is based on:

    estimated prompt tokens
    + response headroom
    + safety margin

The resulting value is rounded upward and capped at the configured
maximum context size.

If the estimated request exceeds the maximum safe context size,
StudyLens fails before calling Ollama rather than allowing silent
truncation.
"""

from __future__ import annotations

import json
import math
import urllib.error
import urllib.request


OLLAMA_URL = "http://localhost:11434/api/chat"

# Maximum context we are currently willing to request automatically.
#
# 65,536 is deliberately a conservative ceiling rather than assuming
# that the model's architectural 262,144-token maximum is appropriate
# for a 16 GB unified-memory Mac.
MAX_CONTEXT_TOKENS = 65_536

# Extra space reserved for the generated lecture notes.
#
# StudyLens is intentionally instructed to produce thorough notes, so
# this needs to be large enough that generation itself does not become
# the limiting factor.
RESPONSE_HEADROOM_TOKENS = 8_192

# Character-based token estimation is only an approximation.
#
# StudyLens prompts contain Markdown, LaTeX and punctuation, which can
# tokenize less efficiently than ordinary English prose. Therefore we
# deliberately overestimate the prompt size.
PROMPT_SAFETY_MARGIN = 0.20

# Context sizes are rounded upward to this boundary.
CONTEXT_ROUNDING = 4_096


class OllamaError(RuntimeError):
    """Raised when communication with Ollama or request validation fails."""


def estimate_tokens(text: str) -> int:
    """
    Estimate the number of tokens in text.

    This intentionally uses a conservative character-based estimate
    rather than assuming that four characters always equal one token.

    The raw estimate is approximately one token per four characters,
    followed by a safety margin to reduce the chance of underestimating
    prompts containing LaTeX and Markdown.
    """

    if not text:
        return 0

    raw_estimate = math.ceil(len(text) / 4)

    adjusted_estimate = math.ceil(
        raw_estimate * (1.0 + PROMPT_SAFETY_MARGIN)
    )

    return adjusted_estimate


def calculate_context_size(
    system_prompt: str,
    user_prompt: str,
) -> tuple[int, int]:
    """
    Calculate the required Ollama context size.

    Returns:

        (context_size, estimated_prompt_tokens)

    The context consists of:

        estimated prompt tokens
        + response headroom

    The result is rounded upward to CONTEXT_ROUNDING.

    Raises OllamaError if the request would exceed
    MAX_CONTEXT_TOKENS.
    """

    combined_prompt = f"{system_prompt}\n{user_prompt}"

    estimated_prompt_tokens = estimate_tokens(combined_prompt)

    required_tokens = (
        estimated_prompt_tokens
        + RESPONSE_HEADROOM_TOKENS
    )

    if required_tokens > MAX_CONTEXT_TOKENS:
        raise OllamaError(
            "\n"
            "StudyLens refused to send the request to Ollama because "
            "the lecture is too large for the current automatic context "
            "limit.\n\n"
            f"Estimated prompt tokens: {estimated_prompt_tokens:,}\n"
            f"Response headroom: {RESPONSE_HEADROOM_TOKENS:,}\n"
            f"Estimated required context: {required_tokens:,}\n"
            f"Maximum allowed context: {MAX_CONTEXT_TOKENS:,}\n\n"
            "No lecture content was silently truncated.\n"
            "Consider processing the lecture in smaller sections or "
            "raising the configured context ceiling after verifying "
            "that the machine can safely support it."
        )

    context_size = math.ceil(
        required_tokens / CONTEXT_ROUNDING
    ) * CONTEXT_ROUNDING

    # Defensive check after rounding.
    if context_size > MAX_CONTEXT_TOKENS:
        raise OllamaError(
            "\n"
            "StudyLens calculated a context size above its configured "
            "maximum.\n\n"
            f"Calculated context: {context_size:,}\n"
            f"Maximum allowed context: {MAX_CONTEXT_TOKENS:,}\n"
        )

    return context_size, estimated_prompt_tokens


def call_ollama(
    system_prompt: str,
    user_prompt: str,
    model: str,
    temperature: float = 0.1,
    timeout: int = 1800,
) -> str:
    """
    Send a prompt to a local Ollama model and return its response.

    The request explicitly specifies num_ctx so Ollama cannot silently
    fall back to its small default runtime context.

    Context size is calculated from the actual prompt at request time.
    """

    if not system_prompt.strip():
        raise ValueError("The Ollama system prompt is empty.")

    if not user_prompt.strip():
        raise ValueError("The Ollama user prompt is empty.")

    context_size, estimated_prompt_tokens = calculate_context_size(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
    )

    print(
        "\nOllama request:"
        f"\n  Model: {model}"
        f"\n  Estimated prompt tokens: {estimated_prompt_tokens:,}"
        f"\n  Response headroom: {RESPONSE_HEADROOM_TOKENS:,}"
        f"\n  Requested context: {context_size:,}"
        f"\n  Maximum context: {MAX_CONTEXT_TOKENS:,}"
        "\n"
    )

    payload = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": system_prompt,
            },
            {
                "role": "user",
                "content": user_prompt,
            },
        ],
        "stream": False,
        "options": {
            "temperature": temperature,
            "num_ctx": context_size,
        },
    }

    request_data = json.dumps(payload).encode("utf-8")

    request = urllib.request.Request(
        OLLAMA_URL,
        data=request_data,
        headers={
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=timeout,
        ) as response:
            raw_response = response.read().decode("utf-8")

    except urllib.error.URLError as exc:
        raise OllamaError(
            "\n"
            "Could not connect to Ollama.\n\n"
            "Make sure Ollama is running and available at:\n"
            f"{OLLAMA_URL}\n\n"
            f"Original error: {exc}"
        ) from exc

    except TimeoutError as exc:
        raise OllamaError(
            "\n"
            f"Ollama did not respond within the {timeout}-second timeout."
        ) from exc

    try:
        result = json.loads(raw_response)

    except json.JSONDecodeError as exc:
        raise OllamaError(
            "\n"
            "Ollama returned invalid JSON.\n\n"
            f"Response: {raw_response[:1_000]}"
        ) from exc

    if "error" in result:
        raise OllamaError(
            "\n"
            "Ollama returned an error:\n\n"
            f"{result['error']}"
        )

    message = result.get("message", {})

    content = message.get("content", "")

    if not isinstance(content, str):
        raise OllamaError(
            "\n"
            "Ollama returned an unexpected response format."
        )

    return content.strip()