import re
import unicodedata
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ResourceConflictError, ResourceNotFoundError, extract_pg_sqlstate
from app.modules.catalog.models import Customer, ProductCategory, ProductVariant, RentalProduct
from app.modules.catalog.schemas import (
    CreateCategoryRequest,
    CreateCustomerRequest,
    CreateProductRequest,
    CreateVariantRequest,
    UpdateCustomerRequest,
    UpdateProductRequest,
    UpdateVariantRequest,
)
from app.modules.rbac.constants import PermissionCode
from app.modules.tenancy.context import TenantContext

PG_UNIQUE_VIOLATION = "23505"
PG_FOREIGN_KEY_VIOLATION = "23503"


def _commit_or_map_conflict(db: Session, *, conflict_msg: str, fk_msg: str) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        sqlstate = extract_pg_sqlstate(exc.orig)
        if sqlstate == PG_UNIQUE_VIOLATION:
            raise ResourceConflictError(conflict_msg) from None
        if sqlstate == PG_FOREIGN_KEY_VIOLATION:
            raise ResourceNotFoundError(fk_msg) from None
        raise


_WHITESPACE_RE = re.compile(r"\s+")
_NON_DIGIT_RE = re.compile(r"[^0-9]")


def normalize_vn_search_text(raw: str | None) -> str:
    """Fold Vietnamese diacritics (including đ/Đ), lowercase, and collapse whitespace."""
    if not raw:
        return ""
    replaced = raw.replace("đ", "d").replace("Đ", "d")
    decomposed = unicodedata.normalize("NFKD", replaced)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return _WHITESPACE_RE.sub(" ", stripped.lower()).strip()


