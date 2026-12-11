from datetime import date, datetime
from decimal import Decimal

import pytest

from app.models.dish import Dish
from app.models.ingredient import Ingredient
from app.models.inventory import MandiPriceRecord
from app.models.inventory import MandiPriceSyncRun
from app.models.menu import DailyMenu
from app.models.order import Order, OrderItem
from app.models.production import ProductionBatch
from app.models.production import StockConsumption
from app.models.recipe import RecipeSOP
from app.services.eod_cost_service import EODCostService
from app.services.mandi_price_service import (
    ConfiguredMandiProvider,
    DataGovInMandiProvider,
    MandiPriceService,
    _validated_record,
)
from app.services.reporting_service import ForecastValidationService
from app.models.yield_log import YieldEntry


def _market_record(commodity: str, modal_price_per_kg: str = "50") -> MandiPriceRecord:
    modal_per_kg = Decimal(modal_price_per_kg)
    return MandiPriceRecord(
        record_date=date(2026, 12, 11),
        state="Tamil Nadu",
        district="Chennai",
        market="Koyambedu",
        commodity=commodity,
        variety="",
        grade="",
        minimum_price_per_quintal=modal_per_kg * 100,
        maximum_price_per_quintal=modal_per_kg * 100,
        modal_price_per_quintal=modal_per_kg * 100,
        modal_price_per_kg=modal_per_kg,
        source="Test AGMARKNET data",
        retrieved_at=datetime(2026, 12, 11),
    )


def test_market_prices_convert_quintals_to_kilograms_without_rounding_errors():
    record = _validated_record({
        "date": "2026-12-11",
        "state": "Tamil Nadu",
        "district": "Chennai",
        "market": "Koyambedu",
        "commodity": "Tomato",
        "min_price": "5000",
        "max_price": "7000",
        "modal_price": "6500",
    }, "AGMARKNET", datetime(2026, 12, 11))

    assert record["modal_price_per_quintal"] == Decimal("6500.00")
    assert record["modal_price_per_kg"] == Decimal("65.0000")


def test_data_gov_in_provider_normalizes_arrival_date_and_market_fields(monkeypatch):
    provider = DataGovInMandiProvider("test-key", "test-resource")
    provider.page_size = 2
    pages = {
        0: {
            "total": 3,
            "records": [
                {
                    "state": "Tamil Nadu",
                    "district": "Chennai",
                    "market": "Koyambedu",
                    "commodity": "Tomato",
                    "arrival_date": "11/12/2026",
                    "min_price": "5000",
                    "max_price": "7000",
                    "modal_price": "6500",
                },
                {
                    "state": "Tamil Nadu",
                    "district": "Madurai",
                    "market": "Mattuthavani",
                    "commodity": "Tomato",
                    "arrival_date": "2026-12-11",
                    "min_price": "4500",
                    "max_price": "6200",
                    "modal_price": "5500",
                },
            ],
        },
        2: {
            "total": 3,
            "records": [{
                "state": "Tamil Nadu",
                "district": "Salem",
                "market": "Salem",
                "commodity": "Tomato",
                "arrival_date": "11/12/2026",
                "min_price": "4000",
                "max_price": "6000",
                "modal_price": "5000",
            }],
        },
    }
    monkeypatch.setattr(provider, "_get_page", lambda offset: pages[offset])

    rows, metadata = provider.fetch_daily_prices()

    assert len(rows) == 3
    assert rows[0]["date"] == "2026-12-11"
    assert rows[0]["modal_price"] == "6500"
    assert metadata["source"] == "AGMARKNET via data.gov.in"


