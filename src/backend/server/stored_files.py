"""Persist uploaded files and generated downloads in PostgreSQL."""
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
import psycopg


load_dotenv(Path(os.environ.get("BACHELOR_PROJECT_DIR", Path(__file__).resolve().parents[3])) / ".env")
project = Path(os.environ.get("BACHELOR_PROJECT_DIR", Path(__file__).resolve().parents[3]))
sys.path.insert(0, str(project / "src" / "agent" / "gen_graph"))
from knowledge_graph.db import local_storage


def main():
    action, file_id, kind = sys.argv[1:4]
    if local_storage.enabled():
        with local_storage.connect() as connection:
            connection.execute("CREATE TABLE IF NOT EXISTS chat_files (file_id TEXT NOT NULL, kind TEXT NOT NULL, filename TEXT NOT NULL, contents BLOB NOT NULL, PRIMARY KEY (file_id, kind))")
            if action == "put":
                connection.execute("INSERT INTO chat_files (file_id, kind, filename, contents) VALUES (?, ?, ?, ?) ON CONFLICT (file_id, kind) DO UPDATE SET filename = excluded.filename, contents = excluded.contents", (file_id, kind, sys.argv[4], sys.stdin.buffer.read()))
            elif action == "get":
                row = connection.execute("SELECT filename, contents FROM chat_files WHERE file_id = ? AND kind = ?", (file_id, kind)).fetchone()
                if row is None:
                    raise FileNotFoundError("Saved file was not found")
                filename, contents = row
                sys.stdout.buffer.write(f"{filename.encode('utf-8').hex()}\n".encode("ascii"))
                sys.stdout.buffer.write(contents)
            elif action == "delete":
                connection.execute("DELETE FROM chat_files WHERE file_id = ? AND kind = ?", (file_id, kind))
        return
    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=10) as connection:
        if action == "put":
            filename = sys.argv[4]
            contents = sys.stdin.buffer.read()
            with connection.cursor() as cursor:
                cursor.execute("""CREATE TABLE IF NOT EXISTS chat_files (
                    file_id VARCHAR(80) NOT NULL,
                    kind VARCHAR(20) NOT NULL,
                    filename TEXT NOT NULL,
                    contents BYTEA NOT NULL,
                    PRIMARY KEY (file_id, kind)
                )""")
                cursor.execute("""INSERT INTO chat_files (file_id, kind, filename, contents)
                    VALUES (%s, %s, %s, %s) ON CONFLICT (file_id, kind)
                    DO UPDATE SET filename = EXCLUDED.filename, contents = EXCLUDED.contents""",
                    (file_id, kind, filename, contents))
        elif action == "get":
            with connection.cursor() as cursor:
                cursor.execute("SELECT filename, contents FROM chat_files WHERE file_id = %s AND kind = %s", (file_id, kind))
                row = cursor.fetchone()
            if row is None:
                raise FileNotFoundError("Saved file was not found")
            filename, contents = row
            sys.stdout.buffer.write(f"{filename.encode('utf-8').hex()}\n".encode("ascii"))
            sys.stdout.buffer.write(contents)
        elif action == "delete":
            with connection.cursor() as cursor:
                cursor.execute("DELETE FROM chat_files WHERE file_id = %s AND kind = %s", (file_id, kind))


if __name__ == "__main__":
    try:
        main()
    except FileNotFoundError:
        sys.exit(2)
    except Exception as error:
        print(f"File storage error: {error}", file=sys.stderr)
        sys.exit(1)
