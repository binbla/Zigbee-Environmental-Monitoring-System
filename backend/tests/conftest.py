import os
from datetime import datetime, timezone
from uuid import uuid4

import pytest
import sqlalchemy as sa

from zems.db import maintain
from zems.models import catalog, metadata
from zems.catalog_v1 import SEEDS


@pytest.fixture
def database():
    url = os.getenv("ZEMS_TEST_DATABASE_URL")
    if not url:
        pytest.skip("set ZEMS_TEST_DATABASE_URL to run PostgreSQL integration tests")
    schema = f"zems_test_{uuid4().hex}"
    admin = sa.create_engine(url)
    engine = sa.create_engine(url, connect_args={"options": f"-c search_path={schema} -c timezone=UTC"})
    with admin.begin() as connection:
        connection.execute(sa.schema.CreateSchema(schema))
    try:
        with engine.begin() as connection:
            metadata.create_all(connection)
            connection.execute(catalog.insert(), SEEDS)
            maintain(connection, datetime.now(timezone.utc))
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(sa.schema.DropSchema(schema, cascade=True))
        admin.dispose()
