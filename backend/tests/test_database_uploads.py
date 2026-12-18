"""Uploads kept in the database (UPLOAD_STORAGE=database), the no-R2 setup on Cloudflare."""
import pytest

from app.models.dish import Dish
from app.models.policy import PolicyDocument
from app.models.stored_file import StoredFile
from tests.test_role_boundaries import _headers, _user

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
PDF = b"%PDF-1.4\n%test\n"


@pytest.fixture
def database_storage(monkeypatch, db):
    import app.services.worker_storage as storage

    monkeypatch.setattr(storage, "UPLOAD_STORAGE", "database")
    db.query(StoredFile).delete()
    db.commit()
    yield
    db.query(StoredFile).delete()
    db.commit()


def _dish(db, code="DB-IMG"):
    dish = Dish(code=code, name="DB Image Dish", description="x", is_active=True)
    db.add(dish)
    db.commit()
    db.refresh(dish)
    return dish


def test_dish_photo_is_stored_and_served_from_database(db, client, database_storage):
    admin = _user(db, "dbimageadmin", "admin")
    dish = _dish(db)
    response = client.post(
        f"/api/sop/dish/{dish.id}/image",
        headers=_headers(admin),
        files={"file": ("idli.png", PNG, "image/png")},
    )
    assert response.status_code == 200, response.text
    url = response.json()["image_url"]
    assert url.startswith("/api/sop/images/dish-")
    assert db.query(StoredFile).count() == 1

    served = client.get(url)
    assert served.status_code == 200
    assert served.content == PNG
    assert served.headers["content-type"] == "image/png"
    assert served.headers["x-content-type-options"] == "nosniff"
    assert "max-age" in served.headers["cache-control"]


def test_replacing_a_dish_photo_removes_the_old_one(db, client, database_storage):
    admin = _user(db, "dbreplaceadmin", "admin")
    dish = _dish(db, "DB-REPL")
    first = client.post(
        f"/api/sop/dish/{dish.id}/image", headers=_headers(admin), files={"file": ("a.png", PNG, "image/png")}
    ).json()["image_url"]
    second = client.post(
        f"/api/sop/dish/{dish.id}/image", headers=_headers(admin), files={"file": ("b.jpg", JPEG, "image/jpeg")}
    ).json()["image_url"]
    assert first != second
    assert db.query(StoredFile).count() == 1
    assert client.get(first).status_code == 404
    assert client.get(second).content == JPEG


def test_wrong_file_type_is_rejected_and_nothing_stored(db, client, database_storage):
    admin = _user(db, "dbwrongtype", "admin")
    dish = _dish(db, "DB-WRONG")
    for name, body, kind in (
        ("evil.png", b"<script>alert(1)</script>", "image/png"),
        ("doc.gif", b"GIF89a" + b"\x00" * 20, "image/gif"),
    ):
        response = client.post(
            f"/api/sop/dish/{dish.id}/image", headers=_headers(admin), files={"file": (name, body, kind)}
        )
        assert response.status_code == 422, response.text
    assert db.query(StoredFile).count() == 0


def test_customer_cannot_upload_dish_photo(db, client, database_storage):
    customer = _user(db, "dbcustomer", "customer")
    dish = _dish(db, "DB-CUST")
    response = client.post(
        f"/api/sop/dish/{dish.id}/image", headers=_headers(customer), files={"file": ("a.png", PNG, "image/png")}
    )
    assert response.status_code in (401, 403)
    assert db.query(StoredFile).count() == 0


def test_unknown_image_name_is_not_found(client, database_storage):
    assert client.get(f"/api/sop/images/dish-1-{'0' * 32}.png").status_code == 404
    assert client.get("/api/sop/images/../../etc/passwd").status_code == 404


def test_policy_pdf_is_stored_in_database_and_served(db, client, database_storage):
    admin = _user(db, "dbpolicyadmin", "admin")
    db.query(PolicyDocument).filter(PolicyDocument.slug == "db-refunds").delete()
    db.commit()
    response = client.post(
        "/api/policies/db-refunds/pdf", headers=_headers(admin), files={"file": ("r.pdf", PDF, "application/pdf")}
    )
    assert response.status_code == 200, response.text
    row = db.query(PolicyDocument).filter(PolicyDocument.slug == "db-refunds").one()
    file_name = row.file_path.rsplit("/", 1)[-1]
    served = client.get(f"/api/policies/admin/files/{file_name}", headers=_headers(admin))
    assert served.status_code == 200
    assert served.content == PDF
    assert served.headers["x-content-type-options"] == "nosniff"


def test_fake_pdf_is_rejected(db, client, database_storage):
    admin = _user(db, "dbfakepdf", "admin")
    response = client.post(
        "/api/policies/db-fake/pdf", headers=_headers(admin), files={"file": ("x.pdf", b"<html>", "application/pdf")}
    )
    assert response.status_code == 422
    assert db.query(StoredFile).count() == 0
