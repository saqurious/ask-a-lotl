"""Open connections to Azure SQL with the app's managed identity, so there is no password.

A free database pauses when idle and takes about a minute to wake. Connecting is retried
for that long, so the first request after a quiet spell is slow instead of failing.
"""
import asyncio
import logging
import struct
import time
from collections.abc import Awaitable, Callable

from sqlalchemy.engine import URL

SCOPE = "https://database.windows.net/.default"
ACCESS_TOKEN = 1256  # the driver's SQL_COPT_SS_ACCESS_TOKEN
DRIVER = "ODBC Driver 18 for SQL Server"
# "Try again shortly" errors from Azure SQL (40613 is a database that is waking), and a
# sign-in that timed out.
NOT_READY = ("(40613)", "(40197)", "(40501)", "(49918)", "(49919)", "(49920)", "HYT00")
LOGIN_TIMEOUT, PAUSE, GIVE_UP_AFTER = 15, 5, 100  # seconds
log = logging.getLogger(__name__)


def token_attribute(token: str) -> bytes:
    """The driver wants the token as UTF-16 bytes with their length in front."""
    raw = token.encode("utf-16-le")
    return struct.pack("<I", len(raw)) + raw


def _quoted(value: str) -> str:
    return "{" + value.replace("}", "}}") + "}"


def connection_string(url: URL, auth: str) -> str:
    driver = url.query.get("driver", DRIVER)
    parts = [f"Driver={_quoted(driver)}", f"Server=tcp:{url.host},{url.port or 1433}",
             f"Database={_quoted(url.database or '')}", "Encrypt=yes",
             f"TrustServerCertificate={url.query.get('TrustServerCertificate', 'no')}"]
    if auth != "entra":  # a local SQL Server with a password
        parts += [f"UID={_quoted(url.username or '')}", f"PWD={_quoted(url.password or '')}"]
    return ";".join(parts)


def creator(url: URL, auth: str, credential=None, connect=None) -> Callable[[], Awaitable]:
    """What SQLAlchemy calls for each new connection."""
    dsn = connection_string(url, auth)
    if auth == "entra" and credential is None:
        from azure.identity import ManagedIdentityCredential

        credential = ManagedIdentityCredential()
    if connect is None:
        import aioodbc
        import pyodbc

        pyodbc.pooling = False  # an open connection stops a free database from pausing
        connect = aioodbc.connect

    async def open_connection():
        started = time.monotonic()
        while True:
            options = {}
            if auth == "entra":
                token = await asyncio.to_thread(credential.get_token, SCOPE)
                options["attrs_before"] = {ACCESS_TOKEN: token_attribute(token.token)}
            try:
                return await connect(dsn=dsn, timeout=LOGIN_TIMEOUT, **options)
            except Exception as err:
                waking = any(sign in str(err) for sign in NOT_READY)
                if not waking or time.monotonic() - started >= GIVE_UP_AFTER:
                    raise
                log.info("the database is not ready, trying again in %d seconds", PAUSE)
                await asyncio.sleep(PAUSE)

    return open_connection
