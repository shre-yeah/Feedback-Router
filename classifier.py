from model import call_model

VALID_CATEGORIES = {
    "Billing",
    "Technical",
    "Account",
    "Feature Request",
    "Other",
    "Needs Clarification",
}
VALID_PRIORITIES = {"High", "Medium", "Low"}
VALID_TEAMS = {
    "Billing Support",
    "Tech Support",
    "Account Management",
    "Product",
    "General Support",
}

CATEGORY_TEAM_MAP = {
    "Billing": "Billing Support",
    "Technical": "Tech Support",
    "Account": "Account Management",
    "Feature Request": "Product",
    "Other": "General Support",
    "Needs Clarification": "General Support",
}

REQUIRED_KEYS = {"category", "priority", "assigned_team", "confidence", "reasoning"}

# Input guards (B2)
MAX_TICKET_LENGTH = 5000
MIN_TICKET_LENGTH = 1


def classify(ticket_text: str, use_few_shot: bool = False) -> dict:
    """Classify a ticket, always returning a valid dict (even on failure).

    Input guards:
    - Empty input -> Needs Clarification
    - Very long input (>5000 chars) -> truncate + warn in reasoning
    - Very short input (<5 words) -> low confidence

    Args:
        ticket_text: The support ticket to classify
        use_few_shot: If True, use few-shot examples; if False, use zero-shot
    """
    #Input guards
    if not ticket_text or not ticket_text.strip():
        return fallback("Empty ticket. Please provide a message.")

    ticket_text = ticket_text.strip()

    # Truncate very long input (prevent huge API calls)
    if len(ticket_text) > MAX_TICKET_LENGTH:
        ticket_text = ticket_text[:MAX_TICKET_LENGTH]
        truncated_msg = f"[Truncated from {len(ticket_text)} chars] "
    else:
        truncated_msg = ""

    # Flag very short messages
    word_count = len(ticket_text.split())
    if word_count < 5:
        return fallback(
            f"Too vague ({word_count} words). Provide more detail to classify."
        )

    # --- Call the model ---
    try:
        result = call_model(ticket_text, use_few_shot=use_few_shot)
    except Exception as e:
        return fallback(f"Classification failed: {e}")

    # --- Validate the response ---
    if not REQUIRED_KEYS.issubset(result.keys()):
        return fallback("Model response missing required fields.")

    if result["category"] not in VALID_CATEGORIES:
        result["category"] = "Other"

    if result["priority"] not in VALID_PRIORITIES:
        result["priority"] = "Medium"

    if result["assigned_team"] not in VALID_TEAMS:
        result["assigned_team"] = CATEGORY_TEAM_MAP[result["category"]]

    # Prepend truncation warning to reasoning if needed
    if truncated_msg:
        result["reasoning"] = truncated_msg + (result["reasoning"] or "")

    return result


def fallback(reason: str) -> dict:
    return {
        "category": "Needs Clarification",
        "priority": "Medium",
        "assigned_team": "General Support",
        "confidence": 0.0,
        "reasoning": reason,
    }