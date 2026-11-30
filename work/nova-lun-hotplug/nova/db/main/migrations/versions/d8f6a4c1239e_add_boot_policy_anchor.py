# Licensed under the Apache License, Version 2.0 (the "License"); you may
# obtain a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Retain the exact consumed boot policy on current topology."""
from alembic import op
import sqlalchemy as sa

revision = 'd8f6a4c1239e'
down_revision = 'c7e5f3b0128d'
branch_labels = None
depends_on = None


def upgrade():
    # NULL is unknown history, never an initialized policy:null.
    op.add_column('instance_lun_topologies', sa.Column(
        'boot_policy_anchor', sa.Text, nullable=True))
