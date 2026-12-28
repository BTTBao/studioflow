import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

from app.core.config import normalize_postgres_url
from app.db.base import Base
from app.modules.catalog import models as _catalog_models  # noqa: F401
from app.modules.customer_portal import models as _customer_portal_models  # noqa: F401
from app.modules.finance import models as _finance_models  # noqa: F401
from app.modules.identity import models as _identity_models  # noqa: F401
from app.modules.notifications import models as _notifications_models  # noqa: F401
from app.modules.photo_delivery import models as _photo_delivery_models  # noqa: F401
from app.modules.public_site import models as _public_site_models  # noqa: F401
from app.modules.rbac import models as _rbac_models  # noqa: F401
from app.modules.rental import models as _rental_models  # noqa: F401
from app.modules.scheduling import models as _scheduling_models  # noqa: F401
from app.modules.studio_services import models as _studio_services_models  # noqa: F401
from app.modules.tenancy import models as _tenancy_models  # noqa: F401

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def get_database_url() -> str:
    explicit_url = config.attributes.get("database_url")
    if isinstance(explicit_url, str) and explicit_url:
        return normalize_postgres_url(explicit_url)
    env_url = os.getenv("DATABASE_URL")
    configured_url = config.get_main_option("sqlalchemy.url")
    raw_url = env_url or configured_url
    if not raw_url:
        raise RuntimeError("No database URL configured for Alembic.")
    return normalize_postgres_url(raw_url)


def run_migrations_offline() -> None:
    url = get_database_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = create_engine(
        get_database_url(),
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)

        with context.begin_transaction():
            context.run_migrations()

    connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
