from model import call_model

VALID_CATEGORIES = {"Billing", "Technical", "Account", "Feature Request", "Other", "Needs Clarification"}
VALID_PRIORITIES = {"High", "Medium", "Low"}
VALID_TEAMS = {"Billing Support", "Tech Support", "Account Management", "Product", "General Support"}

CATEGORY_TEAM_MAP = {
    "Billing": "Billing Support",
    "Technical": "Tech Support",
    "Account": "Account Management",
    "Feature Request": "Product",
    "Other": "General Support",
    "Needs Clarification": "General Support",
}

REQUIRED_KEYS = {"category", "priority", "assigned_team", "confidence", "reasoning"}


def classify(ticket_text: str) -> dict:
    """Returning a valid dict, even on failure."""
    if not ticket_text or not ticket_text.strip():
        return fallback("Empty ticket text.")

    try:
        result = call_model(ticket_text)
    except Exception as e:
        return fallback(f"Model call failed: {e}")

    if not REQUIRED_KEYS.issubset(result.keys()):
        return fallback("Model response missing required fields.")

    if result["category"] not in VALID_CATEGORIES:
        result["category"] = "Other"

    if result["priority"] not in VALID_PRIORITIES:
        result["priority"] = "Medium"

    if result["assigned_team"] not in VALID_TEAMS:
        result["assigned_team"] = CATEGORY_TEAM_MAP[result["category"]]

    return result


def fallback(reason: str) -> dict:
    return {
        "category": "Needs Clarification",
        "priority": "Medium",
        "assigned_team": "General Support",
        "confidence": 0.0,
        "reasoning": reason,
    }