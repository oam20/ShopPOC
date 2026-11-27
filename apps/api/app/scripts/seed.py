"""Idempotent demo seed script (`python -m app.scripts.seed`)."""

import contextlib
from decimal import Decimal
from typing import Any, TypedDict

from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_session_factory
from app.core.logging import configure_logging, get_logger
from app.core.redis import get_redis_client
from app.core.security import hash_password
from app.modules.auth.models import User
from app.modules.catalog.models import Category, Product, ProductImage, ProductVariant
from app.modules.catalog.service import CATEGORIES_CACHE_KEY
from app.modules.inventory.models import Inventory

logger = get_logger(__name__)

DEMO_USERS = [
    ("admin@shoppoc.dev", "admin12345", "Store Admin", "admin"),
    ("customer@shoppoc.dev", "customer12345", "Demo Customer", "customer"),
    ("alice@shoppoc.dev", "alice12345", "Alice Buyer", "customer"),
]

CATEGORIES_SPEC: list[tuple[str, str, str | None, int, str]] = [
    ("apparel", "Apparel", None, 1, "Everyday essentials crafted for comfort"),
    ("t-shirts", "T-Shirts", "apparel", 1, "Combed organic cotton tees"),
    ("hoodies", "Hoodies", "apparel", 2, "Heavyweight fleece pullovers"),
    ("electronics", "Electronics", None, 2, "Audio gear and desk peripherals"),
    ("audio", "Audio", "electronics", 1, "Wireless headphones and studio sound"),
    ("peripherals", "Peripherals", "electronics", 2, "Mechanical keyboards and accessories"),
    ("home-desk", "Home & Desk", None, 3, "Minimalist workspace lighting and drinkware"),
    ("lighting", "Lighting", "home-desk", 1, "Warm LED task lamps"),
    ("drinkware", "Drinkware", "home-desk", 2, "Insulated flasks and mugs"),
]

class VariantSeed(TypedDict):
    sku: str
    name: str
    options: dict[str, str]
    price_cents: int
    compare_at_price_cents: int | None
    weight_grams: int
    on_hand: int


class ProductSeed(TypedDict):
    slug: str
    name: str
    category_slug: str
    brand: str
    description: str
    attributes: dict[str, Any]
    avg_rating: Decimal
    review_count: int
    image: str
    variants: list[VariantSeed]