def normalize_phone_digits(raw: str | None) -> str:
    """Extract numeric digits for format-independent phone matching."""
    if not raw:
        return ""
    return _NON_DIGIT_RE.sub("", raw)


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_customers(
    db: Session,
    ctx: TenantContext,
    *,
    limit: int = 50,
    offset: int = 0,
    search: str | None = None,
) -> tuple[list[Customer], int]:
    ctx.require(PermissionCode.RENTAL_CUSTOMER_READ)
    base_stmt = select(Customer).where(Customer.tenant_id == ctx.tenant_id)
    count_stmt = select(func.count(Customer.id)).where(Customer.tenant_id == ctx.tenant_id)

    raw_query = (search or "").strip()
    if raw_query:
        norm_text = normalize_vn_search_text(raw_query)
        tokens = [t for t in norm_text.split(" ") if t][:6]
        digits = normalize_phone_digits(raw_query)

        or_branches = []
        if tokens:
            token_clauses = [
                Customer.search_text.like(f"%{_escape_like(tok)}%", escape="\\")
                for tok in tokens
            ]
            or_branches.append(and_(*token_clauses))

        if len(digits) >= 2:
            phone_variants = {digits}
            if digits.startswith("84") and len(digits) >= 4:
                phone_variants.add(f"0{digits[2:]}")
            elif digits.startswith("0") and len(digits) >= 4:
                phone_variants.add(f"84{digits[1:]}")
            for variant in phone_variants:
                or_branches.append(
                    Customer.phone_normalized.like(f"%{_escape_like(variant)}%", escape="\\")
                )

        if or_branches:
            cond = or_(*or_branches)
            base_stmt = base_stmt.where(cond)
            count_stmt = count_stmt.where(cond)

    total = int(db.execute(count_stmt).scalar_one())
    items = list(
        db.execute(
            base_stmt.order_by(Customer.full_name.asc(), Customer.id.asc())
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    return items, total


def get_customer(db: Session, ctx: TenantContext, customer_id: UUID) -> Customer:
    ctx.require(PermissionCode.RENTAL_CUSTOMER_READ)
    customer = db.execute(
        select(Customer).where(Customer.id == customer_id, Customer.tenant_id == ctx.tenant_id)
    ).scalar_one_or_none()
    if customer is None:
        raise ResourceNotFoundError("Customer was not found for the specified tenant.")
    return customer


def create_customer(
    db: Session,
    ctx: TenantContext,
    payload: CreateCustomerRequest,
    *,
    auto_commit: bool = True,
) -> Customer:
    ctx.require(PermissionCode.RENTAL_CUSTOMER_WRITE)
    clean_name = payload.full_name.strip()
    clean_phone = payload.phone.strip()
    clean_email = str(payload.email).strip().lower() if payload.email else None
    customer = Customer(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        full_name=clean_name,
        phone=clean_phone,
        email=clean_email,
        notes=payload.notes,
        search_text=normalize_vn_search_text(f"{clean_name} {clean_email or ''}"),
        phone_normalized=normalize_phone_digits(clean_phone),
    )
    db.add(customer)
    if auto_commit:
        _commit_or_map_conflict(
            db,
            conflict_msg="A customer with this phone number already exists for this tenant.",
            fk_msg="Tenant not found.",
        )
        db.refresh(customer)
    else:
        try:
            db.flush()
        except IntegrityError as exc:
            db.rollback()
            sqlstate = extract_pg_sqlstate(exc.orig)
            if sqlstate == PG_UNIQUE_VIOLATION:
                raise ResourceConflictError(
                    "A customer with this phone number already exists for this tenant."
                ) from None
            if sqlstate == PG_FOREIGN_KEY_VIOLATION:
                raise ResourceNotFoundError("Tenant not found.") from None
            raise
    return customer


def update_customer(
    db: Session,
    ctx: TenantContext,
    customer_id: UUID,
    payload: UpdateCustomerRequest,
) -> Customer:
    ctx.require(PermissionCode.RENTAL_CUSTOMER_WRITE)
    customer = db.execute(
        select(Customer).where(Customer.id == customer_id, Customer.tenant_id == ctx.tenant_id)
    ).scalar_one_or_none()
    if customer is None:
        raise ResourceNotFoundError("Customer was not found for the specified tenant.")

    if payload.full_name is not None:
        customer.full_name = payload.full_name.strip()
    if payload.phone is not None:
        customer.phone = payload.phone.strip()
    if "email" in payload.model_fields_set:
        customer.email = str(payload.email).strip().lower() if payload.email else None
    if "notes" in payload.model_fields_set:
        customer.notes = payload.notes
    if payload.is_active is not None:
        customer.is_active = payload.is_active
    customer.search_text = normalize_vn_search_text(
        f"{customer.full_name} {customer.email or ''}"
    )
    customer.phone_normalized = normalize_phone_digits(customer.phone)
    customer.updated_at = datetime.now(UTC)

    _commit_or_map_conflict(
        db,
        conflict_msg="A customer with this phone number already exists for this tenant.",
        fk_msg="Tenant not found.",
    )
    db.refresh(customer)
    return customer


def list_categories(
    db: Session,
    ctx: TenantContext,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[ProductCategory], int]:
    ctx.require(PermissionCode.RENTAL_CATALOG_READ)
    total = int(
        db.execute(
            select(func.count(ProductCategory.id)).where(ProductCategory.tenant_id == ctx.tenant_id)
        ).scalar_one()
    )
    items = list(
        db.execute(
            select(ProductCategory)
            .where(ProductCategory.tenant_id == ctx.tenant_id)
            .order_by(ProductCategory.name)
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    return items, total


def create_category(
    db: Session,
    ctx: TenantContext,
    payload: CreateCategoryRequest,
) -> ProductCategory:
    ctx.require(PermissionCode.RENTAL_CATALOG_WRITE)
    category = ProductCategory(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        name=payload.name.strip(),
        slug=payload.slug.strip().lower(),
    )
    db.add(category)
    _commit_or_map_conflict(
        db,
        conflict_msg="A product category with this slug already exists for this tenant.",
        fk_msg="Tenant not found.",
    )
    db.refresh(category)
    return category


def list_products(
    db: Session,
    ctx: TenantContext,
    *,
    limit: int = 50,
    offset: int = 0,
    category_id: UUID | None = None,
) -> tuple[list[RentalProduct], int]:
    ctx.require(PermissionCode.RENTAL_CATALOG_READ)
    base_stmt = select(RentalProduct).where(RentalProduct.tenant_id == ctx.tenant_id)
    count_stmt = select(func.count(RentalProduct.id)).where(
        RentalProduct.tenant_id == ctx.tenant_id
    )
    if category_id is not None:
        base_stmt = base_stmt.where(RentalProduct.category_id == category_id)
        count_stmt = count_stmt.where(RentalProduct.category_id == category_id)

    total = int(db.execute(count_stmt).scalar_one())
    items = list(
        db.execute(base_stmt.order_by(RentalProduct.name).limit(limit).offset(offset))
        .scalars()
        .all()
    )
    return items, total


def get_product(db: Session, ctx: TenantContext, product_id: UUID) -> RentalProduct:
    ctx.require(PermissionCode.RENTAL_CATALOG_READ)
    product = db.execute(
        select(RentalProduct).where(
            RentalProduct.id == product_id,
            RentalProduct.tenant_id == ctx.tenant_id,
        )
    ).scalar_one_or_none()
    if product is None:
        raise ResourceNotFoundError("Rental product was not found for the specified tenant.")
    return product


def create_product(
    db: Session,
    ctx: TenantContext,
    payload: CreateProductRequest,
) -> RentalProduct:
    ctx.require(PermissionCode.RENTAL_CATALOG_WRITE)
    if payload.category_id is not None:
        cat_exists = db.execute(
            select(ProductCategory.id).where(
                ProductCategory.id == payload.category_id,
                ProductCategory.tenant_id == ctx.tenant_id,
            )
        ).scalar_one_or_none()
        if cat_exists is None:
            raise ResourceNotFoundError("Product category was not found for the specified tenant.")

    product = RentalProduct(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        category_id=payload.category_id,
        sku=payload.sku.strip(),
        name=payload.name.strip(),
        description=payload.description,
    )
    db.add(product)
    _commit_or_map_conflict(
        db,
        conflict_msg="A rental product with this SKU already exists for this tenant.",
        fk_msg="Product category was not found for the specified tenant.",
    )
    db.refresh(product)
    return product


def update_product(
    db: Session,
    ctx: TenantContext,
    product_id: UUID,
    payload: UpdateProductRequest,
) -> RentalProduct:
    ctx.require(PermissionCode.RENTAL_CATALOG_WRITE)
    product = db.execute(
        select(RentalProduct).where(
            RentalProduct.id == product_id,
            RentalProduct.tenant_id == ctx.tenant_id,
        )
    ).scalar_one_or_none()
    if product is None:
        raise ResourceNotFoundError("Rental product was not found for the specified tenant.")

    if "category_id" in payload.model_fields_set:
        if payload.category_id is not None:
            cat_exists = db.execute(
                select(ProductCategory.id).where(
                    ProductCategory.id == payload.category_id,
                    ProductCategory.tenant_id == ctx.tenant_id,
                )
            ).scalar_one_or_none()
            if cat_exists is None:
                raise ResourceNotFoundError(
                    "Product category was not found for the specified tenant."
                )
        product.category_id = payload.category_id
    if payload.name is not None:
        product.name = payload.name.strip()
    if "description" in payload.model_fields_set:
        product.description = payload.description
    if payload.is_active is not None:
        product.is_active = payload.is_active
    product.updated_at = datetime.now(UTC)

    _commit_or_map_conflict(
        db,
        conflict_msg="Product conflict.",
        fk_msg="Product category was not found for the specified tenant.",
    )
    db.refresh(product)
    return product


def list_variants(
    db: Session,
    ctx: TenantContext,
    *,
    limit: int = 50,
    offset: int = 0,
    product_id: UUID | None = None,
) -> tuple[list[ProductVariant], int]:
    ctx.require(PermissionCode.RENTAL_CATALOG_READ)
    base_stmt = select(ProductVariant).where(ProductVariant.tenant_id == ctx.tenant_id)
    count_stmt = select(func.count(ProductVariant.id)).where(
        ProductVariant.tenant_id == ctx.tenant_id
    )
    if product_id is not None:
        base_stmt = base_stmt.where(ProductVariant.product_id == product_id)
        count_stmt = count_stmt.where(ProductVariant.product_id == product_id)

    total = int(db.execute(count_stmt).scalar_one())
    items = list(
        db.execute(base_stmt.order_by(ProductVariant.variant_code).limit(limit).offset(offset))
        .scalars()
        .all()
    )
    return items, total


def create_variant(
    db: Session,
    ctx: TenantContext,
    payload: CreateVariantRequest,
) -> ProductVariant:
    ctx.require(PermissionCode.RENTAL_CATALOG_WRITE)
    prod_exists = db.execute(
        select(RentalProduct.id).where(
            RentalProduct.id == payload.product_id,
            RentalProduct.tenant_id == ctx.tenant_id,
        )
    ).scalar_one_or_none()
    if prod_exists is None:
        raise ResourceNotFoundError("Rental product was not found for the specified tenant.")

    variant = ProductVariant(
        id=uuid4(),
        tenant_id=ctx.tenant_id,
        product_id=payload.product_id,
        variant_code=payload.variant_code.strip(),
        size_label=payload.size_label.strip(),
        color=payload.color.strip(),
    )
    db.add(variant)
    _commit_or_map_conflict(
        db,
        conflict_msg="A product variant with this code already exists for this tenant.",
        fk_msg="Rental product was not found for the specified tenant.",
    )
    db.refresh(variant)
    return variant


def update_variant(
    db: Session,
    ctx: TenantContext,
    variant_id: UUID,
    payload: UpdateVariantRequest,
) -> ProductVariant:
    ctx.require(PermissionCode.RENTAL_CATALOG_WRITE)
    variant = db.execute(
        select(ProductVariant).where(
            ProductVariant.id == variant_id,
            ProductVariant.tenant_id == ctx.tenant_id,
        )
    ).scalar_one_or_none()
    if variant is None:
        raise ResourceNotFoundError("Product variant was not found for the specified tenant.")

    if payload.size_label is not None:
        variant.size_label = payload.size_label.strip()
    if payload.color is not None:
        variant.color = payload.color.strip()
    if payload.is_active is not None:
        variant.is_active = payload.is_active
    variant.updated_at = datetime.now(UTC)

    _commit_or_map_conflict(
        db,
        conflict_msg="Variant conflict.",
        fk_msg="Rental product was not found for the specified tenant.",
    )
    db.refresh(variant)
    return variant
