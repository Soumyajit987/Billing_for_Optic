from datetime import datetime, timedelta, timezone
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.config import settings
from app.models import Bill, BillingHistory, InventoryItem, User
from app.security import hash_password

IST = timezone(timedelta(hours=5, minutes=30))


def ensure_bootstrap_admin(db: Session) -> None:
    email = settings.ADMIN_EMAIL.strip().lower()
    password = settings.ADMIN_PASSWORD
    if not email or not password:
        return
    existing = db.query(User).filter(User.email == email).first()
    if not existing:
        admin = User(
            full_name=settings.ADMIN_NAME,
            email=email,
            password_hash=hash_password(settings.ADMIN_PASSWORD),
            role="admin",
            is_active=True,
        )
        db.add(admin)
        db.commit()


def log_history(
    db: Session,
    category: str,
    action: str,
    details: str = "",
    admin_id: int | None = None,
    bill_number: str | None = None,
    ip_address: str = "",
) -> None:
    entry = BillingHistory(
        admin_id=admin_id,
        bill_number=bill_number,
        category=category,
        action=action,
        details=details,
        ip_address=ip_address,
    )
    db.add(entry)
    db.commit()


def generate_bill_number(db: Session) -> str:
    now_ist = datetime.now(IST)
    date_part = now_ist.strftime("%d%m%y")
    prefix = f"MO{date_part}"
    existing = (
        db.query(Bill.bill_number)
        .filter(Bill.bill_number.like(f"{prefix}%"))
        .all()
    )
    max_seq = 0
    for (num,) in existing:
        tail = num[len(prefix):]
        if tail.isdigit():
            max_seq = max(max_seq, int(tail))
    seq = max_seq + 1
    while True:
        candidate = f"{prefix}{seq:02d}"
        if not db.query(Bill.id).filter(Bill.bill_number == candidate).first():
            return candidate
        seq += 1


def adjust_inventory_stock(
    db: Session,
    model_no: str | None,
    delta: int,
) -> InventoryItem | None:
    code = (model_no or "").strip()
    if not code or delta == 0:
        return None
    item = (
        db.query(InventoryItem)
        .filter(func.lower(InventoryItem.model_no) == code.lower())
        .first()
    )
    if not item:
        return None
    item.stock_qty = max(0, int(item.stock_qty) + int(delta))
    return item


def calculate_totals(
    items_data: list,
    discount: float = 0.0,
    tax_rate: float = 0.0,
    advance_amount: float = 0.0,
    discount_type: str = "percent",
    frame_discount: float = 0.0,
    frame_discount_type: str = "percent",
    lens_discount: float = 0.0,
    lens_discount_type: str = "percent",
) -> tuple[float, float, float, float, float, list[dict]]:
    subtotal = 0.0
    frame_subtotal = 0.0
    lens_subtotal = 0.0
    prepared_items = []
    for item in items_data:
        qty = int(getattr(item, "quantity", 1) or 1)
        lens_price = round(float(getattr(item, "lens_price", 0.0) or 0.0), 2)
        frame_price = round(float(getattr(item, "frame_price", 0.0) or 0.0), 2)
        frame_subtotal += round(frame_price * qty, 2)
        lens_subtotal += round(lens_price * qty, 2)
        line_total = round((lens_price + frame_price) * qty, 2)
        subtotal += line_total
        prepared_items.append({
            "quantity": qty,
            "lens_model_no": (getattr(item, "lens_model_no", None) or "").strip() or None,
            "lens_company": (getattr(item, "lens_company", None) or "").strip() or None,
            "lens_description": (getattr(item, "lens_description", None) or "").strip() or None,
            "lens_power_re": (getattr(item, "lens_power_re", None) or "").strip() or None,
            "lens_power_le": (getattr(item, "lens_power_le", None) or "").strip() or None,
            "lens_price": lens_price,
            "frame_model_no": (getattr(item, "frame_model_no", None) or "").strip() or None,
            "frame_name": (getattr(item, "frame_name", None) or "").strip() or None,
            "frame_description": (getattr(item, "frame_description", None) or "").strip() or None,
            "frame_price": frame_price,
            "line_total": line_total,
        })

    subtotal = round(subtotal, 2)
    frame_subtotal = round(frame_subtotal, 2)
    lens_subtotal = round(lens_subtotal, 2)

    raw_frame_disc = float(frame_discount or 0.0)
    raw_lens_disc = float(lens_discount or 0.0)
    if raw_frame_disc > 0 or raw_lens_disc > 0:
        if frame_discount_type == "percent":
            f_disc = round(frame_subtotal * (min(max(raw_frame_disc, 0.0), 100.0) / 100.0), 2)
        else:
            f_disc = round(min(max(raw_frame_disc, 0.0), frame_subtotal), 2)
        if lens_discount_type == "percent":
            l_disc = round(lens_subtotal * (min(max(raw_lens_disc, 0.0), 100.0) / 100.0), 2)
        else:
            l_disc = round(min(max(raw_lens_disc, 0.0), lens_subtotal), 2)
        discount_val = round(min(f_disc + l_disc, subtotal), 2)
    else:
        raw_discount = float(discount or 0.0)
        if discount_type == "percent":
            pct = min(max(raw_discount, 0.0), 100.0)
            discount_val = round(subtotal * (pct / 100.0), 2)
        else:
            discount_val = round(min(max(raw_discount, 0.0), subtotal), 2)

    taxable = max(0.0, subtotal - discount_val)
    tax_val = round(taxable * (float(tax_rate or 0.0) / 100.0), 2)
    total_payable = round(taxable + tax_val, 2)
    advance_val = round(min(float(advance_amount or 0.0), total_payable), 2)
    balance_payable = round(max(0.0, total_payable - advance_val), 2)
    return subtotal, discount_val, total_payable, advance_val, balance_payable, prepared_items


def calculate_discount_breakdown(
    items_data: list,
    frame_discount: float = 0.0,
    frame_discount_type: str = "percent",
    lens_discount: float = 0.0,
    lens_discount_type: str = "percent",
) -> tuple[float, float]:
    frame_subtotal = 0.0
    lens_subtotal = 0.0
    for item in items_data:
        qty = int(getattr(item, "quantity", 1) or 1)
        lens_price = round(float(getattr(item, "lens_price", 0.0) or 0.0), 2)
        frame_price = round(float(getattr(item, "frame_price", 0.0) or 0.0), 2)
        frame_subtotal += round(frame_price * qty, 2)
        lens_subtotal += round(lens_price * qty, 2)
    frame_subtotal = round(frame_subtotal, 2)
    lens_subtotal = round(lens_subtotal, 2)

    raw_frame_disc = float(frame_discount or 0.0)
    raw_lens_disc = float(lens_discount or 0.0)
    if frame_discount_type == "percent":
        f_disc = round(frame_subtotal * (min(max(raw_frame_disc, 0.0), 100.0) / 100.0), 2)
    else:
        f_disc = round(min(max(raw_frame_disc, 0.0), frame_subtotal), 2)

    if lens_discount_type == "percent":
        l_disc = round(lens_subtotal * (min(max(raw_lens_disc, 0.0), 100.0) / 100.0), 2)
    else:
        l_disc = round(min(max(raw_lens_disc, 0.0), lens_subtotal), 2)

    return f_disc, l_disc