"""The migration and the models must describe the same schema."""

from alembic import command


def test_models_and_migration_agree(clean_db, alembic_cfg):
    """`alembic check` raises if the models and the migrated database differ."""
    command.check(alembic_cfg)
