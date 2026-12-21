from datetime import datetime, date
from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import relationship
from app.database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    full_name = Column(String(120), nullable=False)
    email = Column(String(160), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(20), default="user", nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    bills = relationship("Bill", back_populates="created_by")


class InventoryItem(Base):
    __tablename__ = "inventory_items"

    id = Column(Integer, primary_key=True, index=True)
    model_no = Column(String(80), unique=True, index=True, nullable=False)
    item_name = Column(String(140), nullable=False)
    category = Column(String(40), default="Frame", nullable=False)  # Frame | Lens | Sunglasses | Accessory
    brand = Column(String(100), default="", nullable=False)
    description = Column(String(255), default="", nullable=False)
    unit_price = Column(Float, default=0.0, nullable=False)
    stock_qty = Column(Integer, default=0, nullable=False)
    low_stock_threshold = Column(Integer, default=5, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class Bill(Base):
    __tablename__ = "bills"

    id = Column(Integer, primary_key=True, index=True)
    bill_number = Column(String(40), unique=True, index=True, nullable=False)
    admin_id = Column(Integer, ForeignKey("users.id"), nullable=False)

    # Customer details
    customer_name = Column(String(140), nullable=False)
    customer_contact = Column(String(40), nullable=False)
    customer_gender = Column(String(20), nullable=False)
    customer_age = Column(Integer, nullable=False)

    # Order & delivery dates
    order_date = Column(Date, default=date.today, nullable=False)
    delivery_date = Column(Date, nullable=False)

    # Totals & payment
    subtotal = Column(Float, default=0.0, nullable=False)
    discount = Column(Float, default=0.0, nullable=False)
    frame_discount_value = Column(Float, default=0.0, nullable=False)
    frame_discount_type = Column(String(16), default="percent", nullable=False)
    frame_discount_amount = Column(Float, default=0.0, nullable=False)
    lens_discount_value = Column(Float, default=0.0, nullable=False)
    lens_discount_type = Column(String(16), default="percent", nullable=False)
    lens_discount_amount = Column(Float, default=0.0, nullable=False)
    tax_rate = Column(Float, default=0.0, nullable=False)
    total_payable = Column(Float, default=0.0, nullable=False)
    advance_amount = Column(Float, default=0.0, nullable=False)
    balance_payable = Column(Float, default=0.0, nullable=False)

    payment_method = Column(String(40), default="Cash", nullable=False)
    status = Column(String(30), default="Pending", nullable=False)
    notes = Column(Text, default="", nullable=False)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    created_by = relationship("User", back_populates="bills")
    items = relationship(
        "BillItem",
        back_populates="bill",
        cascade="all, delete-orphan",
        order_by="BillItem.id",
    )


class BillItem(Base):
    __tablename__ = "bill_items"

    id = Column(Integer, primary_key=True, index=True)
    bill_id = Column(Integer, ForeignKey("bills.id", ondelete="CASCADE"), nullable=False)
    quantity = Column(Integer, default=1, nullable=False)

    # Optional Lens Section
    lens_model_no = Column(String(80), nullable=True)
    lens_company = Column(String(120), nullable=True)
    lens_description = Column(String(255), nullable=True)
    lens_power_re = Column(String(80), nullable=True)
    lens_power_le = Column(String(80), nullable=True)
    lens_price = Column(Float, default=0.0, nullable=False)

    # Optional Frame Section
    frame_model_no = Column(String(80), nullable=True)
    frame_name = Column(String(120), nullable=True)
    frame_description = Column(String(255), nullable=True)
    frame_price = Column(Float, default=0.0, nullable=False)

    line_total = Column(Float, default=0.0, nullable=False)

    bill = relationship("Bill", back_populates="items")


class BillingHistory(Base):
    __tablename__ = "billing_history"

    id = Column(Integer, primary_key=True, index=True)
    admin_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    bill_number = Column(String(40), nullable=True)
    category = Column(String(30), nullable=False)  # AUTH | BILL | PAYMENT | INVENTORY
    action = Column(String(120), nullable=False)
    details = Column(Text, default="", nullable=False)
    ip_address = Column(String(64), default="", nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
