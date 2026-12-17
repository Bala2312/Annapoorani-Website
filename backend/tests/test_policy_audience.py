"""Policies are shown only to the audience they were written for."""
from test_role_boundaries import _headers, _user


def _save(client, admin, slug, audience):
    response = client.put(
        f"/api/policies/{slug}",
        json={"title": slug.title(), "text_content": f"{slug} text", "is_published": True, "audience": audience},
        headers=_headers(admin),
    )
    assert response.status_code == 200, response.text
    assert response.json()["audience"] == audience


def test_policy_audience_controls_visibility(db, client):
    admin = _user(db, "pol_admin", "admin")
    manager = _user(db, "pol_manager", "manager")
    staff = _user(db, "pol_staff", "staff")
    customer = _user(db, "pol_customer", "customer")
    for slug, audience in [("refund", "customer"), ("hygiene", "staff"), ("cash", "manager"),
                           ("security", "admin"), ("welcome", "all")]:
        _save(client, admin, slug, audience)

    public = {p["slug"] for p in client.get("/api/policies").json()["policies"]}
    assert public == {"refund", "welcome"}

    def team(user):
        response = client.get("/api/policies/team", headers=_headers(user))
        assert response.status_code == 200, response.text
        return {p["slug"] for p in response.json()["policies"]}

    assert team(staff) == {"hygiene", "welcome"}
    assert team(manager) == {"hygiene", "cash", "welcome"}
    assert team(admin) == {"hygiene", "cash", "security", "welcome"}
    assert client.get("/api/policies/team", headers=_headers(customer)).status_code == 403
    assert client.get("/api/policies/team").status_code == 401

    admin_rows = {p["slug"]: p["audience"] for p in client.get("/api/policies/admin", headers=_headers(admin)).json()["policies"]}
    assert admin_rows["cash"] == "manager"


def test_policy_audience_rejects_unknown_values(db, client):
    admin = _user(db, "pol_admin2", "admin")
    response = client.put(
        "/api/policies/odd",
        json={"title": "Odd", "text_content": "", "is_published": True, "audience": "everyone-ever"},
        headers=_headers(admin),
    )
    assert response.status_code == 422
