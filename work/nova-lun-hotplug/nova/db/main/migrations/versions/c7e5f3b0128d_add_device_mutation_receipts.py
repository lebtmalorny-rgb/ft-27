# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Add cell admission serialization and retained device mutation receipts."""
from alembic import op
import sqlalchemy as sa

revision = 'c7e5f3b0128d'
down_revision = 'b6d4e2a9017c'
branch_labels = None
depends_on = None


def upgrade():
    # The instance archiver copies every live model column into its shadow.
    for table_name in ('instances', 'shadow_instances'):
        op.add_column(table_name, sa.Column(
            'device_admission_generation', sa.BigInteger, nullable=False,
            server_default='0'))
    op.create_table(
        'instance_device_mutations',
        sa.Column('created_at', sa.DateTime),
        sa.Column('updated_at', sa.DateTime),
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('instance_uuid', sa.String(36), nullable=False),
        sa.Column('project_id', sa.String(255), nullable=False),
        sa.Column('kind', sa.String(64), nullable=False),
        sa.Column('flow_version', sa.Integer, nullable=False),
        sa.Column('request', sa.Text, nullable=False),
        sa.Column('request_hash', sa.String(64), nullable=False),
        sa.Column('admitted_host', sa.String(255)),
        sa.Column('admission_generation', sa.BigInteger, nullable=False),
        sa.Column('revision', sa.BigInteger, nullable=False),
        sa.Column('owner_generation', sa.BigInteger, nullable=False),
        sa.Column('owner_role', sa.String(16)),
        sa.Column('owner_id', sa.String(255)),
        sa.Column('owner_host', sa.String(255)),
        sa.Column('status', sa.String(32), nullable=False),
        sa.Column('handoff', sa.Text),
        sa.Column('phases', sa.Text, nullable=False),
        sa.Column('phase_results', sa.Text, nullable=False),
        sa.Column('action_receipts', sa.Text, nullable=False),
        sa.Column('reason_code', sa.String(64)),
        sa.Column('closed_at', sa.DateTime),
        sa.Index('instance_device_mutations_instance_closed_idx',
                 'instance_uuid', 'closed_at'),
        sa.Index('instance_device_mutations_status_host_idx',
                 'status', 'admitted_host'),
        mysql_engine='InnoDB', mysql_charset='utf8')
