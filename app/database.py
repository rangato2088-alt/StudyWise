
import os
import pymysql
from dotenv import load_dotenv
from pathlib import Path

# Load database configuration
load_dotenv(Path(__file__).resolve().parents[1] / ".env")


def get_connection():
    return pymysql.connect(
        host=os.environ["DB_HOST"],
        port=int(os.environ["DB_PORT"]),
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        database=os.environ["DB_NAME"],
        charset="utf8mb4",
        connect_timeout=5
    )


# Test database connection
if __name__ == "__main__":
    try:
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT DATABASE(), VERSION()")
                database, version = cursor.fetchone()

                print("Database connection successful!")
                print(f"Database: {database}")
                print(f"MySQL version: {version}")

    except (pymysql.MySQLError, KeyError, ValueError) as error:
        print(f"Connection failed: {error}")
