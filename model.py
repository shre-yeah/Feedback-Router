import json
import os
import time

import dotenv
from openai import OpenAI, AuthenticationError, RateLimitError

from prompt import SYSTEM_PROMPT

dotenv.load_dotenv()

# Few-shot examples for in-context learning (D4)
FEW_SHOT_EXAMPLES = [
    {
        "ticket": "I was charged twice this month. Please refund the duplicate charge.",
        "classification": {
            "category": "Billing",
            "priority": "High",
            "assigned_team": "Billing Support",
            "confidence": 0.95,
            "reasoning": "Clear billing issue with duplicate charge; urgent refund needed.",
        },
    },
    {
        "ticket": "I can't log in to my account. The password reset link isn't working.",
        "classification": {
            "category": "Account",
            "priority": "High",
            "assigned_team": "Account Management",
            "confidence": 0.92,
            "reasoning": "Account access blocked; high priority to restore user access.",
        },
    },
    {
        "ticket": "Can you add dark mode to the dashboard? Many users have requested this.",
        "classification": {
            "category": "Feature Request",
            "priority": "Low",
            "assigned_team": "Product",
            "confidence": 0.88,
            "reasoning": "Enhancement request; not blocking any workflows.",
        },
    },
]

# Prefer the industry-standard name OPENAI_API_KEY, but fall back to the older
# OPEN_AI_API_KEY so existing .env files keep working.
API_KEY = os.getenv("OPENAI_API_KEY") or os.getenv("OPEN_AI_API_KEY")

if not API_KEY:
    raise RuntimeError(
        "OPENAI_API_KEY not set in environment. "
        "Add it to .env or set the environment variable."
    )

client = OpenAI(api_key=API_KEY)


def _build_messages(ticket_text: str, use_few_shot: bool = False) -> list:
    """Build the OpenAI API messages list for ticket classification.

    If use_few_shot is True, includes 3 example tickets with their correct
    classifications before the actual ticket. This leverages in-context learning
    to improve accuracy, at the cost of slightly larger API calls.

    Args:
        ticket_text: The ticket to classify
        use_few_shot: Whether to include example classifications (default False)

    Returns:
        List of message dicts in OpenAI API format: [system, [user/assistant pairs], user]
    """
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]

    if use_few_shot:
        for example in FEW_SHOT_EXAMPLES:
            messages.append({"role": "user", "content": example["ticket"]})
            messages.append(
                {"role": "assistant", "content": json.dumps(example["classification"])}
            )

    messages.append({"role": "user", "content": ticket_text})

    return messages


def call_model(ticket_text: str, use_few_shot: bool = False) -> dict:
    """Call OpenAI GPT-4o-mini to classify a support ticket.

    Uses JSON mode to guarantee valid JSON output. Includes exponential backoff
    retry logic for transient rate-limit errors.

    Args:
        ticket_text: The support ticket to classify
        use_few_shot: If True, include 3 example classifications (in-context learning).
                      If False, classify without examples (zero-shot, faster, lower API cost).

    Returns:
        Dict with keys: category, priority, assigned_team, confidence, reasoning

    Raises:
        AuthenticationError: if the API key is invalid.
        RateLimitError: if retries exhausted (after 2 attempts).
        Exception: for other failures (malformed JSON, network errors, etc).
    """
    max_retries = 2
    for attempt in range(max_retries):
        try:
            messages = _build_messages(ticket_text, use_few_shot)
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                temperature=0.2,
                response_format={"type": "json_object"},
                messages=messages,
            )
            return json.loads(response.choices[0].message.content)
        except AuthenticationError as e:
            raise AuthenticationError(
                "Invalid OpenAI API key. Check OPENAI_API_KEY in .env."
            ) from e
        except RateLimitError as e:
            if attempt < max_retries - 1:
                wait = 2 ** attempt  # exponential backoff: 1s, 2s
                print(f"[model] Rate limited; retrying in {wait}s...")
                time.sleep(wait)
            else:
                raise e from None