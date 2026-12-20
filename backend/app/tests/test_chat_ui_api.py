from __future__ import annotations

import json
import time


def _register(client, email: str) -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "ChatUi@12345", "full_name": "Chat UI Tester", "consent_terms": True},
    )
    assert response.status_code in (200, 201), response.text
    return {"Authorization": f"Bearer {response.json()['tokens']['access_token']}"}


def _chat(client, message, headers=None, **extra):
    response = client.post("/api/v1/assistant/chat", json={"message": message, **extra}, headers=headers or {})
    assert response.status_code == 200, response.text
    return response.json()


def test_history_endpoints_are_scoped_to_the_signed_in_user(client, patient_headers):
    conversation = _chat(client, "What is the cost of an MRI brain plain in Bhopal?", patient_headers)

    listing = client.get("/api/v1/assistant/conversations", headers=patient_headers)
    assert listing.status_code == 200, listing.text
    ids = [item["id"] for item in listing.json()["conversations"]]
    assert conversation["conversation_id"] in ids
    item = next(entry for entry in listing.json()["conversations"] if entry["id"] == conversation["conversation_id"])
    assert item["message_count"] >= 2
    assert item["title"]
    assert item["updated_at"] >= item["created_at"]

    other = _register(client, f"chat-ui-{time.time_ns()}@example.com")
    other_listing = client.get("/api/v1/assistant/conversations", headers=other)
    assert other_listing.status_code == 200
    assert conversation["conversation_id"] not in [entry["id"] for entry in other_listing.json()["conversations"]]

    assert client.get("/api/v1/assistant/conversations").status_code == 401


def test_delete_conversation_checks_ownership(client, patient_headers):
    conversation = _chat(client, "Which hospitals in Bhopal do an MRI?", patient_headers)
    conversation_id = conversation["conversation_id"]

    other = _register(client, f"chat-delete-{time.time_ns()}@example.com")
    forbidden = client.delete(f"/api/v1/assistant/conversations/{conversation_id}", headers=other)
    assert forbidden.status_code == 404

    deleted = client.delete(f"/api/v1/assistant/conversations/{conversation_id}", headers=patient_headers)
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/assistant/conversations/{conversation_id}", headers=patient_headers).status_code == 404
    again = client.delete(f"/api/v1/assistant/conversations/{conversation_id}", headers=patient_headers)
    assert again.status_code == 404


def test_regenerate_replaces_the_previous_answer_instead_of_duplicating_it(client, patient_headers):
    first = _chat(client, "What is the cost of an MRI brain plain in Bhopal?", patient_headers)
    conversation_id = first["conversation_id"]

    before = client.get(f"/api/v1/assistant/conversations/{conversation_id}", headers=patient_headers).json()
    assert len(before["messages"]) == 2

    regenerated = _chat(
        client,
        "What is the cost of an MRI brain plain in Bhopal?",
        patient_headers,
        conversation_id=conversation_id,
        regenerate=True,
    )
    assert regenerated["conversation_id"] == conversation_id
    assert regenerated["engine"] == "pricing_engine"

    after = client.get(f"/api/v1/assistant/conversations/{conversation_id}", headers=patient_headers).json()
    assert len(after["messages"]) == 2, "regenerate must not append a duplicate exchange"
    assert after["messages"][-1]["id"] == regenerated["message_id"]
    assert after["messages"][-1]["id"] != first["message_id"]


def test_stream_emits_real_answer_as_server_sent_events(client, patient_headers):
    response = client.post(
        "/api/v1/assistant/chat/stream",
        json={"message": "What is the cost of an MRI brain plain in Bhopal?"},
        headers=patient_headers,
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")

    events = [block for block in response.text.split("\n\n") if block.strip()]
    names = [block.splitlines()[0].removeprefix("event: ") for block in events]
    assert names[0] == "meta"
    assert names[-1] == "done"
    assert "delta" in names

    deltas = "".join(
        json.loads(block.split("data: ", 1)[1])["text"]
        for block in events
        if block.startswith("event: delta")
    )
    done = json.loads(events[-1].split("data: ", 1)[1])
    assert deltas == done["answer"], "streamed deltas must reconstruct the stored answer exactly"
    assert "₹" in done["answer"]
    assert done["engine"] == "pricing_engine"
    assert done["sources"]

    history = client.get(
        f"/api/v1/assistant/conversations/{done['conversation_id']}", headers=patient_headers
    )
    assert history.status_code == 200
    stored = history.json()["messages"][-1]
    assert stored["content"] == done["answer"]
    assert stored["id"] == done["message_id"]


def test_stream_keeps_emergency_guardrail(client):
    response = client.post(
        "/api/v1/assistant/chat/stream",
        json={"message": "I have crushing chest pain and my left arm is numb"},
    )
    assert response.status_code == 200
    events = [block for block in response.text.split("\n\n") if block.strip()]
    done = json.loads(events[-1].split("data: ", 1)[1])
    assert "emergency_escalation" in done["safety_flags"]
    assert "108" in done["answer"]
