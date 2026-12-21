"""The assistant must answer "kitna lagega" and "kahan jaun" from the database.

Two shapes are covered:
* Bhopal: verified provider price records + a Google Maps direction per provider.
* Any other city/state: the CGHS/PM-JAY schedule model, labelled, with directions per facility.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

import pytest
from sqlalchemy import delete, select

from app.models import AIMessage, Hospital, MedicalRate

STATE = "Cost Pradesh"
CITY = "Costpur"
ADDRESS = "12 Test Road, Costpur"


@pytest.fixture(scope="module")
def seeded(client):
    return client


@pytest.fixture(scope="module")
def cost_dir(seeded, db):
    db.add(MedicalRate(
        id="costtest-mri",
        source_name="Cost test CGHS schedule",
        source_url="https://example.org/cghs-cost-test",
        code="RI089",
        procedure_name="MRI Head / Brain – Without Contrast",
        category="imaging_scan",
        specialty="Radiology",
        base_amount=2475.0,
        amount=2475.0,
        unit="per test",
        source_amounts={},
    ))
    db.add_all([
        Hospital(
            id="costtest-fac-1",
            external_id="costtest:1",
            name="Costpur Imaging Centre",
            hospital_category="Diagnostic Centre",
            ownership="Private",
            address=ADDRESS,
            city=CITY,
            district=CITY,
            state=STATE,
            phone="9876511111",
            lat=21.1,
            lon=79.1,
            geo_precision="source_coordinates",
            specialties=["Radiology"],
            source_name="Cost test directory",
            source_url="https://example.org/dir/costpur-1",
            source_retrieved_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        ),
        Hospital(
            id="costtest-fac-2",
            external_id="costtest:2",
            name="Costpur District Hospital",
            hospital_category="District Hospital",
            ownership="Government",
            address="Main Road, Costpur",
            city=CITY,
            district=CITY,
            state=STATE,
            phone=None,
            lat=None,
            lon=None,
            geo_precision="city_centroid",
            specialties=["Radiology"],
            source_name="Cost test directory",
            source_url="https://example.org/dir/costpur-2",
            source_retrieved_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        ),
    ])
    db.commit()
    yield {"rate_id": "costtest-mri"}
    db.execute(delete(Hospital).where(Hospital.state == STATE))
    db.execute(delete(MedicalRate).where(MedicalRate.id == "costtest-mri"))
    db.commit()


def chat(client, message, **extra):
    response = client.post("/api/v1/assistant/chat", json={"message": message, **extra})
    assert response.status_code == 200, response.text
    return response.json()


def test_other_city_returns_a_labelled_model_price_with_directions(client, cost_dir):
    data = chat(client, f"MRI brain plain ka cost {CITY} me kitna hai?")
    assert data["engine"] == "cost_engine"
    assert "₹" in data["answer"]
    assert "modelled estimate" in data["answer"].lower()
    assert "pricing_from_model_estimate" in data["safety_flags"]
    assert "directions_from_directory" in data["safety_flags"]

    assert data["cards"], "cost answers must carry facility cards"
    for card in data["cards"]:
        assert card["kind"] == "facility"
        assert card["directions_url"].startswith("https://www.google.com/maps/")
    names = {card["name"] for card in data["cards"]}
    assert "Costpur Imaging Centre" in names
    priced = [card for card in data["cards"] if card["amount_text"]]
    assert priced and all(card["price_nature"] == "modelled_estimate" for card in priced)


def test_cost_card_is_persisted_with_the_message(client, cost_dir, db):
    data = chat(client, f"MRI brain plain ka kharcha {CITY} me?")
    message = db.scalar(select(AIMessage).where(AIMessage.id == data["message_id"]))
    assert message is not None
    kinds = [item.get("kind") for item in message.sources if isinstance(item, dict)]
    assert "facility" in kinds, "reloading a conversation must keep its directions"


def test_verified_bhopal_answer_lists_prices_and_maps_links(client, cost_dir):
    data = chat(client, "MRI brain plain ka price Bhopal me kitna hai?")
    assert data["engine"] == "pricing_engine"
    assert "pricing_from_verified_records" in data["safety_flags"]
    assert data["cards"], "verified answers must still carry directions"
    assert all(card["directions_url"].startswith("https://www.google.com/maps/")
               for card in data["cards"])
    assert any(card["price_nature"] == "verified_price" for card in data["cards"])


def test_care_question_without_a_price_word_still_gets_directions(client, cost_dir):
    """"kahan se karwau" is a navigation question — it must not fall back to generic text."""
    data = chat(client, f"MRI karwana hai {CITY} me, kahan se karwau?")
    assert data["engine"] == "cost_engine"
    assert data["cards"]
    assert any(card["directions_url"].startswith("https://www.google.com/maps/")
               for card in data["cards"])


def test_bhopal_care_question_uses_verified_prices(client, cost_dir):
    data = chat(client, "MRI karwana hai Bhopal me, kahan jaun?")
    assert data["engine"] == "pricing_engine"
    assert data["cards"] and data["cards"][0]["price_nature"] == "verified_price"
    assert "₹" in data["answer"]


def test_duration_question_is_not_turned_into_a_price_answer(client, cost_dir):
    data = chat(client, "MRI me kitna time lagta hai?")
    assert data["engine"] != "cost_engine"
    assert data["engine"] != "pricing_engine"


def test_protocol_without_a_schedule_row_still_gives_directions(client, cost_dir):
    data = chat(client, f"usg upper abdomen ka price {CITY} me kitna hai?")
    assert data["engine"] == "cost_engine"
    assert "₹" not in data["answer"]
    assert "no_verified_price" in data["safety_flags"]
    assert data["cards"] and all("directions_url" in card for card in data["cards"])


def test_hindi_cost_question_is_answered_in_hindi(client, cost_dir):
    data = chat(client, f"{CITY} में MRI brain plain की कीमत कितनी है?")
    assert data["language"] == "hi"
    assert "₹" in data["answer"]
    assert "मॉडल" in data["answer"]


def test_state_only_question_uses_state_wide_estimate(client, cost_dir):
    data = chat(client, f"MRI brain plain ka kharcha {STATE} me kitna hai?")
    assert data["engine"] == "cost_engine"
    assert STATE in data["answer"]
    assert "₹" in data["answer"]


def test_education_question_is_not_hijacked_by_the_cost_layer(client, cost_dir):
    data = chat(client, "MRI scan ke liye kaise prepare karein?")
    assert data["engine"] not in {"cost_engine", "pricing_engine"}


def test_verified_answer_lists_every_bhopal_provider_and_names_the_lowest(client, cost_dir):
    """The sources list is the evidence: every published price, each with its amount."""
    data = chat(client, "What is the price of MRI brain plain in Bhopal?")
    priced = [c for c in data["cards"] if c["price_nature"] == "verified_price"]
    unpriced = [c for c in data["cards"] if c["price_nature"] == "no_price_data"]
    assert len(priced) >= 2
    assert unpriced, "directory providers without a rate must still be listed with directions"
    assert all(c["directions_url"].startswith("https://www.google.com/maps/") for c in data["cards"])

    assert len(data["sources"]) == len(priced), "one source per published price"
    assert all(source.get("amount") for source in data["sources"])
    assert {source["amount"] for source in data["sources"]} == {card["amount_min"] for card in priced}

    lowest = [card for card in priced if card.get("is_lowest")]
    assert len(lowest) == 1
    assert lowest[0]["amount_min"] == min(card["amount_min"] for card in priced)
    answer = data["answer"].lower()
    assert re.search(r"(lowest|sabse sasta) published price", answer)
    assert lowest[0]["name"].lower() in answer


def test_modelled_answer_always_names_its_lowest_option(client, cost_dir):
    data = chat(client, f"What does MRI brain plain cost in {CITY}?")
    assert data["language"] == "en"
    assert data["engine"] == "cost_engine"
    modelled = [c for c in data["cards"] if c["price_nature"] == "modelled_estimate"]
    assert modelled
    lowest = [card for card in modelled if card.get("is_lowest")]
    assert len(lowest) == 1
    assert lowest[0]["amount_point"] == min(card["amount_point"] for card in modelled)
    assert re.search(r"(lowest|sabse kam) modelled? estimate", data["answer"].lower())


def test_named_city_with_no_records_is_never_answered_with_bhopal_prices(client, cost_dir):
    """"Indore me MRI" must not inherit the Bhopal default — that would be a wrong location."""
    data = chat(client, "MRI brain plain ka price Indore me kitna hai?")
    assert "Indore" in data["answer"]
    assert not any(card["price_nature"] == "verified_price" for card in data["cards"])
    assert all((card.get("city") or "").lower() != "bhopal" for card in data["cards"])
