import csv
import io
import secrets
import threading
import time
from datetime import date, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.database import get_db
from app.models import Bill, BillItem, BillingHistory, InventoryItem, User
from app.schemas import (
    BillCreate,
    BillOut,
    BillUpdate,
    InventoryItemCreate,
    InventoryItemOut,
    InventoryItemUpdate,
    LoginRequest,
    PasswordChangeRequest,
    ProfileUpdateRequest,
    RegisterRequest,
    UserStatusUpdateRequest,
)
from app.security import create_session_token, decode_session_token, hash_password, verify_password
from app.services import IST, adjust_inventory_stock, calculate_discount_breakdown, calculate_totals, generate_bill_number, log_history


def _to_ist_str(dt, fmt: str = "%Y-%m-%d %I:%M:%S %p") -> str:
    if not dt:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST).strftime(fmt)

router = APIRouter(prefix="/api", tags=["Monalisa Optic Billing API"])

_LOGIN_ATTEMPTS: dict[str, list[float]] = {}
_LOGIN_LOCK = threading.Lock()
_MAX_LOGIN_ATTEMPTS = 5
_LOCKOUT_SECONDS = 900  # 15 minutes


def _check_login_rate_limit(key: str) -> None:
    now = time.time()
    with _LOGIN_LOCK:
        attempts = [ts for ts in _LOGIN_ATTEMPTS.get(key, []) if now - ts < _LOCKOUT_SECONDS]
        _LOGIN_ATTEMPTS[key] = attempts
        if len(attempts) >= _MAX_LOGIN_ATTEMPTS:
            wait_min = max(1, int((_LOCKOUT_SECONDS - (now - attempts[0]) + 59) // 60))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Too many failed login attempts. Try again in {wait_min} minute(s).",
            )


def _record_failed_login(key: str) -> None:
    now = time.time()
    with _LOGIN_LOCK:
        attempts = [ts for ts in _LOGIN_ATTEMPTS.get(key, []) if now - ts < _LOCKOUT_SECONDS]
        attempts.append(now)
        _LOGIN_ATTEMPTS[key] = attempts


def _clear_login_attempts(key: str) -> None:
    with _LOGIN_LOCK:
        _LOGIN_ATTEMPTS.pop(key, None)



def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(settings.SESSION_COOKIE_NAME)
    payload = decode_session_token(token) if token else None
    if not payload:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
    user = db.query(User).filter(User.id == payload["uid"], User.is_active.is_(True)).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session.")
    return user


def get_current_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required.")
    return user


@router.get("/health")
def health_check(db: Session = Depends(get_db)):
    db.execute(func.now())
    return {"status": "ok", "shop": settings.SHOP_NAME}


@router.post("/auth/register", status_code=status.HTTP_201_CREATED)
def register_user(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    if settings.REGISTRATION_INVITE_CODE:
        if not secrets.compare_digest(payload.invite_code.strip(), settings.REGISTRATION_INVITE_CODE):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid or missing staff invite code.")

    email = payload.email.strip().lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="An account with this email already exists.")

    user = User(
        full_name=payload.full_name.strip(),
        email=email,
        password_hash=hash_password(payload.password),
        role="user",
        is_active=False,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    ip = request.client.host if request.client else ""
    log_history(db, "AUTH", "User Registered (Pending)", f"{user.full_name} ({user.email}) requested account approval.", admin_id=user.id, ip_address=ip)
    return {
        "message": "Registration submitted! Please wait for Admin approval before signing in.",
        "pending_approval": True,
        "user": {"id": user.id, "full_name": user.full_name, "email": user.email, "role": user.role, "is_active": user.is_active},
    }


@router.post("/auth/login")
def login_user(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    ip = request.client.host if request.client else "unknown"
    rate_key = f"user:{ip}:{email}"
    _check_login_rate_limit(rate_key)
    user = db.query(User).filter(User.email == email, User.role == "user").first()
    if not user or not verify_password(payload.password, user.password_hash):
        _record_failed_login(rate_key)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
    _clear_login_attempts(rate_key)
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is pending Admin approval or disabled.")

    token = create_session_token(user.id, "user")
    response.set_cookie(
        key=settings.SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.COOKIE_SECURE,
        path="/",
    )
    ip = request.client.host if request.client else ""
    log_history(db, "AUTH", "User Login", f"{user.full_name} ({user.email}) logged in.", admin_id=user.id, ip_address=ip)
    return {"message": "Login successful", "user": {"id": user.id, "full_name": user.full_name, "email": user.email, "role": user.role}}


@router.post("/admin/login")
def login_admin(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    ip = request.client.host if request.client else "unknown"
    rate_key = f"admin:{ip}:{email}"
    _check_login_rate_limit(rate_key)
    user = db.query(User).filter(User.email == email, User.role == "admin").first()
    if not user or not verify_password(payload.password, user.password_hash):
        _record_failed_login(rate_key)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid admin email or password.")
    _clear_login_attempts(rate_key)
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin account is disabled.")

    token = create_session_token(user.id, "admin")
    response.set_cookie(
        key=settings.SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.COOKIE_SECURE,
        path="/",
    )
    ip = request.client.host if request.client else ""
    log_history(db, "AUTH", "Admin Login", f"Admin {user.email} logged in.", admin_id=user.id, ip_address=ip)
    return {"message": "Admin login successful", "user": {"id": user.id, "full_name": user.full_name, "email": user.email, "role": user.role}}


@router.post("/auth/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    token = request.cookies.get(settings.SESSION_COOKIE_NAME)
    payload = decode_session_token(token) if token else None
    if payload:
        ip = request.client.host if request.client else ""
        label = "Admin Logout" if payload.get("role") == "admin" else "User Logout"
        log_history(db, "AUTH", label, "Signed out.", admin_id=payload.get("uid"), ip_address=ip)
    response.delete_cookie(settings.SESSION_COOKIE_NAME, path="/")
    return {"message": "Logged out"}




@router.patch("/auth/profile")
def update_profile(payload: ProfileUpdateRequest, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    new_name = payload.full_name.strip()
    if len(new_name) < 2:
        raise HTTPException(status_code=400, detail="Full name must be at least 2 characters.")
    old_name = user.full_name
    user.full_name = new_name
    db.commit()
    db.refresh(user)
    ip = request.client.host if request.client else ""
    log_history(db, "AUTH", "Updated Profile Name", f"{user.email}: '{old_name}' -> '{new_name}'", admin_id=user.id, ip_address=ip)
    return {"message": "Name updated successfully.", "full_name": user.full_name, "email": user.email}


@router.post("/auth/change-password")
def change_password(payload: PasswordChangeRequest, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    user.password_hash = hash_password(payload.new_password)
    db.commit()
    ip = request.client.host if request.client else ""
    log_history(db, "AUTH", "Changed Password", f"{user.email} updated their password.", admin_id=user.id, ip_address=ip)
    return {"message": "Password updated successfully."}


@router.patch("/admin/users/{user_id}/status")
def update_user_status(user_id: int, payload: UserStatusUpdateRequest, request: Request, admin: User = Depends(get_current_admin), db: Session = Depends(get_db)):
    target = db.query(User).filter(User.id == user_id, User.role == "user").first()
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")
    target.is_active = bool(payload.is_active)
    db.commit()
    db.refresh(target)
    ip = request.client.host if request.client else ""
    action_label = "Approved User" if target.is_active else "Disabled User"
    log_history(db, "AUTH", action_label, f"{target.full_name} ({target.email}) set to {'Active' if target.is_active else 'Disabled'}.", admin_id=admin.id, ip_address=ip)
    return {"message": action_label, "id": target.id, "is_active": target.is_active}


@router.get("/admin/overview")
def admin_overview(admin: User = Depends(get_current_admin), db: Session = Depends(get_db)):
    users = db.query(User).filter(User.role == "user").order_by(User.id.desc()).all()
    history_rows = db.query(BillingHistory).order_by(BillingHistory.id.desc()).limit(500).all()

    user_map = {u.id: u for u in db.query(User).all()}
    login_stats: dict[int, dict] = {}
    for h in history_rows:
        if h.admin_id and h.action in ("User Login", "User Registered"):
            st = login_stats.setdefault(h.admin_id, {"count": 0, "last_login": None, "last_ip": ""})
            if h.action == "User Login":
                st["count"] += 1
            if st["last_login"] is None:
                st["last_login"] = _to_ist_str(h.created_at)
                st["last_ip"] = h.ip_address or ""

    users_out = [
        {
            "id": u.id,
            "full_name": u.full_name,
            "email": u.email,
            "is_active": u.is_active,
            "created_at": _to_ist_str(u.created_at, "%Y-%m-%d"),
            "login_count": login_stats.get(u.id, {}).get("count", 0),
            "last_login": login_stats.get(u.id, {}).get("last_login"),
            "last_ip": login_stats.get(u.id, {}).get("last_ip", ""),
        }
        for u in users
    ]

    history_out = []
    for r in history_rows:
        actor = user_map.get(r.admin_id)
        history_out.append({
            "id": r.id,
            "actor_name": actor.full_name if actor else "System",
            "actor_email": actor.email if actor else "-",
            "actor_role": actor.role if actor else "-",
            "category": r.category,
            "bill_number": r.bill_number,
            "action": r.action,
            "details": r.details,
            "ip_address": r.ip_address,
            "created_at": _to_ist_str(r.created_at),
        })

    return {"users": users_out, "history": history_out}


@router.get("/stats")
def get_stats(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    total_bills = db.query(func.count(Bill.id)).scalar() or 0
    total_revenue = db.query(func.coalesce(func.sum(Bill.total_payable), 0.0)).scalar() or 0.0
    total_advance = db.query(func.coalesce(func.sum(Bill.advance_amount), 0.0)).scalar() or 0.0
    total_balance = db.query(func.coalesce(func.sum(Bill.balance_payable), 0.0)).scalar() or 0.0
    return {
        "total_bills": int(total_bills),
        "total_revenue": round(float(total_revenue), 2),
        "total_advance": round(float(total_advance), 2),
        "total_balance": round(float(total_balance), 2),
    }


def _filtered_bills_query(
    db: Session,
    q: str = "",
    status_filter: str = "",
    payment_method: str = "",
    date_from: str = "",
    date_to: str = "",
    sort_order: str = "desc",
):
    query = db.query(Bill).options(joinedload(Bill.items))
    if q.strip():
        like = f"%{q.strip()}%"
        query = query.filter(
            (Bill.bill_number.ilike(like))
            | (Bill.customer_name.ilike(like))
            | (Bill.customer_contact.ilike(like))
        )
    if status_filter.strip():
        query = query.filter(Bill.status == status_filter.strip())
    if payment_method.strip():
        query = query.filter(Bill.payment_method == payment_method.strip())
    if date_from.strip():
        try:
            query = query.filter(Bill.order_date >= date.fromisoformat(date_from.strip()))
        except ValueError:
            pass
    if date_to.strip():
        try:
            query = query.filter(Bill.order_date <= date.fromisoformat(date_to.strip()))
        except ValueError:
            pass
    if sort_order.strip().lower() == "asc":
        query = query.order_by(Bill.id.asc())
    else:
        query = query.order_by(Bill.id.desc())
    return query


@router.get("/bills", response_model=list[BillOut])
def list_bills(
    q: str = "",
    status_filter: str = "",
    payment_method: str = "",
    date_from: str = "",
    date_to: str = "",
    sort_order: str = "desc",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _filtered_bills_query(
        db,
        q=q,
        status_filter=status_filter,
        payment_method=payment_method,
        date_from=date_from,
        date_to=date_to,
        sort_order=sort_order,
    ).all()


@router.get("/bills/export")
def export_bills_csv(
    q: str = "",
    status_filter: str = "",
    payment_method: str = "",
    date_from: str = "",
    date_to: str = "",
    sort_order: str = "desc",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    bills = _filtered_bills_query(
        db,
        q=q,
        status_filter=status_filter,
        payment_method=payment_method,
        date_from=date_from,
        date_to=date_to,
        sort_order=sort_order,
    ).all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Bill Number",
        "Customer Name",
        "Contact",
        "Gender",
        "Age",
        "Order Date",
        "Delivery Date",
        "Combos",
        "Subtotal",
        "Discount",
        "Tax (%)",
        "Total Payable",
        "Advance Paid",
        "Balance Payable",
        "Payment Mode",
        "Status",
        "Notes",
    ])
    for b in bills:
        combos_desc = "; ".join(
            f"x{it.quantity} "
            + " + ".join(
                p for p in [
                    f"Lens:{it.lens_company or it.lens_model_no}" if (it.lens_company or it.lens_model_no) else "",
                    f"Frame:{it.frame_name or it.frame_model_no}" if (it.frame_name or it.frame_model_no) else "",
                ] if p
            )
            for it in b.items
        )
        writer.writerow([
            b.bill_number,
            b.customer_name,
            b.customer_contact,
            b.customer_gender,
            b.customer_age,
            b.order_date.isoformat() if b.order_date else "",
            b.delivery_date.isoformat() if b.delivery_date else "",
            combos_desc,
            f"{b.subtotal:.2f}",
            f"{b.discount:.2f}",
            f"{b.tax_rate:.2f}",
            f"{b.total_payable:.2f}",
            f"{b.advance_amount:.2f}",
            f"{b.balance_payable:.2f}",
            b.payment_method,
            b.status,
            b.notes,
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=monalisa_billing_history.csv"},
    )


@router.post("/bills", response_model=BillOut, status_code=status.HTTP_201_CREATED)
def create_bill(payload: BillCreate, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    subtotal, discount_val, total_payable, advance_val, balance_payable, prepared_items = calculate_totals(
        payload.items,
        discount=payload.discount,
        tax_rate=payload.tax_rate,
        advance_amount=payload.advance_amount,
        discount_type=payload.discount_type,
        frame_discount=payload.frame_discount,
        frame_discount_type=payload.frame_discount_type,
        lens_discount=payload.lens_discount,
        lens_discount_type=payload.lens_discount_type,
    )
    f_disc_amt, l_disc_amt = calculate_discount_breakdown(
        payload.items,
        frame_discount=payload.frame_discount,
        frame_discount_type=payload.frame_discount_type,
        lens_discount=payload.lens_discount,
        lens_discount_type=payload.lens_discount_type,
    )
    bill_status = "Paid" if balance_payable <= 0 else ("Partial" if advance_val > 0 else "Pending")
    bill_number = generate_bill_number(db)

    bill = Bill(
        bill_number=bill_number,
        admin_id=user.id,
        customer_name=payload.customer_name.strip(),
        customer_contact=payload.customer_contact.strip(),
        customer_gender=payload.customer_gender.strip(),
        customer_age=payload.customer_age,
        order_date=payload.order_date,
        delivery_date=payload.delivery_date,
        subtotal=subtotal,
        discount=discount_val,
        frame_discount_value=round(float(payload.frame_discount or 0.0), 2),
        frame_discount_type=payload.frame_discount_type,
        frame_discount_amount=f_disc_amt,
        lens_discount_value=round(float(payload.lens_discount or 0.0), 2),
        lens_discount_type=payload.lens_discount_type,
        lens_discount_amount=l_disc_amt,
        tax_rate=round(payload.tax_rate, 2),
        total_payable=total_payable,
        advance_amount=advance_val,
        balance_payable=balance_payable,
        payment_method=payload.payment_method.strip() or "Cash",
        status=bill_status,
        notes=payload.notes.strip(),
    )
    low_stock_alerts = []
    for row in prepared_items:
        bill.items.append(BillItem(**row))
        qty = int(row.get("quantity", 1) or 1)
        for model_code in (row.get("lens_model_no"), row.get("frame_model_no")):
            updated_inv = adjust_inventory_stock(db, model_code, -qty)
            if updated_inv and updated_inv.stock_qty <= updated_inv.low_stock_threshold:
                low_stock_alerts.append(f"{updated_inv.model_no} (left: {updated_inv.stock_qty})")

    db.add(bill)
    for _attempt in range(5):
        try:
            db.commit()
            break
        except IntegrityError:
            db.rollback()
            bill.bill_number = generate_bill_number(db)
            db.add(bill)
    else:
        raise HTTPException(status_code=409, detail="Could not generate unique bill number. Please retry.")
    db.refresh(bill)

    ip = request.client.host if request.client else ""
    extra = f" | Low Stock Alert: {', '.join(low_stock_alerts)}" if low_stock_alerts else ""
    log_history(
        db,
        "BILL",
        "Created Optical Bill",
        f"{bill.bill_number} for {bill.customer_name} ({len(bill.items)} combo(s)) | Total: {settings.CURRENCY_SYMBOL}{bill.total_payable:.2f}, Advance: {settings.CURRENCY_SYMBOL}{bill.advance_amount:.2f}, Payable: {settings.CURRENCY_SYMBOL}{bill.balance_payable:.2f}{extra}",
        admin_id=user.id,
        bill_number=bill.bill_number,
        ip_address=ip,
    )
    return bill


@router.patch("/bills/{bill_id}", response_model=BillOut)
def update_bill(bill_id: int, payload: BillUpdate, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    bill = db.query(Bill).options(joinedload(Bill.items)).filter(Bill.id == bill_id).first()
    if not bill:
        raise HTTPException(status_code=404, detail="Bill not found.")

    if payload.customer_name is not None:
        bill.customer_name = payload.customer_name.strip()
    if payload.customer_contact is not None:
        bill.customer_contact = payload.customer_contact.strip()
    if payload.customer_gender is not None:
        bill.customer_gender = payload.customer_gender.strip()
    if payload.customer_age is not None:
        bill.customer_age = payload.customer_age
    if payload.order_date is not None:
        bill.order_date = payload.order_date
    if payload.delivery_date is not None:
        bill.delivery_date = payload.delivery_date
    if payload.payment_method is not None:
        bill.payment_method = payload.payment_method.strip()
    if payload.notes is not None:
        bill.notes = payload.notes.strip()

    discount = payload.discount if payload.discount is not None else bill.discount
    discount_type = payload.discount_type if payload.discount is not None else "amount"
    frame_disc = payload.frame_discount if payload.frame_discount is not None else bill.frame_discount_value
    frame_disc_type = payload.frame_discount_type if payload.frame_discount_type is not None else bill.frame_discount_type
    lens_disc = payload.lens_discount if payload.lens_discount is not None else bill.lens_discount_value
    lens_disc_type = payload.lens_discount_type if payload.lens_discount_type is not None else bill.lens_discount_type
    tax_rate = payload.tax_rate if payload.tax_rate is not None else bill.tax_rate
    advance_amount = payload.advance_amount if payload.advance_amount is not None else bill.advance_amount

    items_source = payload.items if payload.items is not None else bill.items
    subtotal, discount_val, total_payable, advance_val, balance_payable, prepared_items = calculate_totals(
        items_source,
        discount=discount,
        tax_rate=tax_rate,
        advance_amount=advance_amount,
        discount_type=discount_type,
        frame_discount=frame_disc,
        frame_discount_type=frame_disc_type,
        lens_discount=lens_disc,
        lens_discount_type=lens_disc_type,
    )
    f_disc_amt, l_disc_amt = calculate_discount_breakdown(
        items_source,
        frame_discount=frame_disc,
        frame_discount_type=frame_disc_type,
        lens_discount=lens_disc,
        lens_discount_type=lens_disc_type,
    )

    if payload.items is not None:
        bill.items.clear()
        for row in prepared_items:
            bill.items.append(BillItem(**row))

    bill.subtotal = subtotal
    bill.discount = discount_val
    bill.frame_discount_value = round(float(frame_disc or 0.0), 2)
    bill.frame_discount_type = frame_disc_type
    bill.frame_discount_amount = f_disc_amt
    bill.lens_discount_value = round(float(lens_disc or 0.0), 2)
    bill.lens_discount_type = lens_disc_type
    bill.lens_discount_amount = l_disc_amt
    bill.tax_rate = round(tax_rate, 2)
    bill.total_payable = total_payable
    bill.advance_amount = advance_val
    bill.balance_payable = balance_payable

    if payload.status is not None:
        bill.status = payload.status
    else:
        bill.status = "Paid" if balance_payable <= 0 else ("Partial" if advance_val > 0 else "Pending")

    db.commit()
    db.refresh(bill)

    ip = request.client.host if request.client else ""
    log_history(
        db,
        "PAYMENT",
        "Updated Optical Bill",
        f"{bill.bill_number} updated | Status: {bill.status}, Advance: {settings.CURRENCY_SYMBOL}{bill.advance_amount:.2f}, Payable: {settings.CURRENCY_SYMBOL}{bill.balance_payable:.2f}",
        admin_id=user.id,
        bill_number=bill.bill_number,
        ip_address=ip,
    )
    return bill


@router.delete("/bills/{bill_id}")
def delete_bill(bill_id: int, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    bill = db.query(Bill).options(joinedload(Bill.items)).filter(Bill.id == bill_id).first()
    if not bill:
        raise HTTPException(status_code=404, detail="Bill not found.")
    bill_num = bill.bill_number
    for item in bill.items:
        qty = int(item.quantity or 1)
        adjust_inventory_stock(db, item.lens_model_no, qty)
        adjust_inventory_stock(db, item.frame_model_no, qty)
    db.delete(bill)
    db.commit()
    ip = request.client.host if request.client else ""
    log_history(db, "BILL", "Deleted Optical Bill", f"Deleted {bill_num} (inventory restored if linked)", admin_id=user.id, bill_number=bill_num, ip_address=ip)
    return {"message": "Bill deleted"}


@router.get("/inventory")
def list_inventory(
    q: str = "",
    category: str = "",
    low_stock_only: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    all_items = db.query(InventoryItem).order_by(InventoryItem.id.desc()).all()
    total_items = len(all_items)
    total_units = sum(int(i.stock_qty or 0) for i in all_items)
    low_stock_count = sum(1 for i in all_items if i.stock_qty <= i.low_stock_threshold)
    out_of_stock_count = sum(1 for i in all_items if i.stock_qty <= 0)

    filtered = all_items
    if q.strip():
        needle = q.strip().lower()
        filtered = [
            i for i in filtered
            if needle in i.model_no.lower()
            or needle in i.item_name.lower()
            or needle in (i.brand or "").lower()
        ]
    if category.strip():
        filtered = [i for i in filtered if i.category == category.strip()]
    if low_stock_only:
        filtered = [i for i in filtered if i.stock_qty <= i.low_stock_threshold]

    return {
        "summary": {
            "total_items": total_items,
            "total_units": total_units,
            "low_stock_count": low_stock_count,
            "out_of_stock_count": out_of_stock_count,
        },
        "items": [InventoryItemOut.model_validate(i).model_dump(mode="json") for i in filtered],
    }


@router.post("/inventory", response_model=InventoryItemOut, status_code=status.HTTP_201_CREATED)
def create_inventory_item(
    payload: InventoryItemCreate,
    request: Request,
    admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    model_no = payload.model_no.strip().upper()
    existing = db.query(InventoryItem).filter(func.lower(InventoryItem.model_no) == model_no.lower()).first()
    if existing:
        added_qty = int(payload.stock_qty)
        existing.stock_qty = int(existing.stock_qty or 0) + added_qty
        if payload.unit_price and payload.unit_price > 0:
            existing.unit_price = round(float(payload.unit_price), 2)
        if payload.low_stock_threshold is not None:
            existing.low_stock_threshold = int(payload.low_stock_threshold)
        if payload.brand.strip():
            existing.brand = payload.brand.strip()
        if payload.description.strip():
            existing.description = payload.description.strip()
        db.commit()
        db.refresh(existing)
        ip = request.client.host if request.client else ""
        log_history(
            db,
            "INVENTORY",
            "Restocked Inventory Item",
            f"{existing.model_no} — added +{added_qty} unit(s), new Qty: {existing.stock_qty}",
            admin_id=admin.id,
            ip_address=ip,
        )
        return existing

    item = InventoryItem(
        model_no=model_no,
        item_name=payload.item_name.strip(),
        category=payload.category,
        brand=payload.brand.strip(),
        description=payload.description.strip(),
        unit_price=round(float(payload.unit_price), 2),
        stock_qty=int(payload.stock_qty),
        low_stock_threshold=int(payload.low_stock_threshold),
    )
    db.add(item)
    db.commit()
    db.refresh(item)

    ip = request.client.host if request.client else ""
    log_history(
        db,
        "INVENTORY",
        "Registered Inventory Item",
        f"{item.model_no} — {item.item_name} ({item.category}) | Qty: {item.stock_qty}, Alert <= {item.low_stock_threshold}",
        admin_id=admin.id,
        ip_address=ip,
    )
    return item


@router.patch("/inventory/{item_id}", response_model=InventoryItemOut)
def update_inventory_item(
    item_id: int,
    payload: InventoryItemUpdate,
    request: Request,
    admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    item = db.query(InventoryItem).filter(InventoryItem.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Inventory item not found.")

    if payload.model_no is not None:
        new_model = payload.model_no.strip().upper()
        clash = (
            db.query(InventoryItem)
            .filter(func.lower(InventoryItem.model_no) == new_model.lower(), InventoryItem.id != item_id)
            .first()
        )
        if clash:
            raise HTTPException(status_code=400, detail=f"Model No. '{new_model}' already exists.")
        item.model_no = new_model
    if payload.item_name is not None:
        item.item_name = payload.item_name.strip()
    if payload.category is not None:
        item.category = payload.category
    if payload.brand is not None:
        item.brand = payload.brand.strip()
    if payload.description is not None:
        item.description = payload.description.strip()
    if payload.unit_price is not None:
        item.unit_price = round(float(payload.unit_price), 2)
    if payload.stock_qty is not None:
        item.stock_qty = int(payload.stock_qty)
    if payload.low_stock_threshold is not None:
        item.low_stock_threshold = int(payload.low_stock_threshold)

    db.commit()
    db.refresh(item)

    ip = request.client.host if request.client else ""
    log_history(
        db,
        "INVENTORY",
        "Updated Inventory Stock",
        f"{item.model_no} ({item.item_name}) | Qty: {item.stock_qty}, Alert <= {item.low_stock_threshold}",
        admin_id=admin.id,
        ip_address=ip,
    )
    return item


@router.delete("/inventory/{item_id}")
def delete_inventory_item(
    item_id: int,
    request: Request,
    admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    item = db.query(InventoryItem).filter(InventoryItem.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Inventory item not found.")
    model_no = item.model_no
    name = item.item_name
    db.delete(item)
    db.commit()

    ip = request.client.host if request.client else ""
    log_history(db, "INVENTORY", "Deleted Inventory Item", f"Removed {model_no} ({name})", admin_id=admin.id, ip_address=ip)
    return {"message": "Inventory item deleted"}


@router.get("/history")
def get_history(limit: int = 100, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(BillingHistory).order_by(BillingHistory.id.desc()).limit(min(limit, 300)).all()
    return [
        {
            "id": r.id,
            "bill_number": r.bill_number,
            "category": r.category,
            "action": r.action,
            "details": r.details,
            "ip_address": r.ip_address,
            "created_at": _to_ist_str(r.created_at),
        }
        for r in rows
    ]
