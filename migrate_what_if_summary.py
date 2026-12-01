"""One-time, repeatable schema migration for larger What-if result JSON.
Run from the project root with the existing virtual environment.
Uses the application's configured database, never a hardcoded database name.
"""
from sqlalchemy import text
from app import create_app
from app.extensions import db


def migrate(connection):
    def column_type():
        return connection.execute(text("""SELECT DATA_TYPE FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='schedule_proposals'
              AND COLUMN_NAME='summary'""")).scalar_one_or_none()

    database = connection.execute(text('SELECT DATABASE()')).scalar_one()
    kind = column_type()
    print(f'Database: {database}; schedule_proposals.summary: {kind}')
    if kind == 'text':
        connection.execute(text('ALTER TABLE schedule_proposals MODIFY COLUMN summary MEDIUMTEXT NULL'))
    elif kind not in ('mediumtext', 'longtext'):
        raise RuntimeError(f'Unexpected summary type {kind!r}; no schema change made.')
    if column_type() not in ('mediumtext', 'longtext'):
        raise RuntimeError('Schema verification failed.')
    print('What-if storage is ready. Existing records preserved.')


def main():
    app = create_app()
    with app.app_context():
        with db.engine.begin() as connection:
            migrate(connection)


if __name__ == '__main__':
    main()
