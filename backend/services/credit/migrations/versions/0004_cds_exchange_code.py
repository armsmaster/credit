"""Optional exchange symbol independent of the internal reference entity code."""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("cds_entities", sa.Column("exchange_code", sa.Text(), nullable=True), schema="credit")


def downgrade() -> None:
    op.drop_column("cds_entities", "exchange_code", schema="credit")