def test_configured_provider_automatically_uses_government_fallback(monkeypatch):
    import app.services.mandi_price_service as mandi

    class FailedDharunProvider:
        name = "Dharun"

        def __init__(self):
            pass

        def fetch_daily_prices(self):
            raise RuntimeError("offline")

    class AvailableGovernmentProvider:
        name = "AGMARKNET"

        def __init__(self, api_key, resource_id):
            assert api_key == "configured-key"
            assert resource_id == "configured-resource"

        def fetch_daily_prices(self):
            return [{"commodity": "Tomato"}], {"source": self.name}

    monkeypatch.setattr(mandi, "DATA_GOV_IN_API_KEY", "configured-key")
    monkeypatch.setattr(mandi, "DATA_GOV_IN_RESOURCE_ID", "configured-resource")
    monkeypatch.setattr(mandi, "DharunMandiProvider", FailedDharunProvider)
    monkeypatch.setattr(mandi, "DataGovInMandiProvider", AvailableGovernmentProvider)

    provider = ConfiguredMandiProvider()
    assert provider.name == "Dharun"
    rows, metadata = provider.fetch_daily_prices()

    assert rows == [{"commodity": "Tomato"}]
    assert metadata["fallback_provider"] is True


def test_failed_market_refresh_keeps_the_last_successful_snapshot(db):
    class WorkingProvider:
        name = "test provider"

        def fetch_daily_prices(self):
            return [{
                "date": "2026-12-11",
                "state": "Tamil Nadu",
                "district": "Chennai",
                "market": "Koyambedu",
                "commodity": "Tomato",
                "min_price": "5000",
                "max_price": "7000",
                "modal_price": "6500",
            }], {"source": "AGMARKNET test", "commodity_count": 1}

    class FailingProvider:
        name = "offline provider"

        def fetch_daily_prices(self):
            raise RuntimeError("offline")

    result = MandiPriceService.refresh(db, provider=WorkingProvider(), force=True)
    assert result["status"] == "success"

    with pytest.raises(RuntimeError, match="offline"):
        MandiPriceService.refresh(db, provider=FailingProvider(), force=True)

    status = MandiPriceService.status(db)
    assert status["status"] == "failed"
    assert status["cache_used"] is True
    assert status["record_count"] == 1
    assert status["last_success_at"] is not None
    assert db.query(MandiPriceSyncRun).count() == 2
    assert db.query(MandiPriceRecord).count() == 1


def test_market_refresh_updates_matching_prices_and_preserves_existing_records(db):
    class Provider:
        name = "test provider"

        def __init__(self, rows):
            self.rows = rows

        def fetch_daily_prices(self):
            return self.rows, {"source": "AGMARKNET test"}

    def row(record_date, district, market, commodity, modal_price):
        return {
            "date": record_date,
            "state": "Tamil Nadu",
            "district": district,
            "market": market,
            "commodity": commodity,
            "min_price": modal_price,
            "max_price": modal_price,
            "modal_price": modal_price,
        }

    initial_rows = [
        row("2026-12-10", "Chennai", "Koyambedu", "Tomato", "4000"),
        row("2026-12-11", "Chennai", "Koyambedu", "Tomato", "6500"),
        row("2026-12-11", "Coimbatore", "Mettupalayam", "Onion", "5000"),
    ]
    MandiPriceService.refresh(db, provider=Provider(initial_rows), force=True)

    updated_rows = [
        row("2026-12-11", "Chennai", "Koyambedu", "Tomato", "7000"),
        row("2026-12-11", "Chennai", "Koyambedu", "Potato", "4500"),
    ]
    MandiPriceService.refresh(db, provider=Provider(updated_rows), force=True)

    stored = {
        (price.record_date, price.market, price.commodity): price
        for price in db.query(MandiPriceRecord).all()
    }
    assert len(stored) == 4
    assert stored[(date(2026, 12, 10), "Koyambedu", "Tomato")].modal_price_per_kg == Decimal("40.0000")
    assert stored[(date(2026, 12, 11), "Koyambedu", "Tomato")].modal_price_per_kg == Decimal("70.0000")
    assert stored[(date(2026, 12, 11), "Mettupalayam", "Onion")].modal_price_per_kg == Decimal("50.0000")
    assert stored[(date(2026, 12, 11), "Koyambedu", "Potato")].modal_price_per_kg == Decimal("45.0000")


