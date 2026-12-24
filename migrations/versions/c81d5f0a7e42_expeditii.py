"""expeditii: ture de mai multe zile

Tabelul trip leaga mai multe ture (zile). Coloanele noi sunt optionale:
turele existente raman neatinse, cu trip_id NULL. Un cost apartine fie unei
ture, fie unei expeditii, deci cost.trail_id devine optional.

Revision ID: c81d5f0a7e42
Revises: b7e4c2d19a30
Create Date: 2026-12-24 09:30:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c81d5f0a7e42'
down_revision = 'b7e4c2d19a30'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'trip',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('source_gpx_key', sa.String(length=300), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['user.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('trip', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_trip_user_id'), ['user_id'], unique=False)

    with op.batch_alter_table('trail', schema=None) as batch_op:
        batch_op.add_column(sa.Column('trip_id', sa.Integer(), nullable=True))
        batch_op.create_index(batch_op.f('ix_trail_trip_id'), ['trip_id'], unique=False)
        batch_op.create_foreign_key('fk_trail_trip_id', 'trip', ['trip_id'], ['id'])

    with op.batch_alter_table('cost', schema=None) as batch_op:
        batch_op.alter_column('trail_id', existing_type=sa.Integer(), nullable=True)
        batch_op.add_column(sa.Column('trip_id', sa.Integer(), nullable=True))
        batch_op.create_index(batch_op.f('ix_cost_trip_id'), ['trip_id'], unique=False)
        batch_op.create_foreign_key('fk_cost_trip_id', 'trip', ['trip_id'], ['id'])


def downgrade():
    # costurile de expeditie trec pe prima ei zi, ca sa nu se piarda
    op.execute(
        "UPDATE cost SET trail_id = (SELECT t.id FROM trail t WHERE t.trip_id = cost.trip_id "
        "ORDER BY t.date, t.id LIMIT 1) WHERE trail_id IS NULL"
    )
    with op.batch_alter_table('cost', schema=None) as batch_op:
        batch_op.drop_constraint('fk_cost_trip_id', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_cost_trip_id'))
        batch_op.drop_column('trip_id')
        batch_op.alter_column('trail_id', existing_type=sa.Integer(), nullable=False)

    with op.batch_alter_table('trail', schema=None) as batch_op:
        batch_op.drop_constraint('fk_trail_trip_id', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_trail_trip_id'))
        batch_op.drop_column('trip_id')

    with op.batch_alter_table('trip', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_trip_user_id'))
    op.drop_table('trip')
