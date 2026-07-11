"""user ownership pe ture si note

Turele si notele existente (create pe vremea cand aplicatia avea un
singur user) sunt atribuite primului cont — adminul creat de init-user.

Revision ID: 59f17d8fa3aa
Revises: cf227b8958d0
Create Date: 2026-07-11 10:36:02.182984

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '59f17d8fa3aa'
down_revision = 'cf227b8958d0'
branch_labels = None
depends_on = None


def upgrade():
    # intai nullable, ca sa putem umple randurile existente
    with op.batch_alter_table('thought', schema=None) as batch_op:
        batch_op.add_column(sa.Column('user_id', sa.Integer(), nullable=True))
    with op.batch_alter_table('trail', schema=None) as batch_op:
        batch_op.add_column(sa.Column('user_id', sa.Integer(), nullable=True))

    op.execute('UPDATE trail SET user_id = (SELECT MIN(id) FROM "user")')
    op.execute('UPDATE thought SET user_id = (SELECT MIN(id) FROM "user")')

    with op.batch_alter_table('thought', schema=None) as batch_op:
        batch_op.alter_column('user_id', existing_type=sa.Integer(), nullable=False)
        batch_op.create_index(batch_op.f('ix_thought_user_id'), ['user_id'], unique=False)
        batch_op.create_foreign_key('fk_thought_user_id', 'user', ['user_id'], ['id'])
    with op.batch_alter_table('trail', schema=None) as batch_op:
        batch_op.alter_column('user_id', existing_type=sa.Integer(), nullable=False)
        batch_op.create_index(batch_op.f('ix_trail_user_id'), ['user_id'], unique=False)
        batch_op.create_foreign_key('fk_trail_user_id', 'user', ['user_id'], ['id'])


def downgrade():
    with op.batch_alter_table('trail', schema=None) as batch_op:
        batch_op.drop_constraint('fk_trail_user_id', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_trail_user_id'))
        batch_op.drop_column('user_id')

    with op.batch_alter_table('thought', schema=None) as batch_op:
        batch_op.drop_constraint('fk_thought_user_id', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_thought_user_id'))
        batch_op.drop_column('user_id')
