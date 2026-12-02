"""Thin FastAPI routers above the service layer."""

from . import (
    audit as audit_api,
)
from . import (
    auth as auth_api,
)
from . import (
    catalog as catalog_api,
)
from . import (
    collections as collections_api,
)
from . import (
    drafts as drafts_api,
)
from . import (
    meta as meta_api,
)
from . import (
    modules as modules_api,
)
from . import (
    navigation as navigation_api,
)
from . import (
    records as records_api,
)
from . import (
    schema as schema_api,
)
from . import (
    settings as settings_api,
)
from . import (
    users as users_api,
)

ROUTERS = [
    meta_api.router,
    auth_api.router,
    navigation_api.router,
    collections_api.router,
    records_api.router,
    drafts_api.router,
    modules_api.router,
    users_api.router,
    audit_api.router,
    settings_api.router,
    catalog_api.router,
    schema_api.router,
]

__all__ = ["ROUTERS"]
