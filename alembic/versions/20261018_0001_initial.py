"""Create the initial LLM Hub catalog schema."""

from alembic import op

from llm_hub.database import Base
from llm_hub import models  # noqa: F401


revision = "20261018_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    Base.metadata.create_all(bind=op.get_bind())


def downgrade() -> None:
    Base.metadata.drop_all(bind=op.get_bind())

