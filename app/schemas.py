from datetime import date, datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, Field, computed_field, model_validator


class RegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=3, max_length=160)
    password: str = Field(..., min_length=6, max_length=128)
    invite_code: str = Field(default="", max_length=64)


class ProfileUpdateRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=6, max_length=128)


class UserStatusUpdateRequest(BaseModel):
    is_active: bool


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=160)
    password: str = Field(..., min_length=1, max_length=128)


class InventoryItemCreate(BaseModel):
    model_no: str = Field(..., min_length=1, max_length=80)
    item_name: str = Field(..., min_length=1, max_length=140)
    category: Literal["Frame", "Lens", "Sunglasses", "Accessory"] = "Frame"
    brand: str = Field(default="", max_length=100)
    description: str = Field(default="", max_length=255)
    unit_price: float = Field(default=0.0, ge=0.0)
    stock_qty: int = Field(default=0, ge=0, le=999999)
    low_stock_threshold: int = Field(default=5, ge=0, le=99999)


class InventoryItemUpdate(BaseModel):
    model_no: Optional[str] = Field(default=None, min_length=1, max_length=80)
    item_name: Optional[str] = Field(default=None, min_length=1, max_length=140)
    category: Optional[Literal["Frame", "Lens", "Sunglasses", "Accessory"]] = None
    brand: Optional[str] = Field(default=None, max_length=100)
    description: Optional[str] = Field(default=None, max_length=255)
    unit_price: Optional[float] = Field(default=None, ge=0.0)
    stock_qty: Optional[int] = Field(default=None, ge=0, le=999999)
    low_stock_threshold: Optional[int] = Field(default=None, ge=0, le=99999)


class InventoryItemOut(BaseModel):
    id: int
    model_no: str
    item_name: str
    category: str
    brand: str
    description: str
    unit_price: float
    stock_qty: int
    low_stock_threshold: int
    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def is_low_stock(self) -> bool:
        return self.stock_qty <= self.low_stock_threshold

    model_config = {"from_attributes": True}


class BillItemIn(BaseModel):
    quantity: int = Field(default=1, ge=1, le=999)

    # Optional Lens section
    lens_model_no: Optional[str] = Field(default=None, max_length=80)
    lens_company: Optional[str] = Field(default=None, max_length=120)
    lens_description: Optional[str] = Field(default=None, max_length=255)
    lens_power_re: Optional[str] = Field(default=None, max_length=80)
    lens_power_le: Optional[str] = Field(default=None, max_length=80)
    lens_price: float = Field(default=0.0, ge=0.0)

    # Optional Frame section
    frame_model_no: Optional[str] = Field(default=None, max_length=80)
    frame_name: Optional[str] = Field(default=None, max_length=120)
    frame_description: Optional[str] = Field(default=None, max_length=255)
    frame_price: float = Field(default=0.0, ge=0.0)

    @model_validator(mode="after")
    def validate_at_least_one_section(self):
        has_lens = any([
            (self.lens_model_no or "").strip(),
            (self.lens_company or "").strip(),
            (self.lens_description or "").strip(),
            (self.lens_power_re or "").strip(),
            (self.lens_power_le or "").strip(),
            (self.lens_price or 0) > 0,
        ])
        has_frame = any([
            (self.frame_model_no or "").strip(),
            (self.frame_name or "").strip(),
            (self.frame_description or "").strip(),
            (self.frame_price or 0) > 0,
        ])
        if not has_lens and not has_frame:
            raise ValueError("Each item must include at least a Lens or a Frame.")
        return self


class BillCreate(BaseModel):
    customer_name: str = Field(..., min_length=1, max_length=140)
    customer_contact: str = Field(..., min_length=4, max_length=40)
    customer_gender: str = Field(..., min_length=1, max_length=20)
    customer_age: int = Field(..., ge=0, le=130)
    order_date: date
    delivery_date: date
    discount: float = Field(default=0.0, ge=0.0)
    discount_type: Literal["percent", "amount"] = "percent"
    frame_discount: float = Field(default=0.0, ge=0.0)
    frame_discount_type: Literal["percent", "amount"] = "percent"
    lens_discount: float = Field(default=0.0, ge=0.0)
    lens_discount_type: Literal["percent", "amount"] = "percent"
    tax_rate: float = Field(default=0.0, ge=0.0, le=100.0)
    advance_amount: float = Field(default=0.0, ge=0.0)
    payment_method: str = Field(default="Cash", max_length=40)
    notes: str = Field(default="", max_length=500)
    items: List[BillItemIn] = Field(..., min_length=1)


class BillUpdate(BaseModel):
    customer_name: Optional[str] = Field(default=None, min_length=1, max_length=140)
    customer_contact: Optional[str] = Field(default=None, min_length=4, max_length=40)
    customer_gender: Optional[str] = Field(default=None, min_length=1, max_length=20)
    customer_age: Optional[int] = Field(default=None, ge=0, le=130)
    order_date: Optional[date] = None
    delivery_date: Optional[date] = None
    discount: Optional[float] = Field(default=None, ge=0.0)
    discount_type: Optional[Literal["percent", "amount"]] = "percent"
    frame_discount: Optional[float] = Field(default=None, ge=0.0)
    frame_discount_type: Optional[Literal["percent", "amount"]] = None
    lens_discount: Optional[float] = Field(default=None, ge=0.0)
    lens_discount_type: Optional[Literal["percent", "amount"]] = None
    tax_rate: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    advance_amount: Optional[float] = Field(default=None, ge=0.0)
    payment_method: Optional[str] = Field(default=None, max_length=40)
    status: Optional[str] = Field(default=None, max_length=30)
    notes: Optional[str] = Field(default=None, max_length=500)
    items: Optional[List[BillItemIn]] = None


class BillItemOut(BaseModel):
    id: int
    quantity: int
    lens_model_no: Optional[str]
    lens_company: Optional[str]
    lens_description: Optional[str]
    lens_power_re: Optional[str]
    lens_power_le: Optional[str]
    lens_price: float
    frame_model_no: Optional[str]
    frame_name: Optional[str]
    frame_description: Optional[str]
    frame_price: float
    line_total: float

    model_config = {"from_attributes": True}


class BillOut(BaseModel):
    id: int
    bill_number: str
    customer_name: str
    customer_contact: str
    customer_gender: str
    customer_age: int
    order_date: date
    delivery_date: date
    subtotal: float
    discount: float
    frame_discount_value: float = 0.0
    frame_discount_type: str = "percent"
    frame_discount_amount: float = 0.0
    lens_discount_value: float = 0.0
    lens_discount_type: str = "percent"
    lens_discount_amount: float = 0.0
    tax_rate: float
    total_payable: float
    advance_amount: float
    balance_payable: float
    payment_method: str
    status: str
    notes: str
    created_at: datetime
    items: List[BillItemOut]

    model_config = {"from_attributes": True}