"""lucruri invatate per tura

Doar un tabel nou; nimic existent nu se modifica.

Revision ID: d4a7b93e1c58
Revises: c81d5f0a7e42
Create Date: 2026-12-24 09:40:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'd4a7b93e1c58'
down_revision = 'c81d5f0a7e42'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'lesson',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('trail_id', sa.Integer(), nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['trail_id'], ['trail.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('lesson', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_lesson_trail_id'), ['trail_id'], unique=False)


def downgrade():
    with op.batch_alter_table('lesson', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_lesson_trail_id'))
    op.drop_table('lesson')
