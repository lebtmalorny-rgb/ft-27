# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
# WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
# License for the specific language governing permissions and limitations
# under the License.

"""Add durable LUN topology and write-ahead hotplug operations.

Revision ID: b6d4e2a9017c
Revises: 485227e1f6a1
"""

from alembic import op
import sqlalchemy as sa

revision = 'b6d4e2a9017c'
down_revision = '485227e1f6a1'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'instance_lun_topologies',
        sa.Column('created_at', sa.DateTime),
        sa.Column('updated_at', sa.DateTime),
        sa.Column('instance_uuid', sa.String(36), primary_key=True),
        sa.Column('schema_version', sa.Integer, nullable=False),
        sa.Column('revision', sa.Integer, nullable=False),
        sa.Column('active_operation_id', sa.String(36)),
        sa.Column('controllers', sa.Text, nullable=False),
        sa.Column('allocations', sa.Text, nullable=False),
        sa.Column('machine', sa.Text),
        sa.Column('preserved_devices', sa.Text, nullable=False),
        mysql_engine='InnoDB',
        mysql_charset='utf8',
    )
    op.create_table(
        'volume_hotplug_operations',
        sa.Column('created_at', sa.DateTime),
        sa.Column('updated_at', sa.DateTime),
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('instance_uuid', sa.String(36), nullable=False),
        sa.Column('project_id', sa.String(255), nullable=False),
        sa.Column('volume_id', sa.String(36), nullable=False),
        sa.Column('kind', sa.String(16), nullable=False),
        sa.Column('request', sa.Text, nullable=False),
        sa.Column('request_hash', sa.String(64), nullable=False),
        sa.Column('idempotency_key', sa.String(255), nullable=False),
        sa.Column('revision', sa.Integer, nullable=False),
        sa.Column('host', sa.String(255), nullable=False),
        sa.Column('task_state', sa.String(255), nullable=False),
        sa.Column('executor_id', sa.String(255)),
        sa.Column('generation', sa.Integer, nullable=False),
        sa.Column('status', sa.String(32), nullable=False),
        sa.Column('phase', sa.String(64)),
        sa.Column('phases', sa.Text, nullable=False),
        sa.Column('native_intents', sa.Text, nullable=False),
        sa.Column('reason_code', sa.String(64)),
        sa.Column('observations', sa.Text, nullable=False),
        sa.Column('bdm_uuid', sa.String(36)),
        sa.Column('attachment_id', sa.String(36)),
        sa.Column('recovery_of', sa.String(36)),
        sa.UniqueConstraint(
            'project_id',
            'instance_uuid',
            'idempotency_key',
            name='uniq_volume_hotplug_operations0project0instance0key',
        ),
        sa.Index(
            'volume_hotplug_operations_instance_uuid_idx', 'instance_uuid'
        ),
        mysql_engine='InnoDB',
        mysql_charset='utf8',
    )