def test_eod_uses_sop_once_for_multiple_unlogged_batches_and_calculates_gst(db):
    service_date = date(2026, 12, 11)
    dish = Dish(code="DISH-1", name="Test dish")
    ingredient = Ingredient(
        code="ING-1",
        name="Tomato",
        unit="kg",
        market_commodity="Tomato",
    )
    menu = DailyMenu(service_date=service_date, meal_service="lunch")
    db.add_all([dish, ingredient, menu])
    db.flush()
    db.add_all([
        RecipeSOP(
            dish_id=dish.id,
            ingredient_id=ingredient.id,
            quantity_per_base_unit=0.1,
            base_unit_count=1,
            version_number=1,
        ),
        Order(
            daily_menu_id=menu.id,
            customer_name="Customer",
            items=[OrderItem(dish_id=dish.id, quantity=2, unit_price=100)],
        ),
        ProductionBatch(daily_menu_id=menu.id, dish_id=dish.id, planned_quantity=1),
        ProductionBatch(daily_menu_id=menu.id, dish_id=dish.id, planned_quantity=1),
        _market_record("Tomato"),
    ])
    db.flush()

    result = EODCostService.generate(db, service_date, [menu])

    assert result["revenue_subtotal_excluding_gst"] == 200
    assert result["gst_amount"] == 36
    assert result["customer_total_including_gst"] == 236
    assert result["ingredient_market_cost"] == pytest.approx(10)
    assert result["rough_profit_or_loss_excluding_gst"] == pytest.approx(190)
    assert result["ingredients"][0]["quantity_costed"] == pytest.approx(0.2)
    assert result["ingredients"][0]["usage_source"] == "sop_estimate_from_orders"


def test_eod_never_reports_profit_when_a_real_ingredient_price_is_missing(db):
    service_date = date(2026, 12, 11)
    dish = Dish(code="DISH-2", name="Unpriced dish")
    ingredient = Ingredient(
        code="ING-2",
        name="Rare herb",
        unit="kg",
        market_commodity="Rare herb",
    )
    menu = DailyMenu(service_date=service_date, meal_service="dinner")
    db.add_all([dish, ingredient, menu])
    db.flush()
    db.add_all([
        RecipeSOP(
            dish_id=dish.id,
            ingredient_id=ingredient.id,
            quantity_per_base_unit=0.05,
            base_unit_count=1,
            version_number=1,
        ),
        Order(
            daily_menu_id=menu.id,
            customer_name="Customer",
            items=[OrderItem(dish_id=dish.id, quantity=1, unit_price=100)],
        ),
    ])
    db.flush()

    result = EODCostService.generate(db, service_date, [menu])

    assert result["market_cost_complete"] is False
    assert result["ingredient_market_cost"] is None
    assert result["rough_profit_or_loss_excluding_gst"] is None
    assert result["missing_market_price_ingredients"] == ["Rare herb"]


def test_forecast_validation_compares_saved_lock_prediction_to_measured_usage(db):
    service_date = date(2026, 12, 11)
    dish = Dish(code="DISH-3", name="Forecast dish")
    ingredient = Ingredient(code="ING-3", name="Flour", unit="kg")
    menu = DailyMenu(service_date=service_date, meal_service="breakfast")
    db.add_all([dish, ingredient, menu])
    db.flush()
    batch = ProductionBatch(
        daily_menu_id=menu.id,
        dish_id=dish.id,
        planned_quantity=2,
    )
    db.add(batch)
    db.flush()
    db.add_all([
        StockConsumption(
            production_batch_id=batch.id,
            ingredient_id=ingredient.id,
            quantity_required=2,
            predicted_quantity=2.5,
            quantity_allocated=2.5,
            quantity_used=2.8,
            quantity_wasted=0.2,
            quantity_shortage=0,
            usage_source="measured",
        ),
        YieldEntry(
            production_batch_id=batch.id,
            actual_yield=2,
        ),
    ])
    db.flush()

    report = ForecastValidationService.validate_day(db, service_date)

    assert report["status"] == "validated"
    assert report["mean_absolute_percentage_error"] == pytest.approx(20)
    assert report["comparisons"][0]["predicted_quantity"] == pytest.approx(2.5)
    assert report["comparisons"][0]["actual_quantity"] == pytest.approx(3.0)
