"""Initial schema

Revision ID: 0001
Revises:
Create Date: 2024-01-01 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "device_mapping",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("jc_system_id", sa.String(), unique=True, nullable=False),
        sa.Column("jc_serial_number", sa.String()),
        sa.Column("jc_display_name", sa.String()),
        sa.Column("jc_os", sa.String()),
        sa.Column("jc_model", sa.String()),
        sa.Column("jc_manufacturer", sa.String()),
        sa.Column("jc_hardware_uuid", sa.String()),
        sa.Column("jc_user_id", sa.String()),
        sa.Column("jc_user_email", sa.String()),
        sa.Column("jc_user_display", sa.String()),
        sa.Column("snipeit_asset_id", sa.Integer()),
        sa.Column("snipeit_asset_tag", sa.String()),
        sa.Column("snipeit_asset_name", sa.String()),
        sa.Column("snipeit_user_id", sa.Integer()),
        sa.Column("snipeit_user_email", sa.String()),
        sa.Column("last_synced_at", sa.DateTime(timezone=True)),
        sa.Column("last_sync_result", sa.String()),
        sa.Column("sync_error_detail", sa.Text()),
        sa.Column("conflict_flag", sa.Boolean(), server_default="false"),
        sa.Column("conflict_detail", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("idx_dm_serial", "device_mapping", ["jc_serial_number"])
    op.create_index("idx_dm_jc_id", "device_mapping", ["jc_system_id"])
    op.create_index(
        "idx_dm_conflict", "device_mapping", ["conflict_flag"],
        postgresql_where=sa.text("conflict_flag = TRUE"),
    )

    op.create_table(
        "sync_run",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("trigger", sa.String()),
        sa.Column("dry_run", sa.Boolean(), server_default="false"),
        sa.Column("status", sa.String()),
        sa.Column("devices_total", sa.Integer(), server_default="0"),
        sa.Column("devices_created", sa.Integer(), server_default="0"),
        sa.Column("devices_updated", sa.Integer(), server_default="0"),
        sa.Column("devices_skipped", sa.Integer(), server_default="0"),
        sa.Column("checkouts_done", sa.Integer(), server_default="0"),
        sa.Column("conflicts_found", sa.Integer(), server_default="0"),
        sa.Column("errors_count", sa.Integer(), server_default="0"),
        sa.Column("summary", sa.JSON()),
    )

    op.create_table(
        "sync_event",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("sync_run_id", sa.Integer(), sa.ForeignKey("sync_run.id", ondelete="CASCADE")),
        sa.Column("device_map_id", sa.Integer(), sa.ForeignKey("device_mapping.id")),
        sa.Column("jc_system_id", sa.String()),
        sa.Column("event_type", sa.String()),
        sa.Column("old_value", sa.Text()),
        sa.Column("new_value", sa.Text()),
        sa.Column("detail", sa.Text()),
        sa.Column("api_request", sa.JSON()),
        sa.Column("api_response", sa.JSON()),
        sa.Column("dry_run", sa.Boolean(), server_default="false"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("idx_se_run", "sync_event", ["sync_run_id"])
    op.create_index("idx_se_type", "sync_event", ["event_type"])
    op.create_index("idx_se_device", "sync_event", ["jc_system_id"])

    op.create_table(
        "app_config",
        sa.Column("key", sa.String(), primary_key=True),
        sa.Column("value", sa.String(), server_default=""),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("sync_event")
    op.drop_table("sync_run")
    op.drop_table("device_mapping")
    op.drop_table("app_config")
