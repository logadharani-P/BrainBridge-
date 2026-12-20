"""Profile lifecycle, validation, and cross-student isolation."""

from __future__ import annotations

from fastapi.testclient import TestClient

VALID_ONBOARDING = {
    "full_name": "  Meera   Raman ",
    "academic_level": "undergraduate",
    "programme": "Computer Science and Engineering",
    "current_year": 2,
    "current_semester": 4,
    "preferred_language": "en",
    "learning_style": "visual",
    "interests": ["Programming", "Artificial Intelligence", "Mathematics"],
}


def test_first_request_provisions_empty_profile(client_a: TestClient) -> None:
    response = client_a.get("/api/v1/profile")
    assert response.status_code == 200
    body = response.json()
    assert body["onboarding_completed"] is False
    assert body["interests"] == []
    assert body["full_name"] is None
    assert body["email"] == "a@example.edu"


def test_profile_is_not_duplicated_on_repeated_reads(client_a: TestClient) -> None:
    first = client_a.get("/api/v1/profile").json()
    second = client_a.get("/api/v1/profile").json()
    assert first["id"] == second["id"]


def test_onboarding_persists_details_and_interests(client_a: TestClient) -> None:
    response = client_a.post("/api/v1/profile/onboarding", json=VALID_ONBOARDING)
    assert response.status_code == 200
    body = response.json()
    assert body["full_name"] == "Meera Raman"
    assert body["onboarding_completed"] is True
    assert body["current_year"] == 2
    assert {item["category"] for item in body["interests"]} == {
        "Programming",
        "Artificial Intelligence",
        "Mathematics",
    }

    reloaded = client_a.get("/api/v1/profile").json()
    assert reloaded["onboarding_completed"] is True
    assert len(reloaded["interests"]) == 3


def test_onboarding_rejects_out_of_range_year(client_a: TestClient) -> None:
    payload = {**VALID_ONBOARDING, "current_year": 9}
    response = client_a.post("/api/v1/profile/onboarding", json=payload)
    assert response.status_code == 422
    fields = {item["field"] for item in response.json()["error"]["fields"]}
    assert any("current_year" in field for field in fields)


def test_onboarding_rejects_unknown_interest(client_a: TestClient) -> None:
    payload = {**VALID_ONBOARDING, "interests": ["Underwater Basket Weaving"]}
    response = client_a.post("/api/v1/profile/onboarding", json=payload)
    assert response.status_code == 422


def test_onboarding_requires_at_least_one_interest(client_a: TestClient) -> None:
    payload = {**VALID_ONBOARDING, "interests": []}
    assert client_a.post("/api/v1/profile/onboarding", json=payload).status_code == 422


def test_partial_update_keeps_onboarding_state(client_a: TestClient) -> None:
    client_a.post("/api/v1/profile/onboarding", json=VALID_ONBOARDING)
    response = client_a.patch("/api/v1/profile", json={"programme": "Information Technology"})
    assert response.status_code == 200
    body = response.json()
    assert body["programme"] == "Information Technology"
    assert body["onboarding_completed"] is True
    assert body["full_name"] == "Meera Raman"


def test_invalid_learning_style_is_rejected(client_a: TestClient) -> None:
    response = client_a.patch("/api/v1/profile", json={"learning_style": "telepathic"})
    assert response.status_code == 422


def test_interests_can_be_replaced(client_a: TestClient) -> None:
    client_a.post("/api/v1/profile/onboarding", json=VALID_ONBOARDING)
    response = client_a.put(
        "/api/v1/profile/interests",
        json={"interests": ["Data Science", "Science"]},
    )
    assert response.status_code == 200
    categories = {item["category"] for item in response.json()["interests"]}
    assert categories == {"Data Science", "Science"}


def test_duplicate_interests_are_collapsed(client_a: TestClient) -> None:
    response = client_a.put(
        "/api/v1/profile/interests",
        json={"interests": ["Programming", "Programming", "Mathematics"]},
    )
    assert response.status_code == 200
    assert len(response.json()["interests"]) == 2


def test_dashboard_metrics_derive_from_real_rows(client_a: TestClient) -> None:
    empty = client_a.get("/api/v1/dashboard").json()
    assert empty["metrics"]["interests_count"] == 0
    assert empty["metrics"]["profile_completeness"] == 0

    client_a.post("/api/v1/profile/onboarding", json=VALID_ONBOARDING)
    filled = client_a.get("/api/v1/dashboard").json()
    assert filled["metrics"]["profile_completeness"] == 100
    assert filled["metrics"]["interests_count"] == 3
    assert filled["metrics"]["member_since_days"] == 0


def test_students_cannot_see_each_others_profiles(
    client_a: TestClient, client_b: TestClient
) -> None:
    client_a.post("/api/v1/profile/onboarding", json=VALID_ONBOARDING)

    profile_a = client_a.get("/api/v1/profile").json()
    profile_b = client_b.get("/api/v1/profile").json()

    assert profile_a["id"] != profile_b["id"]
    assert profile_b["onboarding_completed"] is False
    assert profile_b["interests"] == []
    assert profile_b["email"] == "b@example.edu"


def test_profile_endpoints_never_accept_a_user_id(client_a: TestClient) -> None:
    """A client-supplied identifier must be ignored, not honoured."""
    response = client_a.get(
        "/api/v1/profile",
        params={"user_id": "22222222-2222-2222-2222-222222222222"},
    )
    assert response.status_code == 200
    assert response.json()["email"] == "a@example.edu"
