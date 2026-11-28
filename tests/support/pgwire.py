"""TEST-ONLY PostgreSQL client (protocol v3, trust auth over a local Unix socket).

Why this exists: this build environment can run a real PostgreSQL 16 server but cannot install psycopg, so the test
suite needs some way to send the product's SQL to a real server. This module implements the small DB-API subset the
product's ``PgDatabase`` uses (``connect().cursor().execute(sql, params)``, ``description``, ``fetchone``,
``fetchall``, ``rowcount``, ``paramstyle = "format"``). It is never imported by product code. CI and production use
psycopg through SQLAlchemy (``creditguard/persistence/engine.py``); the tests pick psycopg automatically when it is
installed.

Only text-format results; type conversion for the types the schema uses.
"""
from __future__ import annotations

import socket
import struct
from decimal import Decimal

paramstyle = "format"


class Error(Exception):
    def __init__(self, fields: dict):
        self.pgcode = fields.get("C")
        self.sqlstate = self.pgcode
        super().__init__(f"{fields.get('S', 'ERROR')} {self.pgcode}: {fields.get('M')}"
                         + (f" ({fields.get('D')})" if fields.get("D") else ""))


OperationalError = DatabaseError = IntegrityError = Error

_CONVERT = {16: lambda s: s == "t", 20: int, 21: int, 23: int, 26: int, 700: float, 701: float, 1700: Decimal}


def _to_dollar(sql: str) -> str:
    """format paramstyle to PostgreSQL $n, exactly as psycopg reads it: every %s is a parameter and every %% a
    literal percent sign, inside string literals too (the caller must escape a literal %)."""
    out, n, i = [], 0, 0
    while i < len(sql):
        if sql.startswith("%s", i):
            n += 1
            out.append(f"${n}")
            i += 2
        elif sql.startswith("%%", i):
            out.append("%")
            i += 2
        elif sql[i] == "%":
            raise Error({"M": f"unescaped % at offset {i} (psycopg would reject it too)"})
        else:
            out.append(sql[i])
            i += 1
    return "".join(out)


def _text(v) -> bytes | None:
    if v is None:
        return None
    if isinstance(v, bool):
        return b"true" if v else b"false"
    if isinstance(v, (bytes, bytearray)):
        return bytes(v)
    return str(v).encode()


class Connection:
    def __init__(self, socket_dir: str, user: str, database: str, port: int = 5432):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(f"{socket_dir}/.s.PGSQL.{port}")
        self._buf = b""
        body = struct.pack("!i", 196608) + b"".join(
            k.encode() + b"\0" + v.encode() + b"\0" for k, v in (("user", user), ("database", database),
                                                                 ("client_encoding", "UTF8"))) + b"\0"
        self.sock.sendall(struct.pack("!i", len(body) + 4) + body)
        while True:
            t, payload = self._read()
            if t == b"R" and struct.unpack("!i", payload[:4])[0] != 0:
                raise Error({"M": "only trust authentication is supported by the test client"})
            if t == b"E":
                raise Error(self._fields(payload))
            if t == b"Z":
                break

    # -- protocol ------------------------------------------------------------------------------------------------
    def _recv(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise Error({"M": "server closed the connection"})
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def _read(self):
        head = self._recv(5)
        return head[:1], self._recv(struct.unpack("!i", head[1:])[0] - 4)

    @staticmethod
    def _fields(payload: bytes) -> dict:
        out = {}
        for part in payload.split(b"\0"):
            if part:
                out[chr(part[0])] = part[1:].decode(errors="replace")
        return out

    def _msg(self, t: bytes, body: bytes) -> bytes:
        return t + struct.pack("!i", len(body) + 4) + body

    def simple(self, sql: str):
        """Simple query protocol (no parameters; several statements allowed), as psycopg does without params."""
        self.sock.sendall(self._msg(b"Q", sql.encode() + b"\0"))
        return self._results()

    def run(self, sql: str, params=()):
        sql = _to_dollar(sql)
        vals = [_text(p) for p in params]
        bind = b"\0\0" + struct.pack("!hh", 0, len(vals))
        for v in vals:
            bind += struct.pack("!i", -1) if v is None else struct.pack("!i", len(v)) + v
        bind += struct.pack("!h", 0)
        self.sock.sendall(self._msg(b"P", b"\0" + sql.encode() + b"\0" + struct.pack("!h", 0))
                          + self._msg(b"B", bind) + self._msg(b"D", b"P\0")
                          + self._msg(b"E", b"\0" + struct.pack("!i", 0)) + self._msg(b"S", b""))
        return self._results()

    def _results(self):
        cols, rows, rowcount, err = None, [], -1, None
        while True:
            t, p = self._read()
            if t == b"T":
                n, off, cols = struct.unpack("!h", p[:2])[0], 2, []
                for _ in range(n):
                    end = p.index(b"\0", off)
                    name = p[off:end].decode()
                    typ = struct.unpack("!i", p[end + 7:end + 11])[0]
                    cols.append((name, typ))
                    off = end + 19
            elif t == b"D":
                n, off, row = struct.unpack("!h", p[:2])[0], 2, []
                for i in range(n):
                    ln = struct.unpack("!i", p[off:off + 4])[0]
                    off += 4
                    if ln < 0:
                        row.append(None)
                    else:
                        s = p[off:off + ln].decode()
                        off += ln
                        row.append(_CONVERT.get(cols[i][1], str)(s))
                rows.append(tuple(row))
            elif t == b"C":
                tag = p.rstrip(b"\0").decode().split()
                rowcount = int(tag[-1]) if tag and tag[-1].isdigit() else -1
            elif t == b"E":
                err = Error(self._fields(p))
            elif t == b"Z":
                break
        if err:
            raise err
        return cols, rows, rowcount

    # -- DB-API surface -------------------------------------------------------------------------------------------
    def cursor(self):
        return Cursor(self)

    def commit(self):
        pass  # the product issues BEGIN/COMMIT explicitly (autocommit connection)

    def rollback(self):
        pass

    def close(self):
        try:
            self.sock.sendall(self._msg(b"X", b""))
        finally:
            self.sock.close()


class Cursor:
    def __init__(self, conn: Connection):
        self.conn, self.description, self._rows, self.rowcount = conn, None, [], -1

    def execute(self, sql, params=None):
        if params is None:
            cols, self._rows, self.rowcount = self.conn.simple(sql)
        else:
            cols, self._rows, self.rowcount = self.conn.run(sql, params)
        self.description = [(c[0], c[1], None, None, None, None, None) for c in cols] if cols else None
        return self

    def fetchone(self):
        return self._rows.pop(0) if self._rows else None

    def fetchall(self):
        rows, self._rows = self._rows, []
        return rows

    def close(self):
        pass


def connect(socket_dir: str, user: str, database: str) -> Connection:
    return Connection(socket_dir, user, database)