PRODUCTS_SPEC: list[ProductSeed] = [
    {
        "slug": "classic-cotton-tee",
        "name": "Classic Organic Cotton Tee",
        "category_slug": "t-shirts",
        "brand": "Northloom",
        "description": (
            "Breathable 220 GSM combed organic cotton t-shirt with a relaxed everyday cut "
            "and pre-shrunk collar."
        ),
        "attributes": {"material": "100% Organic Cotton", "gsm": 220, "fit": "Regular"},
        "avg_rating": Decimal("4.75"),
        "review_count": 38,
        "image": "/products/tee.svg",
        "variants": [
            {
                "sku": "NL-TEE-BLU-M",
                "name": "Ocean Blue / M",
                "options": {"color": "Ocean Blue", "size": "M"},
                "price_cents": 129900,
                "compare_at_price_cents": 159900,
                "weight_grams": 240,
                "on_hand": 25,
            },
            {
                "sku": "NL-TEE-BLU-L",
                "name": "Ocean Blue / L",
                "options": {"color": "Ocean Blue", "size": "L"},
                "price_cents": 129900,
                "compare_at_price_cents": 159900,
                "weight_grams": 260,
                "on_hand": 3,
            },
            {
                "sku": "NL-TEE-BLK-M",
                "name": "Charcoal / M",
                "options": {"color": "Charcoal", "size": "M"},
                "price_cents": 134900,
                "compare_at_price_cents": None,
                "weight_grams": 240,
                "on_hand": 0,
            },
        ],
    },
    {
        "slug": "essential-pocket-tee",
        "name": "Heavyweight Pocket Tee",
        "category_slug": "t-shirts",
        "brand": "Northloom",
        "description": "Structured 260 GSM jersey tee with reinforced chest pocket.",
        "attributes": {"material": "Heavyweight Jersey", "gsm": 260, "fit": "Boxy"},
        "avg_rating": Decimal("4.50"),
        "review_count": 19,
        "image": "/products/tee.svg",
        "variants": [
            {
                "sku": "NL-PKT-S",
                "name": "Cobalt / S",
                "options": {"color": "Cobalt", "size": "S"},
                "price_cents": 149900,
                "compare_at_price_cents": None,
                "weight_grams": 280,
                "on_hand": 14,
            },
            {
                "sku": "NL-PKT-M",
                "name": "Cobalt / M",
                "options": {"color": "Cobalt", "size": "M"},
                "price_cents": 149900,
                "compare_at_price_cents": None,
                "weight_grams": 290,
                "on_hand": 1,
            },
        ],
    },
    {
        "slug": "fleece-studio-hoodie",
        "name": "Studio Heavyweight Hoodie",
        "category_slug": "hoodies",
        "brand": "Northloom",
        "description": (
            "420 GSM French terry hoodie with double-lined hood, brushed interior, "
            "and ribbed cuffs built for cool mornings."
        ),
        "attributes": {"material": "85% Cotton / 15% Recycled Poly", "gsm": 420},
        "avg_rating": Decimal("4.90"),
        "review_count": 52,
        "image": "/products/hoodie.svg",
        "variants": [
            {
                "sku": "NL-HD-SLT-M",
                "name": "Slate / M",
                "options": {"color": "Slate", "size": "M"},
                "price_cents": 329900,
                "compare_at_price_cents": 399900,
                "weight_grams": 680,
                "on_hand": 18,
            },
            {
                "sku": "NL-HD-SLT-L",
                "name": "Slate / L",
                "options": {"color": "Slate", "size": "L"},
                "price_cents": 329900,
                "compare_at_price_cents": 399900,
                "weight_grams": 710,
                "on_hand": 1,
            },
        ],
    },
    {
        "slug": "anc-wireless-headphones",
        "name": "Pulse ANC Wireless Headphones",
        "category_slug": "audio",
        "brand": "Kinetix Sound",
        "description": (
            "Hybrid active noise cancellation, 45-hour battery life, multipoint Bluetooth 5.3, "
            "and USB-C fast charging."
        ),
        "attributes": {"battery_hours": 45, "bluetooth": "5.3", "anc": "Hybrid"},
        "avg_rating": Decimal("4.65"),
        "review_count": 64,
        "image": "/products/headphones.svg",
        "variants": [
            {
                "sku": "KX-ANC-VLT",
                "name": "Midnight Violet",
                "options": {"color": "Midnight Violet"},
                "price_cents": 899900,
                "compare_at_price_cents": 1099900,
                "weight_grams": 265,
                "on_hand": 12,
            },
            {
                "sku": "KX-ANC-OBS",
                "name": "Obsidian Black",
                "options": {"color": "Obsidian Black"},
                "price_cents": 899900,
                "compare_at_price_cents": 1099900,
                "weight_grams": 265,
                "on_hand": 1,
            },
        ],
    },
    {
        "slug": "tactile-75-keyboard",
        "name": "KeyCraft 75% Mechanical Keyboard",
        "category_slug": "peripherals",
        "brand": "KeyCraft",
        "description": (
            "Gasket-mounted 75% aluminum mechanical keyboard with hot-swappable tactile switches "
            "and PBT double-shot keycaps."
        ),
        "attributes": {"layout": "75%", "hotswap": True, "connectivity": "USB-C / 2.4GHz / BT"},
        "avg_rating": Decimal("4.85"),
        "review_count": 41,
        "image": "/products/keyboard.svg",
        "variants": [
            {
                "sku": "KC-75-TAC",
                "name": "Forest / Tactile Brown",
                "options": {"theme": "Forest", "switch": "Tactile Brown"},
                "price_cents": 749900,
                "compare_at_price_cents": 849900,
                "weight_grams": 980,
                "on_hand": 9,
            },
            {
                "sku": "KC-75-LIN",
                "name": "Forest / Linear Red",
                "options": {"theme": "Forest", "switch": "Linear Red"},
                "price_cents": 749900,
                "compare_at_price_cents": 849900,
                "weight_grams": 980,
                "on_hand": 4,
            },
        ],
    },
    {
        "slug": "architect-led-desk-lamp",
        "name": "Solis Architect LED Desk Lamp",
        "category_slug": "lighting",
        "brand": "Atelier Home",
        "description": (
            "Stepless warm-to-daylight dimming (2700K-5500K) with CRI 95+ color accuracy "
            "and weighted aluminum base."
        ),
        "attributes": {"cri": "95+", "color_temp": "2700K-5500K", "power": "12W USB-C"},
        "avg_rating": Decimal("4.60"),
        "review_count": 23,
        "image": "/products/desk-lamp.svg",
        "variants": [
            {
                "sku": "AH-LAMP-BRZ",
                "name": "Warm Bronze",
                "options": {"finish": "Warm Bronze"},
                "price_cents": 379900,
                "compare_at_price_cents": 449900,
                "weight_grams": 1150,
                "on_hand": 16,
            }
        ],
    },
    {
        "slug": "insulated-steel-flask",
        "name": "Glacier Vacuum Insulated Flask",
        "category_slug": "drinkware",
        "brand": "Atelier Home",
        "description": (
            "Double-wall 18/8 stainless steel flask keeping drinks cold 24 hours or hot 12 hours, "
            "with leak-proof cap."
        ),
        "attributes": {"capacity_ml": 750, "material": "18/8 Stainless Steel"},
        "avg_rating": Decimal("4.45"),
        "review_count": 29,
        "image": "/products/bottle.svg",
        "variants": [
            {
                "sku": "AH-FLK-500",
                "name": "500 ml / Glacier Cyan",
                "options": {"capacity": "500 ml", "color": "Glacier Cyan"},
                "price_cents": 119900,
                "compare_at_price_cents": None,
                "weight_grams": 310,
                "on_hand": 30,
            },
            {
                "sku": "AH-FLK-750",
                "name": "750 ml / Glacier Cyan",
                "options": {"capacity": "750 ml", "color": "Glacier Cyan"},
                "price_cents": 149900,
                "compare_at_price_cents": 179900,
                "weight_grams": 380,
                "on_hand": 2,
            },
        ],
    },
    {
        "slug": "usb-c-studio-dac",
        "name": "Clarity USB-C Pocket DAC",
        "category_slug": "audio",
        "brand": "Kinetix Sound",
        "description": (
            "Compact lossless 32-bit/384kHz USB-C to 3.5mm headphone amplifier crafted from "
            "CNC-machined aluminum."
        ),
        "attributes": {"dac_chip": "CS43131", "output": "3.5mm SE"},
        "avg_rating": Decimal("4.80"),
        "review_count": 15,
        "image": "/products/headphones.svg",
        "variants": [
            {
                "sku": "KX-DAC-SLV",
                "name": "Silver Aluminum",
                "options": {"finish": "Silver"},
                "price_cents": 249900,
                "compare_at_price_cents": None,
                "weight_grams": 32,
                "on_hand": 10,
            }
        ],
    },
]


