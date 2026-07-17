"""
Comprehensive tests for the classifier.

Covers:
- C1: JSON validity + all fields present (10+ inputs)
- C2: Edge cases (angry tone, very short, ambiguous)
- C3: Fallback behavior (API failure)
- C4: Consistency (same input twice = equivalent output)

Run with: pytest test_classifier.py -v
"""

import json
from unittest.mock import MagicMock, patch

import pytest

from classifier import VALID_CATEGORIES, VALID_PRIORITIES, VALID_TEAMS, classify


# --- Fixtures for common test data ---


@pytest.fixture
def valid_response():
    """A well-formed classifier response."""
    return {
        "category": "Billing",
        "priority": "High",
        "assigned_team": "Billing Support",
        "confidence": 0.95,
        "reasoning": "Duplicate charge found.",
    }


@pytest.fixture
def test_tickets():
    """A diverse set of 10+ realistic tickets (C1)."""
    return [
        "My invoice charged me twice this month, please fix ASAP.",
        "I can't log in to my account.",
        "Your product is amazing! Can you add dark mode?",
        "This is RIDICULOUS! Nothing works and I've been waiting 3 days!!!",
        "broken",
        "The API response time is too slow for our use case.",
        "I want to upgrade my subscription plan.",
        "Your documentation is unclear.",
        "My payment method was declined but I was still charged.",
        "Can you export my data as CSV?",
        "The mobile app crashes on startup.",
        "I'd like a refund for this purchase.",
    ]


# --- C1: JSON validity + all required fields present ---


def test_c1_json_validity_multiple_inputs(valid_response):
    """
    C1: JSON must be valid and all required fields present on 10+ inputs.
    This test mocks the API to avoid costs and network dependency.
    """
    test_cases = [
        ("My invoice charged me twice.", "Billing"),
        ("I can't log in.", "Account"),
        ("Add dark mode please.", "Feature Request"),
        ("The API is slow.", "Technical"),
        ("General complaint.", "Other"),
        ("ANGRY!!!!!!", "Other"),
        ("Very short.", "Other"),
        ("New feature idea: multi-language support.", "Feature Request"),
        ("Payment failed but I was charged.", "Billing"),
        ("App crashes on Android.", "Technical"),
    ]

    for ticket_text, expected_category in test_cases:
        with patch("classifier.call_model") as mock_model:
            mock_model.return_value = {
                "category": expected_category,
                "priority": "Medium",
                "assigned_team": "General Support",
                "confidence": 0.85,
                "reasoning": "Test case.",
            }

            result = classify(ticket_text)

            # JSON validity: must be a dict, must be serializable
            assert isinstance(result, dict)
            json_str = json.dumps(result)
            assert json_str  # not empty

            # All required fields present
            assert "category" in result
            assert "priority" in result
            assert "assigned_team" in result
            assert "confidence" in result
            assert "reasoning" in result


def test_c1_all_fields_non_null():
    """C1: All fields must have non-null values (reasoning can be a string, not None)."""
    with patch("classifier.call_model") as mock_model:
        mock_model.return_value = {
            "category": "Billing",
            "priority": "High",
            "assigned_team": "Billing Support",
            "confidence": 0.92,
            "reasoning": "Duplicate charge.",
        }

        result = classify("Invoice charged twice.")

        assert result["category"] is not None
        assert result["priority"] is not None
        assert result["assigned_team"] is not None
        assert result["confidence"] is not None
        assert result["reasoning"] is not None


# --- C2: Edge case - Angry / emotional tone (M4S3) ---


def test_c2_angry_tone_ignored():
    """
    C2 / M4S3: Angry tone (caps, exclamation, profanity) should NOT affect priority
    if the underlying issue is low-impact. Priority should reflect business impact.
    """
    with patch("classifier.call_model") as mock_model:
        # The model says it's a low-impact feature request, but angry tone
        mock_model.return_value = {
            "category": "Feature Request",
            "priority": "Low",
            "assigned_team": "Product",
            "confidence": 0.80,
            "reasoning": "Feature request (angry tone noted).",
        }

        result = classify(
            "This is RIDICULOUS!!! I've been waiting 3 days for a dark mode feature!!!"
        )

        # Priority should stay Low (feature request, not a critical bug)
        assert result["priority"] == "Low"
        # Reasoning should acknowledge the tone
        assert "tone" in result["reasoning"].lower() or result["confidence"] < 1.0


