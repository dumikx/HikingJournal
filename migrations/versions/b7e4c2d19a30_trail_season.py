"""trail season

Sezonul turei (iarna / vara) setat manual. NULL = se deduce din data
(noiembrie–aprilie = iarna), deci turele existente primesc automat insemnul.

Revision ID: b7e4c2d19a30
Revises: 91bd45673e92
Create Date: 2026-12-12 21:45:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b7e4c2d19a30'
down_revision = '91bd45673e92'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('trail', schema=None) as batch_op:
        batch_op.add_column(sa.Column('season', sa.String(length=10), nullable=True))


def downgrade():
    with op.batch_alter_table('trail', schema=None) as batch_op:
        batch_op.drop_column('season')
