import json
import logging
import math
import time
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from sqlalchemy.orm import Session

from app.core.config import (
    DATA_GOV_IN_API_KEY,
    DATA_GOV_IN_RESOURCE_ID,
    MANDI_API_BASE_URL,
)
from app.models.inventory import MandiPriceRecord, MandiPriceSyncRun

logger = logging.getLogger("app.mandi")


class MandiDataProvider(Protocol):
    name: str

    def fetch_daily_prices(self) -> tuple[list[dict], dict]: ...


class DharunMandiProvider:
    name = "Dharun Mandi API (Agmarknet/data.gov.in)"

    def __init__(self, base_url: str = MANDI_API_BASE_URL):
        parsed = urlsplit(base_url)
        if parsed.scheme != "https" or not parsed.hostname:
            raise ValueError("The mandi provider URL must use HTTPS.")
        self.base_url = base_url.rstrip("/")

    def _get_json(self, url: str) -> dict:
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                request = Request(
                    url,
                    headers={
                        "Accept": "application/json",
                        "User-Agent": "Annapoorani-Website/1.0",
                    },
                )
                with urlopen(request, timeout=15) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
                    raise ValueError("Mandi provider returned an invalid response envelope.")
                return payload
            except HTTPError as exc:
                last_error = exc
                if exc.code < 500 and exc.code != 429:
                    raise RuntimeError(f"Mandi provider returned HTTP {exc.code}.") from exc
            except (URLError, TimeoutError, json.JSONDecodeError) as exc:
                last_error = exc
            if attempt < 2:
                time.sleep(2 ** attempt)
        raise RuntimeError("Mandi provider could not be reached after three attempts.") from last_error

    def fetch_daily_prices(self) -> tuple[list[dict], dict]:
        commodities_url = f"{self.base_url}/commodities?{urlencode({'state': 'Tamil Nadu'})}"
        commodities_response = self._get_json(commodities_url)
        commodity_names = sorted({
            str(item.get("commodity", "")).strip()
            for item in commodities_response["data"]
            if isinstance(item, dict) and str(item.get("commodity", "")).strip()
        })
        if not commodity_names:
            raise RuntimeError("Mandi provider returned no Tamil Nadu commodities.")

        rows: list[dict] = []
        metadata = commodities_response.get("meta", {})
        for commodity in commodity_names:
            query = urlencode({"state": "Tamil Nadu", "commodity": commodity, "limit": 1000})
            response = self._get_json(f"{self.base_url}?{query}")
            if len(response["data"]) >= 1000:
                raise RuntimeError(
                    f"Mandi provider reached the 1000-record limit for {commodity}; "
                    "refusing to save a potentially incomplete refresh."
                )
            for item in response["data"]:
                if not isinstance(item, dict) or item.get("state") != "Tamil Nadu":
                    raise RuntimeError(f"Mandi provider returned an unexpected record for {commodity}.")
                if str(item.get("commodity", "")).strip().casefold() != commodity.casefold():
                    raise RuntimeError(f"Mandi provider returned a mismatched commodity for {commodity}.")
                rows.append(item)

        source = metadata.get("source") or {}
        return rows, {
            "source": source.get("name") or self.name,
            "attribution": source.get("attribution") or "",
            "source_url": source.get("url") or "",
            "licence": source.get("licence") or "",
            "retrieved": source.get("retrieved") or "",
            "note": metadata.get("note") or "",
            "commodity_count": len(commodity_names),
        }


