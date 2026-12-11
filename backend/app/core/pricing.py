from decimal import Decimal, ROUND_HALF_UP


GST_RATE_PERCENT = Decimal("18")
GST_RATE = GST_RATE_PERCENT / Decimal("100")


def round_rupees(value: Decimal | float | int) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def calculate_gst(subtotal: Decimal | float | int) -> Decimal:
    return round_rupees(Decimal(str(subtotal)) * GST_RATE)