def _seed_users(db: Session) -> None:
    for email, password, full_name, role in DEMO_USERS:
        existing = db.scalar(select(User).where(User.email == email))
        if existing is None:
            db.add(
                User(
                    email=email,
                    password_hash=hash_password(password),
                    full_name=full_name,
                    role=role,
                )
            )
    db.flush()


def _seed_categories(db: Session) -> dict[str, Category]:
    by_slug: dict[str, Category] = {}
    for slug, name, parent_slug, sort_order, description in CATEGORIES_SPEC:
        existing = db.scalar(select(Category).where(Category.slug == slug))
        parent_id = by_slug[parent_slug].id if parent_slug else None
        if existing is None:
            cat = Category(
                parent_id=parent_id,
                name=name,
                slug=slug,
                sort_order=sort_order,
                description=description,
            )
            db.add(cat)
            db.flush()
            by_slug[slug] = cat
        else:
            existing.parent_id = parent_id
            existing.name = name
            existing.sort_order = sort_order
            existing.description = description
            by_slug[slug] = existing
    return by_slug


def _seed_products(db: Session, categories: dict[str, Category]) -> None:
    for spec in PRODUCTS_SPEC:
        slug = spec["slug"]
        category = categories[spec["category_slug"]]
        product = db.scalar(select(Product).where(Product.slug == slug))
        if product is None:
            product = Product(
                category_id=category.id,
                name=spec["name"],
                slug=slug,
                brand=spec["brand"],
                description=spec["description"],
                attributes=spec["attributes"],
                avg_rating=spec["avg_rating"],
                review_count=spec["review_count"],
            )
            db.add(product)
            db.flush()

        # Primary image
        existing_img = db.scalar(
            select(ProductImage).where(
                ProductImage.product_id == product.id,
                ProductImage.is_primary.is_(True),
            )
        )
        if existing_img is None:
            db.add(
                ProductImage(
                    product_id=product.id,
                    storage_key=spec["image"],
                    alt_text=spec["name"],
                    sort_order=0,
                    is_primary=True,
                )
            )

        # Variants + inventory
        for v_spec in spec["variants"]:
            sku = v_spec["sku"]
            variant = db.scalar(select(ProductVariant).where(ProductVariant.sku == sku))
            if variant is None:
                variant = ProductVariant(
                    product_id=product.id,
                    sku=sku,
                    name=v_spec["name"],
                    options=v_spec["options"],
                    price_cents=v_spec["price_cents"],
                    compare_at_price_cents=v_spec["compare_at_price_cents"],
                    currency="INR",
                    weight_grams=v_spec["weight_grams"],
                )
                db.add(variant)
                db.flush()

            inv = db.get(Inventory, variant.id)
            if inv is None:
                db.add(
                    Inventory(
                        variant_id=variant.id,
                        on_hand=v_spec["on_hand"],
                        reserved=0,
                        low_stock_threshold=5,
                    )
                )
    db.flush()


def seed_database() -> None:
    configure_logging()
    db = get_session_factory()()
    try:
        _seed_users(db)
        categories = _seed_categories(db)
        _seed_products(db, categories)
        db.commit()
        logger.info("seed_completed", products=len(PRODUCTS_SPEC), categories=len(CATEGORIES_SPEC))
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    # Clear cached categories so API immediately reflects seeded changes
    with contextlib.suppress(RedisError):
        get_redis_client().delete(CATEGORIES_CACHE_KEY)


if __name__ == "__main__":
    seed_database()
