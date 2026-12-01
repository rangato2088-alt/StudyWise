
from sqlalchemy import event
from sqlalchemy.engine import Engine


@event.listens_for(Engine, "connect")
def configure_database_timezone(
    dbapi_connection,
    connection_record
):

    if not dbapi_connection.__class__.__module__.startswith(
        "pymysql"
    ):

        return

    cursor = dbapi_connection.cursor()

    try:

        cursor.execute(
            "SET SESSION time_zone = '+00:00'"
        )

    finally:

        cursor.close()