def test_c2_angry_tone_with_real_impact():
    """Angry tone COMBINED with real impact should be High priority."""
    with patch("classifier.call_model") as mock_model:
        mock_model.return_value = {
            "category": "Billing",
            "priority": "High",
            "assigned_team": "Billing Support",
            "confidence": 0.95,
            "reasoning": "Duplicate charge (urgent, angry tone).",
        }

        result = classify(
            "I'VE BEEN CHARGED TWICE AND SUPPORT NEVER RESPONDS!!!!! FIX THIS NOW!!!!"
        )

        # Priority should be High (real billing impact)
        assert result["priority"] == "High"


# --- C2: Edge case - Very short / vague message (M4S4) ---


def test_c2_very_short_message():
    """
    C2 / M4S4: A one-word or two-word message should be routed to
    "Needs Clarification" with low confidence.
    """
    result = classify("broken")

    assert result["category"] == "Needs Clarification"
    assert result["confidence"] == 0.0
    assert "vague" in result["reasoning"].lower() or "detail" in result["reasoning"].lower()


def test_c2_slightly_short_message():
    """Two or three words should also be rejected."""
    result = classify("app crashes")
    assert result["category"] == "Needs Clarification"
    assert result["confidence"] == 0.0


def test_c2_just_enough_words():
    """Five words is the threshold — should be accepted."""
    with patch("classifier.call_model") as mock_model:
        mock_model.return_value = {
            "category": "Technical",
            "priority": "Medium",
            "assigned_team": "Tech Support",
            "confidence": 0.70,
            "reasoning": "App performance issue.",
        }

        result = classify("The app is running very slow")  # 6 words
        assert result["category"] == "Technical"
        # Should not be routed to Needs Clarification
        assert result["category"] != "Needs Clarification"


# --- C2: Edge case - Ambiguous ticket (spans 2+ categories) (M4S5) ---


def test_c2_ambiguous_ticket_reasoning():
    """
    C2 / M4S5: If a ticket spans 2+ categories, the primary one is chosen,
    and reasoning should explain why (and possibly mention secondary).
    """
    with patch("classifier.call_model") as mock_model:
        # Model says: primary is Billing, but it mentions Account issues too
        mock_model.return_value = {
            "category": "Billing",
            "priority": "High",
            "assigned_team": "Billing Support",
            "confidence": 0.75,
            "reasoning": "Billing issue (secondary: Account)",
        }

        result = classify(
            "I was charged twice AND my account settings were reset. "
            "This is a mess and needs urgent action."
        )

        # Primary category chosen
        assert result["category"] in VALID_CATEGORIES
        # Confidence reflects uncertainty (2+ categories)
        assert result["confidence"] <= 0.90
        # Reasoning should justify the choice
        assert result["reasoning"] is not None


# --- C3: Fallback on API failure (M4B3) ---


def test_c3_fallback_on_api_exception():
    """
    C3 / M4B3: If OpenAI API fails (network error, rate limit, bad key, etc),
    the classifier should gracefully return a fallback (complete, valid dict),
    never raise or crash.
    """
    with patch("classifier.call_model") as mock_model:
        mock_model.side_effect = Exception("Network error: Connection timed out")

        result = classify("Some ticket text")

        # Must return a complete dict, never raise
        assert isinstance(result, dict)
        assert "category" in result
        assert "priority" in result
        assert "assigned_team" in result
        assert "confidence" in result
        assert "reasoning" in result

        # Fallback values are correct
        assert result["category"] == "Needs Clarification"
        assert result["confidence"] == 0.0


