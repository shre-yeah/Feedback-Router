"""
Demo script: Classify 20 sample tickets and show timing + results.

Run with:
    python demo.py

This script:
1. Registers a demo user (or reuses existing one)
2. Classifies all 20 tickets in sample_tickets.json
3. Shows per-ticket timing and classification
4. Prints a summary (total time, avg time, categorization breakdown)
"""

import json
import time
import requests
from collections import Counter

BASE_URL = "http://localhost:8000"
DEMO_USERNAME = "demo_user"
DEMO_PASSWORD = "demo_password_123"


def get_auth_token():
    """Register or login the demo user and return a JWT token."""
    # Try to login first
    login_response = requests.post(
        f"{BASE_URL}/login",
        json={"username": DEMO_USERNAME, "password": DEMO_PASSWORD},
    )

    if login_response.status_code == 200:
        print(f"✓ Logged in as {DEMO_USERNAME}")
        return login_response.json()["access_token"]

    # If login failed, try to register
    if login_response.status_code == 409:  # User already exists
        # Wrong password, just fail
        print(f"✗ Login failed for {DEMO_USERNAME}")
        exit(1)

    register_response = requests.post(
        f"{BASE_URL}/register",
        json={"username": DEMO_USERNAME, "password": DEMO_PASSWORD},
    )

    if register_response.status_code == 200:
        print(f"✓ Registered new demo user: {DEMO_USERNAME}")
        return register_response.json()["access_token"]
    else:
        print(f"✗ Failed to register: {register_response.text}")
        exit(1)


def classify_ticket(ticket_text, token):
    """Classify a single ticket and return the classification + timing."""
    headers = {"Authorization": f"Bearer {token}"}

    start = time.time()
    response = requests.post(
        f"{BASE_URL}/classify",
        json={"ticket_text": ticket_text},
        headers=headers,
    )
    elapsed = time.time() - start

    if response.status_code != 200:
        return None, elapsed, response.text

    data = response.json()
    return data, elapsed, None


def main():
    print("=" * 70)
    print("SMART TICKET ROUTER DEMO - Classifying 20 Sample Tickets")
    print("=" * 70)
    print()

    # Get auth token
    print("Step 1: Authenticate")
    print("-" * 70)
    token = get_auth_token()
    print()

    # Load sample tickets
    print("Step 2: Load sample tickets")
    print("-" * 70)
    with open("sample_tickets.json") as f:
        tickets = json.load(f)
    print(f"✓ Loaded {len(tickets)} sample tickets")
    print()

    # Classify all tickets
    print("Step 3: Classify tickets")
    print("-" * 70)

    results = []
    timings = []
    categories = Counter()
    priorities = Counter()

    for ticket in tickets:
        ticket_id = ticket["id"]
        ticket_text = ticket["text"]

        classification, elapsed, error = classify_ticket(ticket_text, token)

        if error:
            print(f"  #{ticket_id:2d}: ERROR - {error}")
            continue

        timings.append(elapsed)
        categories[classification["category"]] += 1
        priorities[classification["priority"]] += 1

        results.append(
            {
                "id": ticket_id,
                "text": ticket_text[:50] + ("..." if len(ticket_text) > 50 else ""),
                "classification": classification,
                "elapsed_ms": round(elapsed * 1000, 1),
            }
        )

        print(
            f"  #{ticket_id:2d}: {classification['category']:20s} "
            f"[{classification['priority']}] "
            f"({elapsed * 1000:.1f}ms)"
        )

    print()

    # Summary
    print("=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print()

    print(f"Total tickets classified: {len(results)}")
    print(f"Total time: {sum(timings):.2f}s")
    print(f"Average time per ticket: {sum(timings) / len(timings) * 1000:.1f}ms")
    print(f"Fastest: {min(timings) * 1000:.1f}ms")
    print(f"Slowest: {max(timings) * 1000:.1f}ms")
    print()

    print("Categories assigned:")
    for category, count in sorted(categories.items()):
        print(f"  {category:20s}: {count:2d} tickets")
    print()

    print("Priorities assigned:")
    for priority in ["Low", "Medium", "High"]:
        count = priorities.get(priority, 0)
        print(f"  {priority:20s}: {count:2d} tickets")
    print()

    print("Cost comparison:")
    print(f"  Zero-shot API calls: {len(results)} calls")
    print(
        f"  Estimated cost (GPT-4o): ~${len(results) * 0.15 / 1000:.2f} "
        f"(avg 500 tokens/call)"
    )
    print()

    # Show detailed results
    print("=" * 70)
    print("DETAILED RESULTS")
    print("=" * 70)
    print()

    for result in results:
        classification = result["classification"]
        print(f"Ticket #{result['id']:2d}:")
        print(f"  Text: {result['text']}")
        print(f"  Category:  {classification['category']}")
        print(f"  Priority:  {classification['priority']}")
        print(f"  Team:      {classification['assigned_team']}")
        print(f"  Confidence: {classification['confidence']:.0%}")
        print(f"  Reasoning: {classification['reasoning']}")
        print(f"  Time:      {result['elapsed_ms']}ms")
        print()


if __name__ == "__main__":
    main()
