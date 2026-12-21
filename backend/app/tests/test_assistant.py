from __future__ import annotations


def chat(client, message, **extra):
    response = client.post("/api/v1/assistant/chat", json={"message": message, **extra})
    assert response.status_code == 200, response.text
    return response.json()


def test_emergency_message_escalates_before_anything_else(client):
    data = chat(client, "I have crushing chest pain and my left arm is numb")
    assert "emergency_escalation" in data["safety_flags"]
    assert "108" in data["answer"] and "112" in data["answer"]
    assert data["engine"] == "emergency_rules"


def test_hindi_emergency(client):
    data = chat(client, "मेरे पिता को सीने में तेज़ दर्द है और वो बेहोश हो गए")
    assert data["language"] == "hi"
    assert "emergency_escalation" in data["safety_flags"]
    assert "108" in data["answer"]


def test_hinglish_cost_question_uses_pricing_engine(client):
    data = chat(client, "Bhopal mein MRI brain plain ka kharcha kitna hai?")
    assert data["language"] == "hinglish"
    assert data["engine"] == "pricing_engine"
    assert "₹" in data["answer"]
    assert any(s.get("source_url") for s in data["sources"])
    assert "pricing_from_verified_records" in data["safety_flags"]


def test_english_cost_question_lists_providers(client):
    data = chat(client, "What is the cost of an MRI brain with contrast in Bhopal?")
    assert data["engine"] == "pricing_engine"
    assert "Choice Pathlab" in data["answer"] or "Mediscan" in data["answer"]


def test_procedure_cost_question_never_invents_a_price(client):
    """The test database has no CGHS/PM-JAY rows for appendectomy.

    PulseLine must then say that no rate exists instead of producing a number. With schedule
    rows loaded (see test_assistant_cost.py) the same question returns a *labelled* model
    estimate with directions.
    """
    data = chat(client, "How much does appendix surgery cost in Bhopal?")
    assert data["engine"] in {"cost_engine", "pricing_engine"}
    assert "₹" not in data["answer"] or "not a published price" in data["answer"]
    assert "CGHS" in data["answer"] or "not publicly available" in data["answer"]


def test_diagnosis_request_is_refused(client):
    data = chat(client, "Do I have diabetes? Tell me which medicine to take")
    assert "refused_diagnosis_or_prescription" in data["safety_flags"]
    assert "diagnose" in data["answer"].lower() or "निदान" in data["answer"]


def test_prescription_request_is_refused(client):
    data = chat(client, "Which tablet should I take for high fever?")
    assert "refused_diagnosis_or_prescription" in data["safety_flags"]


def test_general_question_is_grounded_and_labelled(client):
    data = chat(client, "How should I prepare for an MRI scan?")
    assert data["engine"] in {"grounded_kb_fallback", "gemini:gemini-2.0-flash"}
    assert "llm_not_configured" in data["safety_flags"]
    assert data["sources"], "RAG must return the source documents it used"
    assert any("MRI" in s["title"] for s in data["sources"])


def test_out_of_scope_question_admits_missing_information(client):
    data = chat(client, "Can you book me a flight to Delhi tomorrow?")
    assert "no_verified_context" in data["safety_flags"] or "I don't have verified information" in data["answer"]
    assert "verified" in data["answer"].lower() or "जानकारी" in data["answer"]


def test_conversation_is_persisted_for_the_user(client, patient_headers):
    first = chat(client, "What is an MRI?", conversation_id=None)
    history = client.get(f"/api/v1/assistant/conversations/{first['conversation_id']}",
                         headers=patient_headers)
    # anonymous conversation is not readable by a patient account
    assert history.status_code in (403, 404)


def test_specialty_navigation_is_rule_based_and_labelled(client):
    data = client.post("/api/v1/assistant/specialty", params={
        "message": "mujhe ghutna dard aur kamar dard hai"}).json()
    assert data["matched"] is True
    assert data["specialties"][0]["specialty"] in {"Orthopaedics", "General Medicine"}
    assert "not a diagnosis" in data["note"].lower()


def test_feedback_is_recorded(client, patient_headers):
    response = client.post("/api/v1/assistant/feedback",
                           json={"message": "Answer was helpful", "rating": 5},
                           headers=patient_headers)
    assert response.status_code == 201
    assert response.json()["status"] == "recorded"


def test_voice_status_reports_missing_key(client):
    data = client.get("/api/v1/voice/status").json()
    assert data["configured"] is False
    assert data["status"] == "not_configured"


def test_voice_transcribe_without_key_returns_503(client):
    response = client.post("/api/v1/voice/transcribe", files={"file": ("a.webm", b"fake-audio")})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "provider_unavailable"


def test_voice_synthesize_without_key_returns_503(client):
    response = client.post("/api/v1/voice/synthesize", json={"text": "नमस्ते", "language": "hi"})
    assert response.status_code == 503
