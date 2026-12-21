from datetime import timezone
from functools import wraps
from flask import Flask, g, redirect, render_template, request, url_for
from sqlalchemy import func
from sqlalchemy.orm import joinedload

from app.config import settings
from app.database import SessionLocal
from app.models import Bill, InventoryItem, User
from app.security import decode_session_token
from app.services import IST

flask_app = Flask(
    __name__,
    template_folder="../templates",
    static_folder="../static",
)


@flask_app.template_filter("ist_time")
def format_ist_time(dt):
    if not dt:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST).strftime("%I:%M:%S %p")


@flask_app.before_request
def load_current_user():
    g.user = None
    g.low_stock_count = 0
    token = request.cookies.get(settings.SESSION_COOKIE_NAME)
    payload = decode_session_token(token) if token else None
    if payload:
        db = SessionLocal()
        try:
            user = (
                db.query(User)
                .filter(User.id == payload["uid"], User.is_active.is_(True))
                .first()
            )
            if user:
                g.user = {
                    "id": user.id,
                    "full_name": user.full_name,
                    "email": user.email,
                    "role": user.role,
                }
                g.low_stock_count = (
                    db.query(func.count(InventoryItem.id))
                    .filter(InventoryItem.stock_qty <= InventoryItem.low_stock_threshold)
                    .scalar()
                    or 0
                )
        finally:
            db.close()


@flask_app.context_processor
def inject_globals():
    return {
        "shop_name": settings.SHOP_NAME,
        "shop_address": settings.SHOP_ADDRESS,
        "shop_phone": settings.SHOP_PHONE,
        "shop_email": settings.SHOP_EMAIL,
        "shop_gst": settings.SHOP_GST_NUMBER,
        "currency": settings.CURRENCY_SYMBOL,
        "current_user": g.user,
        "low_stock_count": g.low_stock_count,
    }


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not g.user:
            return redirect(url_for("login_page"))
        return fn(*args, **kwargs)
    return wrapper


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not g.user or g.user.get("role") != "admin":
            return redirect(url_for("admin_login_page"))
        return fn(*args, **kwargs)
    return wrapper


@flask_app.route("/")
def index():
    if g.user:
        if g.user.get("role") == "admin":
            return redirect(url_for("admin_page"))
        return redirect(url_for("dashboard_page"))
    return redirect(url_for("login_page"))


@flask_app.route("/login")
def login_page():
    if g.user:
        if g.user.get("role") == "admin":
            return redirect(url_for("admin_page"))
        return redirect(url_for("dashboard_page"))
    return render_template("login.html")


@flask_app.route("/register")
def register_page():
    if g.user:
        return redirect(url_for("dashboard_page"))
    return render_template("register.html", require_invite_code=bool(settings.REGISTRATION_INVITE_CODE))


@flask_app.route("/admin/login")
def admin_login_page():
    if g.user and g.user.get("role") == "admin":
        return redirect(url_for("admin_page"))
    return render_template("admin_login.html")


@flask_app.route("/admin")
@admin_required
def admin_page():
    return render_template("admin.html")


@flask_app.route("/profile")
@login_required
def profile_page():
    return render_template("profile.html")


@flask_app.route("/dashboard")
@login_required
def dashboard_page():
    db = SessionLocal()
    try:
        items = db.query(InventoryItem).order_by(InventoryItem.model_no.asc()).all()
        inventory_catalog = [
            {
                "model_no": i.model_no,
                "item_name": i.item_name,
                "category": i.category,
                "brand": i.brand,
                "description": i.description,
                "unit_price": round(float(i.unit_price or 0), 2),
                "stock_qty": int(i.stock_qty or 0),
                "low_stock_threshold": int(i.low_stock_threshold or 0),
            }
            for i in items
        ]
        return render_template("dashboard.html", inventory_catalog=inventory_catalog)
    finally:
        db.close()


@flask_app.route("/history")
@login_required
def history_page():
    db = SessionLocal()
    try:
        total_bills = db.query(func.count(Bill.id)).scalar() or 0
        total_revenue = db.query(func.coalesce(func.sum(Bill.total_payable), 0.0)).scalar() or 0.0
        total_advance = db.query(func.coalesce(func.sum(Bill.advance_amount), 0.0)).scalar() or 0.0
        total_balance = db.query(func.coalesce(func.sum(Bill.balance_payable), 0.0)).scalar() or 0.0

        bills = db.query(Bill).options(joinedload(Bill.items)).order_by(Bill.id.desc()).all()
        bills_data = [
            {
                "id": b.id,
                "bill_number": b.bill_number,
                "customer_name": b.customer_name,
                "customer_contact": b.customer_contact,
                "customer_gender": b.customer_gender,
                "customer_age": b.customer_age,
                "order_date": b.order_date.isoformat() if b.order_date else "",
                "delivery_date": b.delivery_date.isoformat() if b.delivery_date else "",
                "total_payable": round(float(b.total_payable or 0), 2),
                "advance_amount": round(float(b.advance_amount or 0), 2),
                "balance_payable": round(float(b.balance_payable or 0), 2),
                "payment_method": b.payment_method or "Cash",
                "status": b.status,
                "items": [
                    {
                        "lens_model_no": it.lens_model_no,
                        "lens_company": it.lens_company,
                        "frame_model_no": it.frame_model_no,
                        "frame_name": it.frame_name,
                        "quantity": it.quantity,
                    }
                    for it in b.items
                ],
            }
            for b in bills
        ]
        initial_data = {
            "stats": {
                "total_bills": int(total_bills),
                "total_revenue": round(float(total_revenue), 2),
                "total_advance": round(float(total_advance), 2),
                "total_balance": round(float(total_balance), 2),
            },
            "bills": bills_data,
        }
        return render_template("history.html", initial_data=initial_data)
    finally:
        db.close()


@flask_app.route("/inventory")
@login_required
def inventory_page():
    db = SessionLocal()
    try:
        items = db.query(InventoryItem).order_by(InventoryItem.id.desc()).all()
        items_data = [
            {
                "id": i.id,
                "model_no": i.model_no,
                "item_name": i.item_name,
                "category": i.category,
                "brand": i.brand,
                "description": i.description,
                "unit_price": round(float(i.unit_price or 0), 2),
                "stock_qty": int(i.stock_qty or 0),
                "low_stock_threshold": int(i.low_stock_threshold or 0),
                "is_low_stock": int(i.stock_qty or 0) <= int(i.low_stock_threshold or 0),
            }
            for i in items
        ]
        initial_inventory = {
            "summary": {
                "total_items": len(items_data),
                "total_units": sum(i["stock_qty"] for i in items_data),
                "low_stock_count": sum(1 for i in items_data if i["is_low_stock"]),
                "out_of_stock_count": sum(1 for i in items_data if i["stock_qty"] <= 0),
            },
            "items": items_data,
        }
        return render_template("inventory.html", initial_inventory=initial_inventory)
    finally:
        db.close()


@flask_app.route("/bill/<int:bill_id>")
@login_required
def bill_print_page(bill_id: int):
    db = SessionLocal()
    try:
        bill = db.query(Bill).options(joinedload(Bill.items)).filter(Bill.id == bill_id).first()
        if not bill:
            return "Bill not found", 404
        return render_template("bill_print.html", bill=bill)
    finally:
        db.close()