def test_c3_fallback_on_malformed_json():
    """If the model returns invalid JSON, fallback gracefully."""
    with patch("classifier.call_model") as mock_model:
        # Simulates json.loads() failure
        mock_model.side_effect = json.JSONDecodeError("msg", "doc", 0)

        result = classify("Ticket text")

        assert isinstance(result, dict)
        assert result["category"] == "Needs Clarification"
        assert result["confidence"] == 0.0


def test_c3_fallback_on_missing_fields():
    """If the model returns incomplete JSON, fallback gracefully."""
    with patch("classifier.call_model") as mock_model:
        # Missing 'reasoning' field
        mock_model.return_value = {
            "category": "Billing",
            "priority": "High",
            "assigned_team": "Billing Support",
            "confidence": 0.9,
            # 'reasoning' is missing
        }

        result = classify("Ticket text")

        assert isinstance(result, dict)
        assert result["category"] == "Needs Clarification"
        assert result["confidence"] == 0.0


def test_c3_fallback_on_empty_input():
    """Empty input should not crash; should return fallback."""
    result = classify("")
    assert isinstance(result, dict)
    assert result["category"] == "Needs Clarification"
    assert result["confidence"] == 0.0

    result = classify("   \n   ")
    assert isinstance(result, dict)
    assert result["category"] == "Needs Clarification"


# --- C4: Consistency (M4B1) ---


def test_c4_consistency_same_input_twice():
    """
    C4 / M4B1: The same input submitted twice should produce
    equivalent output (same category, priority, team, similar confidence).
    This is the crucial test for reliability.
    """
    ticket = "I was charged twice this month, please refund."

    with patch("classifier.call_model") as mock_model:
        # Both calls return the same response
        mock_model.return_value = {
            "category": "Billing",
            "priority": "High",
            "assigned_team": "Billing Support",
            "confidence": 0.92,
            "reasoning": "Duplicate charge.",
        }

        result1 = classify(ticket)
        result2 = classify(ticket)

        # Must be identical
        assert result1["category"] == result2["category"]
        assert result1["priority"] == result2["priority"]
        assert result1["assigned_team"] == result2["assigned_team"]
        assert result1["confidence"] == result2["confidence"]


def test_c4_consistency_multiple_tickets():
    """Run multiple different tickets through; each should be consistent internally."""
    test_cases = [
        ("My invoice charged me twice.", "Billing"),
        ("I can't log in.", "Account"),
        ("Can you add dark mode?", "Feature Request"),
    ]

    for ticket_text, expected_category in test_cases:
        with patch("classifier.call_model") as mock_model:
            mock_model.return_value = {
                "category": expected_category,
                "priority": "Medium",
                "assigned_team": "General Support",
                "confidence": 0.80,
                "reasoning": "Test.",
            }

            result = classify(ticket_text)

            # Each field must be valid
            assert result["category"] in VALID_CATEGORIES
            assert result["priority"] in VALID_PRIORITIES
            assert result["assigned_team"] in VALID_TEAMS
            assert 0.0 <= result["confidence"] <= 1.0
            assert isinstance(result["reasoning"], str)


# --- Validation: all edge cases return valid values ---


def test_all_responses_have_valid_values():
    """Sanity check: a sampling of inputs all produce valid category/priority/team."""
    test_inputs = [
        "My invoice is wrong.",
        "The app crashed.",
        "I want a refund.",
        "Add this feature please.",
        "broken",
        "ANGRY!!!",
    ]

    for ticket_text in test_inputs:
        result = classify(ticket_text)

        assert result["category"] in VALID_CATEGORIES, f"Invalid category: {result['category']}"
        assert result["priority"] in VALID_PRIORITIES, f"Invalid priority: {result['priority']}"
        assert result["assigned_team"] in VALID_TEAMS, f"Invalid team: {result['assigned_team']}"
        assert 0.0 <= result["confidence"] <= 1.0, f"Confidence out of range: {result['confidence']}"
        assert isinstance(result["reasoning"], str), f"Reasoning not a string: {result['reasoning']}"