class DataGovInMandiProvider:
    name = "AGMARKNET via data.gov.in"
    base_url = "https://api.data.gov.in/resource"
    page_size = 1000

    def __init__(self, api_key: str, resource_id: str):
        if not api_key or not resource_id or any(char.isspace() for char in resource_id):
            raise ValueError("A data.gov.in API key and resource ID are required.")
        self.api_key = api_key
        self.resource_id = resource_id

    @staticmethod
    def _report_date(value: object) -> str:
        raw_date = str(value or "").strip()
        try:
            return date.fromisoformat(raw_date).isoformat()
        except ValueError:
            try:
                return datetime.strptime(raw_date, "%d/%m/%Y").date().isoformat()
            except ValueError as exc:
                raise ValueError("data.gov.in returned a record with an invalid arrival date.") from exc

    def _get_page(self, offset: int) -> dict:
        query = urlencode({
            "api-key": self.api_key,
            "format": "json",
            "filters[state]": "Tamil Nadu",
            "limit": self.page_size,
            "offset": offset,
        })
        request = Request(
            f"{self.base_url}/{self.resource_id}?{query}",
            headers={"Accept": "application/json", "User-Agent": "Annapoorani-Website/1.0"},
        )
        try:
            with urlopen(request, timeout=20) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise RuntimeError("The data.gov.in mandi provider could not be reached.") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("records"), list):
            raise ValueError("data.gov.in returned an invalid response envelope.")
        return payload

    def fetch_daily_prices(self) -> tuple[list[dict], dict]:
        rows: list[dict] = []
        offset = 0
        total: int | None = None
        while True:
            payload = self._get_page(offset)
            page = payload["records"]
            if total is None:
                try:
                    total = int(payload["total"])
                except (KeyError, TypeError, ValueError) as exc:
                    raise ValueError("data.gov.in response did not include a valid total count.") from exc
            if any(not isinstance(item, dict) for item in page):
                raise ValueError("data.gov.in returned an invalid market record.")
            for item in page:
                state = str(item.get("state") or "").strip()
                if state.casefold() != "tamil nadu":
                    raise ValueError("data.gov.in returned a record outside Tamil Nadu.")
                rows.append({
                    "date": self._report_date(item.get("arrival_date") or item.get("date")),
                    "state": state,
                    "district": item.get("district"),
                    "market": item.get("market"),
                    "commodity": item.get("commodity"),
                    "variety": item.get("variety") or "",
                    "grade": item.get("grade") or "",
                    "min_price": item.get("min_price"),
                    "max_price": item.get("max_price"),
                    "modal_price": item.get("modal_price"),
                })
            offset += len(page)
            if offset >= total:
                break
            if not page or len(page) < self.page_size:
                raise RuntimeError("data.gov.in returned fewer records than its total count reported.")
        if not rows:
            raise RuntimeError("data.gov.in returned no Tamil Nadu market prices.")
        return rows, {
            "source": self.name,
            "attribution": "AGMARKNET market arrivals and prices published through data.gov.in.",
            "source_url": self.base_url,
            "licence": "See the data.gov.in dataset terms.",
            "commodity_count": len({str(item["commodity"]).strip() for item in rows}),
        }


class ConfiguredMandiProvider:
    def __init__(self):
        self.providers = [DharunMandiProvider()]
        self.name = self.providers[0].name
        if DATA_GOV_IN_API_KEY and DATA_GOV_IN_RESOURCE_ID:
            self.providers.append(DataGovInMandiProvider(DATA_GOV_IN_API_KEY, DATA_GOV_IN_RESOURCE_ID))

    def fetch_daily_prices(self) -> tuple[list[dict], dict]:
        errors = []
        for provider in self.providers:
            try:
                rows, metadata = provider.fetch_daily_prices()
                return rows, {**metadata, "fallback_provider": provider.name != self.providers[0].name}
            except Exception as exc:
                errors.append(exc)
                logger.warning(
                    "Mandi provider failed provider=%s error_type=%s",
                    provider.name,
                    type(exc).__name__,
                )
        raise RuntimeError("All configured mandi data providers failed.") from errors[-1]


def _validated_record(item: dict, source: str, retrieved_at: datetime) -> dict:
    try:
        record_date = date.fromisoformat(str(item["date"]))
        minimum = Decimal(str(item["min_price"]))
        maximum = Decimal(str(item["max_price"]))
        modal = Decimal(str(item["modal_price"]))
    except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
        raise ValueError("Mandi provider returned a record with invalid date or price fields.") from exc

    if any(not value.is_finite() or value < 0 for value in (minimum, maximum, modal)):
        raise ValueError("Mandi provider returned a non-finite or negative price.")
    if minimum > maximum or modal < minimum or modal > maximum:
        raise ValueError("Mandi provider returned inconsistent min, max, and modal prices.")

    required_fields = ("district", "market", "commodity")
    if any(not str(item.get(field, "")).strip() for field in required_fields):
        raise ValueError("Mandi provider returned a record without its market identity.")

    return {
        "record_date": record_date,
        "state": "Tamil Nadu",
        "district": str(item["district"]).strip(),
        "market": str(item["market"]).strip(),
        "commodity": str(item["commodity"]).strip(),
        "variety": str(item.get("variety") or "").strip(),
        "grade": str(item.get("grade") or "").strip(),
        "minimum_price_per_quintal": minimum.quantize(Decimal("0.01")),
        "maximum_price_per_quintal": maximum.quantize(Decimal("0.01")),
        "modal_price_per_quintal": modal.quantize(Decimal("0.01")),
        "modal_price_per_kg": (modal / Decimal("100")).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP),
        "source": source,
        "retrieved_at": retrieved_at,
    }


