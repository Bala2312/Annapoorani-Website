from decimal import Decimal

from app.core.config import BUSINESS_ADDRESS, BUSINESS_FSSAI, BUSINESS_PHONE
from app.models.order import Order
from app.services.invoice_service import render_order_invoice


def test_public_settings_show_business_details(client):
    data = client.get("/api/settings/public").json()
    assert data["fssai_number"] == BUSINESS_FSSAI
    assert data["kitchen_address"]
    assert data["business_phone"]


def test_receipt_shows_address_phone_and_fssai():
    order = Order(id=1, customer_name="Test", status="placed", payment_status="unpaid",
                  gst_rate_percent=Decimal("5"), items=[])
    html = render_order_invoice(order)
    assert BUSINESS_ADDRESS in html
    assert BUSINESS_PHONE in html
    assert f"FSSAI Reg. No. {BUSINESS_FSSAI}" in html
