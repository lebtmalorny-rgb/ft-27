# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
# WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
# License for the specific language governing permissions and limitations
# under the License.

"""Add instance boot devices table

Revision ID: 485227e1f6a1
Revises: 2903cd72dc14
Create Date: 2026-09-03 06:51:54.263600
"""

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '485227e1f6a1'
down_revision = '2903cd72dc14'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'instance_boot_devices',
        sa.Column('created_at', sa.DateTime),
        sa.Column('updated_at', sa.DateTime),
        sa.Column(
            'id',
            sa.BigInteger().with_variant(sa.Integer, 'sqlite'),
            primary_key=True,
            autoincrement=True,
            nullable=False,
        ),
        sa.Column(
            'uuid',
            sa.String(36),
            nullable=False,
        ),
        sa.Column(
            'instance_uuid',
            sa.String(36),
            sa.ForeignKey(
                'instances.uuid',
                name='instance_boot_devices_instance_uuid_fkey',
            ),
            nullable=False,
        ),
        sa.Column(
            'device_type',
            sa.String(16),
            nullable=False,
        ),
        sa.Column(
            'device_id',
            sa.String(255),
            nullable=False,
        ),
        sa.Column(
            'boot_index',
            sa.Integer,
            nullable=False,
        ),
        sa.UniqueConstraint(
            'uuid',
            name='uniq_instance_boot_devices0uuid',
        ),
        sa.UniqueConstraint(
            'instance_uuid',
            'boot_index',
            name=(
                'uniq_instance_boot_devices0'
                'instance_uuid0boot_index'
            ),
        ),
        sa.UniqueConstraint(
            'instance_uuid',
            'device_type',
            'device_id',
            name=(
                'uniq_instance_boot_devices0'
                'instance_uuid0device_type0device_id'
            ),
        ),
        sa.Index(
            'instance_boot_devices_instance_uuid_idx',
            'instance_uuid',
        ),
        mysql_engine='InnoDB',
        mysql_charset='utf8',
    )
