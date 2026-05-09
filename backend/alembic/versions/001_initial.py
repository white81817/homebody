"""Initial schema – all tables

Revision ID: 001
Revises:
Create Date: 2026-04-01 00:00:00.000000

Creates:
  - users
  - refresh_tokens
  - projects
  - furniture_items
  - materials
  - render_jobs
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers
revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── ENUM types ─────────────────────────────────────────────────────────────
    furniture_category = postgresql.ENUM(
        "sofa", "chair", "table", "bed", "storage",
        "lighting", "decoration", "other",
        name="furniture_category",
        create_type=True,
    )
    material_category = postgresql.ENUM(
        "wood", "tile", "paint", "concrete",
        "carpet", "metal", "glass", "other",
        name="material_category",
        create_type=True,
    )
    render_status = postgresql.ENUM(
        "queued", "processing", "done", "failed",
        name="render_status",
        create_type=True,
    )

    furniture_category.create(op.get_bind(), checkfirst=True)
    material_category.create(op.get_bind(), checkfirst=True)
    render_status.create(op.get_bind(), checkfirst=True)

    # ── users ──────────────────────────────────────────────────────────────────
    op.create_table(
        "users",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("hashed_password", sa.Text(), nullable=False),
        sa.Column("full_name", sa.String(255), nullable=False, server_default=""),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("is_verified", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    # ── refresh_tokens ─────────────────────────────────────────────────────────
    op.create_table(
        "refresh_tokens",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"])
    op.create_index(
        "ix_refresh_tokens_token_hash", "refresh_tokens", ["token_hash"], unique=True
    )

    # ── projects ───────────────────────────────────────────────────────────────
    op.create_table(
        "projects",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "floor_plan",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="{}",
        ),
        sa.Column("thumbnail_url", sa.String(1024), nullable=True),
        sa.Column("is_public", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("share_token", sa.String(64), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_projects_user_id", "projects", ["user_id"])
    op.create_index("ix_projects_share_token", "projects", ["share_token"], unique=True)

    # ── furniture_items ────────────────────────────────────────────────────────
    op.create_table(
        "furniture_items",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column(
            "category",
            sa.Enum(
                "sofa", "chair", "table", "bed", "storage",
                "lighting", "decoration", "other",
                name="furniture_category",
                create_constraint=False,
            ),
            nullable=False,
        ),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("thumbnail_url", sa.String(1024), nullable=True),
        sa.Column("model_url", sa.String(1024), nullable=True),
        sa.Column("width_cm", sa.Float(), nullable=False, server_default="0"),
        sa.Column("depth_cm", sa.Float(), nullable=False, server_default="0"),
        sa.Column("height_cm", sa.Float(), nullable=False, server_default="0"),
        sa.Column(
            "tags",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="[]",
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_furniture_items_name", "furniture_items", ["name"])
    op.create_index("ix_furniture_items_category", "furniture_items", ["category"])

    # ── materials ──────────────────────────────────────────────────────────────
    op.create_table(
        "materials",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column(
            "category",
            sa.Enum(
                "wood", "tile", "paint", "concrete",
                "carpet", "metal", "glass", "other",
                name="material_category",
                create_constraint=False,
            ),
            nullable=False,
        ),
        sa.Column("thumbnail_url", sa.String(1024), nullable=True),
        sa.Column("albedo_map_url", sa.String(1024), nullable=True),
        sa.Column("normal_map_url", sa.String(1024), nullable=True),
        sa.Column("roughness_map_url", sa.String(1024), nullable=True),
        sa.Column("metalness_map_url", sa.String(1024), nullable=True),
        sa.Column("tiling_u", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("tiling_v", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_materials_name", "materials", ["name"])
    op.create_index("ix_materials_category", "materials", ["category"])

    # ── render_jobs ────────────────────────────────────────────────────────────
    op.create_table(
        "render_jobs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("tier", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "status",
            sa.Enum(
                "queued", "processing", "done", "failed",
                name="render_status",
                create_constraint=False,
            ),
            nullable=False,
            server_default="queued",
        ),
        sa.Column(
            "settings",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="{}",
        ),
        sa.Column("output_url", sa.String(1024), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_render_jobs_project_id", "render_jobs", ["project_id"])
    op.create_index("ix_render_jobs_user_id", "render_jobs", ["user_id"])
    op.create_index("ix_render_jobs_status", "render_jobs", ["status"])


def downgrade() -> None:
    # Drop tables in reverse dependency order
    op.drop_table("render_jobs")
    op.drop_table("materials")
    op.drop_table("furniture_items")
    op.drop_table("projects")
    op.drop_table("refresh_tokens")
    op.drop_table("users")

    # Drop ENUM types
    sa.Enum(name="render_status").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="material_category").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="furniture_category").drop(op.get_bind(), checkfirst=True)
