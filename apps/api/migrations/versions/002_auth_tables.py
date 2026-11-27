"""Auth tables: users, refresh_tokens, password_reset_tokens."""

from collections.abc import Sequence

from alembic import op

revision: str = "002"
down_revision: str | Sequence[str] | None = "001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE users (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            email citext NOT NULL,
            password_hash text NOT NULL,
            full_name text NOT NULL,
            phone text,
            role user_role NOT NULL DEFAULT 'customer',
            is_active boolean NOT NULL DEFAULT true,
            email_verified_at timestamptz,
            last_login_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_users_email UNIQUE (email)
        );
        """
    )

    op.execute(
        """
        CREATE TRIGGER trg_users_updated
        BEFORE UPDATE ON users
        FOR EACH ROW EXECUTE FUNCTION set_updated_at();
        """
    )

    op.execute(
        """
        CREATE TABLE refresh_tokens (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            token_hash text NOT NULL,
            family_id uuid NOT NULL,
            expires_at timestamptz NOT NULL,
            revoked_at timestamptz,
            replaced_by_id uuid REFERENCES refresh_tokens(id),
            user_agent text,
            ip_address inet,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_refresh_tokens_hash UNIQUE (token_hash)
        );
        """
    )

    op.execute("CREATE INDEX idx_refresh_tokens_user ON refresh_tokens (user_id) WHERE revoked_at IS NULL;")
    op.execute("CREATE INDEX idx_refresh_tokens_family ON refresh_tokens (family_id);")
    op.execute("CREATE INDEX idx_refresh_tokens_expires ON refresh_tokens (expires_at);")

    op.execute(
        """
        CREATE TABLE password_reset_tokens (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            token_hash text NOT NULL,
            expires_at timestamptz NOT NULL,
            used_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_password_reset_tokens_hash UNIQUE (token_hash)
        );
        """
    )

    op.execute("CREATE INDEX idx_pwd_reset_user ON password_reset_tokens (user_id);")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS password_reset_tokens;")
    op.execute("DROP TABLE IF EXISTS refresh_tokens;")
    op.execute("DROP TRIGGER IF EXISTS trg_users_updated ON users;")
    op.execute("DROP TABLE IF EXISTS users;")