class MandiPriceService:
    @staticmethod
    def refresh(db: Session, provider: MandiDataProvider | None = None, *, force: bool = False) -> dict:
        provider = provider or ConfiguredMandiProvider()
        started = datetime.now(timezone.utc)
        latest_run = db.query(MandiPriceSyncRun).filter(
            MandiPriceSyncRun.status == "success",
        ).order_by(MandiPriceSyncRun.completed_at.desc()).first()
        if not force and latest_run and latest_run.started_at.date() == started.date():
            return MandiPriceService.status(db)

        run = MandiPriceSyncRun(started_at=started, status="running", source=provider.name)
        db.add(run)
        db.commit()
        try:
            items, metadata = provider.fetch_daily_prices()
            if not items:
                raise RuntimeError("Mandi provider returned no price records.")
            retrieved_at = datetime.now(timezone.utc).replace(tzinfo=None)
            source = metadata.get("source") or provider.name
            records = [_validated_record(item, source, retrieved_at) for item in items]
            record_keys = {
                (row["record_date"], row["district"], row["market"], row["commodity"], row["variety"], row["grade"])
                for row in records
            }
            if len(record_keys) != len(records):
                raise RuntimeError("Mandi provider returned duplicate market records; refresh was not saved.")

            dates = sorted({row["record_date"] for row in records})
            stored_records = db.query(MandiPriceRecord).filter(
                MandiPriceRecord.state == "Tamil Nadu",
                MandiPriceRecord.record_date.in_(dates),
            ).all()
            stored_by_key = {
                (
                    row.record_date,
                    row.state,
                    row.district,
                    row.market,
                    row.commodity,
                    row.variety,
                    row.grade,
                ): row
                for row in stored_records
            }
            identity_fields = {
                "record_date",
                "state",
                "district",
                "market",
                "commodity",
                "variety",
                "grade",
            }
            for record in records:
                key = tuple(record[field] for field in (
                    "record_date",
                    "state",
                    "district",
                    "market",
                    "commodity",
                    "variety",
                    "grade",
                ))
                stored = stored_by_key.get(key)
                if stored is None:
                    db.add(MandiPriceRecord(**record))
                    continue
                for field, value in record.items():
                    if field not in identity_fields:
                        setattr(stored, field, value)
            run.status = "success"
            run.source = source
            run.record_count = len(records)
            run.commodity_count = int(metadata.get("commodity_count") or len({row["commodity"] for row in records}))
            run.latest_data_date = max(dates)
            run.completed_at = datetime.now(timezone.utc)
            run.error_summary = ""
            db.commit()
            return {
                "status": "success",
                "record_count": len(records),
                "commodity_count": run.commodity_count,
                "reporting_date": run.latest_data_date.isoformat(),
                "source": run.source,
                "attribution": metadata.get("attribution", ""),
                "source_url": metadata.get("source_url", ""),
                "licence": metadata.get("licence", ""),
                "retrieved_at": metadata.get("retrieved", ""),
                "provider_note": metadata.get("note", ""),
                "cache_used": False,
            }
        except Exception as exc:
            db.rollback()
            run = db.query(MandiPriceSyncRun).filter(MandiPriceSyncRun.id == run.id).first()
            if run is not None:
                run.status = "failed"
                run.completed_at = datetime.now(timezone.utc)
                run.error_summary = str(exc)[:1000]
                db.commit()
            logger.warning("Mandi price refresh failed error_type=%s", type(exc).__name__)
            raise

    @staticmethod
    def status(db: Session) -> dict:
        latest_run = db.query(MandiPriceSyncRun).order_by(MandiPriceSyncRun.started_at.desc()).first()
        latest_success = db.query(MandiPriceSyncRun).filter(
            MandiPriceSyncRun.status == "success",
        ).order_by(MandiPriceSyncRun.completed_at.desc()).first()
        latest_price = db.query(MandiPriceRecord.record_date).filter(
            MandiPriceRecord.state == "Tamil Nadu",
        ).order_by(MandiPriceRecord.record_date.desc()).first()
        stored_records = db.query(MandiPriceRecord).filter(
            MandiPriceRecord.state == "Tamil Nadu",
        )
        return {
            "status": latest_run.status if latest_run else "unavailable",
            "source": latest_run.source if latest_run else "",
            "last_attempt_at": latest_run.started_at.isoformat() if latest_run else None,
            "last_success_at": latest_success.completed_at.isoformat() if latest_success and latest_success.completed_at else None,
            "reporting_date": latest_price[0].isoformat() if latest_price else None,
            "record_count": stored_records.count(),
            "commodity_count": stored_records.with_entities(MandiPriceRecord.commodity).distinct().count(),
            "error": latest_run.error_summary if latest_run and latest_run.status == "failed" else "",
            "cache_used": bool(latest_price),
        }

    @staticmethod
    def prices_for_date(db: Session, target_date: date, commodity: str | None = None) -> tuple[date | None, list[MandiPriceRecord]]:
        base_query = db.query(MandiPriceRecord).filter(
            MandiPriceRecord.state == "Tamil Nadu",
            MandiPriceRecord.record_date <= target_date,
        )
        if commodity:
            base_query = base_query.filter(MandiPriceRecord.commodity == commodity)
        effective_date = base_query.with_entities(MandiPriceRecord.record_date).order_by(
            MandiPriceRecord.record_date.desc(),
        ).first()
        if effective_date is None:
            return None, []
        records = base_query.filter(MandiPriceRecord.record_date == effective_date[0]).order_by(
            MandiPriceRecord.district.asc(),
            MandiPriceRecord.market.asc(),
            MandiPriceRecord.commodity.asc(),
        ).all()
        return effective_date[0], records

    @staticmethod
    def commodity_summary(db: Session, target_date: date) -> dict:
        effective_date, records = MandiPriceService.prices_for_date(db, target_date)
        by_commodity: dict[str, dict] = {}
        for record in records:
            entry = by_commodity.setdefault(record.commodity, {"prices": [], "markets": set()})
            entry["prices"].append(float(record.modal_price_per_kg))
            entry["markets"].add(record.market)
        items = []
        for commodity, values in sorted(by_commodity.items()):
            market_prices: dict[str, list[float]] = {}
            for record in records:
                if record.commodity == commodity:
                    market_prices.setdefault(record.market, []).append(float(record.modal_price_per_kg))
            per_market = [sum(prices) / len(prices) for prices in market_prices.values()]
            items.append({
                "commodity": commodity,
                "market_count": len(per_market),
                "average_modal_price_per_kg": sum(per_market) / len(per_market) if per_market else None,
                "minimum_price_per_kg": min(values["prices"]) if values["prices"] else None,
                "maximum_price_per_kg": max(values["prices"]) if values["prices"] else None,
                "currency": "INR",
            })
        return {
            "available": bool(items),
            "reporting_date": effective_date.isoformat() if effective_date else None,
            "items": items,
            "status": MandiPriceService.status(db),
        }

    @staticmethod
    def ingredient_market_cost(
        db: Session,
        ingredient_name: str,
        ingredient_market_commodity: str,
        unit: str,
        quantity: float,
        target_date: date,
    ) -> dict:
        target_commodity = (ingredient_market_commodity or ingredient_name).strip()
        effective_date, records = MandiPriceService.prices_for_date(db, target_date, target_commodity)
        if not records:
            return {
                "available": False,
                "reason": f"No reported Tamil Nadu market price for {target_commodity}.",
                "market_commodity": target_commodity,
            }

        unit_normalized = unit.strip().casefold().replace(".", "")
        kilograms_per_unit = {
            "kg": 1.0,
            "kilogram": 1.0,
            "kilograms": 1.0,
            "g": 0.001,
            "gm": 0.001,
            "gram": 0.001,
            "grams": 0.001,
        }.get(unit_normalized)
        if kilograms_per_unit is None:
            return {
                "available": False,
                "reason": f"Unit '{unit}' cannot be reliably converted to kilograms.",
                "market_commodity": target_commodity,
                "reporting_date": effective_date.isoformat(),
            }

        market_values: dict[str, list[float]] = {}
        for record in records:
            market_values.setdefault(record.market, []).append(float(record.modal_price_per_kg))
        market_average_prices = [sum(values) / len(values) for values in market_values.values()]
        average_price = sum(market_average_prices) / len(market_average_prices)
        kilograms_used = float(quantity) * kilograms_per_unit
        cost = average_price * kilograms_used
        return {
            "available": math.isfinite(cost),
            "ingredient_name": ingredient_name,
            "market_commodity": target_commodity,
            "quantity": float(quantity),
            "unit": unit,
            "kilograms_used": kilograms_used,
            "average_price_per_kg": average_price,
            "market_count": len(market_values),
            "reporting_date": effective_date.isoformat(),
            "cost": round(cost, 2),
            "source": records[0].source,
            "reason": "",
        }
