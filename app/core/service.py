"""One owner of the download queue at a time (the window, or a `capstan download --here` session),
reachable by the CLI over a private named pipe.

The pipe is per Windows user and per build (Store, installer, source), and every connection
proves it knows the 32-byte key in the data folder, so other users and other builds can't talk
to it. The first process to bind the pipe is the owner: Windows refuses a second first instance.
"""
from __future__ import annotations

import hashlib
import os
import queue as _queue
import threading
from multiprocessing.connection import AuthenticationError, Client, Listener
from typing import Callable, Iterator

from core import store

PROTOCOL = 1
_FAMILY = "AF_PIPE"


class ServiceError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def pipe_name(kind: str | None = None) -> str:
    override = os.environ.get("CAPSTAN_PIPE")
    if override:
        return override
    if kind is None:
        from version import install_kind
        kind = install_kind()
    who = f"{os.environ.get('USERDOMAIN', '')}\\{os.environ.get('USERNAME', '')}".lower()
    return r"\\.\pipe\capstan-" + f"{kind}-{hashlib.sha256(who.encode()).hexdigest()[:16]}"


def key_path() -> str:
    return os.path.join(store.DATA_DIR, "cli.key")


def load_key() -> bytes:
    """The shared secret. Created once, atomically: a window and a terminal starting together
    must not each write their own key."""
    import time
    p = key_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    for _ in range(50):
        try:
            with open(p, "rb") as f:
                k = f.read()
            if len(k) >= 32:
                return k
        except FileNotFoundError:
            try:
                fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0))
            except FileExistsError:
                continue          # someone else is writing it right now: read theirs
            k = os.urandom(32)
            with os.fdopen(fd, "wb") as f:
                f.write(k)
            return k
        time.sleep(0.01)          # a writer is mid-way: give it a moment
    raise ServiceError("key_unreadable", f"Couldn't read {p}.")


FOLLOW_BACKLOG = 256     # events a slow follower may fall behind by before it is dropped


class _Follower:
    """One terminal following the queue. Its own sender thread does the (blocking) pipe writes,
    so a terminal that stops reading can never stall the owner: it just gets dropped."""

    def __init__(self, conn):
        self.conn = conn
        self.q: _queue.Queue = _queue.Queue(maxsize=FOLLOW_BACKLOG)
        self.alive = True
        threading.Thread(target=self._run, daemon=True, name="capstan-follower").start()

    def offer(self, event) -> bool:
        if not self.alive:
            return False
        try:
            self.q.put_nowait(event)
            return True
        except _queue.Full:
            self.close()
            return False

    def close(self):
        self.alive = False
        try:
            self.q.put_nowait(None)
        except _queue.Full:
            pass
        try:
            self.conn.close()
        except OSError:
            pass

    def _run(self):
        while self.alive:
            ev = self.q.get()
            if ev is None:
                break
            try:
                self.conn.send(ev)
            except (OSError, EOFError, ValueError):
                self.alive = False
                break


class Owner:
    """Hosts the pipe. handlers: {cmd: fn(args) -> dict}. Built in: ping, follow."""

    def __init__(self, role: str, handlers: dict[str, Callable[[dict], dict]]):
        self.role = role
        self.handlers = dict(handlers)
        self._listener: Listener | None = None
        self._followers: list[_Follower] = []
        self._lock = threading.Lock()
        self._stopping = False
        self._name = None
        self._key = None

    def start(self) -> bool:
        """Bind the pipe. False if another process owns it."""
        self._name, self._key = pipe_name(), load_key()
        try:
            self._listener = Listener(self._name, family=_FAMILY, authkey=self._key)
        except OSError:          # PermissionError: the first instance is someone else's
            return False
        self._stopping = False
        threading.Thread(target=self._accept_loop, daemon=True, name="capstan-pipe").start()
        return True

    def stop(self) -> None:
        if not self._listener or self._stopping:
            return
        self._stopping = True
        with self._lock:
            followers, self._followers = self._followers, []
        for f in followers:
            f.close()
        try:   # accept() blocks in a wait that close() can't interrupt: wake it with a connection
            Client(self._name, family=_FAMILY, authkey=self._key).close()
        except Exception:
            pass
        try:
            self._listener.close()
        except OSError:
            pass
        self._listener = None

    def broadcast(self, event: dict) -> None:
        """Never blocks: each follower has its own sender; one too far behind is dropped."""
        with self._lock:
            followers = list(self._followers)
        dead = [f for f in followers if not f.offer(event)]
        if dead:
            with self._lock:
                self._followers = [f for f in self._followers if f not in dead]

    # ── internals ─────────────────────────────────────────────────────
    def _accept_loop(self):
        while not self._stopping:
            listener = self._listener
            if listener is None:
                return
            try:
                conn = listener.accept()
            except AuthenticationError:
                continue          # wrong key: drop it, keep serving
            except (OSError, EOFError):
                if self._stopping:
                    return
                continue
            if self._stopping:
                conn.close()
                return
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _reply(self, req: dict) -> dict:
        if not isinstance(req, dict) or req.get("protocol") != PROTOCOL:
            return {"protocol": PROTOCOL, "error": {"code": "protocol",
                    "message": "This Capstan and the running one speak different versions. Update both."}}
        cmd, args = req.get("cmd"), req.get("args") or {}
        if cmd == "ping":
            from version import VERSION, install_kind
            return {"protocol": PROTOCOL, "result": {"role": self.role, "version": VERSION,
                                                     "protocol": PROTOCOL, "kind": install_kind()}}
        fn = self.handlers.get(cmd)
        if not fn:
            return {"protocol": PROTOCOL, "result": {"error": {"code": "unknown_command",
                    "message": f"The running Capstan doesn't know {cmd!r}."}}}
        try:
            return {"protocol": PROTOCOL, "result": fn(args)}
        except Exception as e:
            return {"protocol": PROTOCOL, "result": {"error": {"code": "internal",
                    "message": f"{type(e).__name__}: {e}"[:400]}}}

    def _serve(self, conn):
        try:
            req = conn.recv()
            if isinstance(req, dict) and req.get("cmd") == "follow" and req.get("protocol") == PROTOCOL:
                f = _Follower(conn)
                with self._lock:          # registered with the ack queued first: nothing after it is missed
                    f.offer({"type": "following", "role": self.role})
                    self._followers.append(f)
                return            # stays open; its sender thread writes to it
            conn.send(self._reply(req))
            conn.close()
        except (OSError, EOFError, ValueError):
            try:
                conn.close()
            except OSError:
                pass


def _connect():
    """Client connection, or None when no owner. Raises ServiceError on a bad key."""
    try:
        return Client(pipe_name(), family=_FAMILY, authkey=load_key())
    except FileNotFoundError:
        return None
    except AuthenticationError:
        raise ServiceError("key_mismatch", "The running Capstan didn't accept this key "
                           "(its data folder's cli.key changed). Close and reopen Capstan.")
    except OSError as e:
        raise ServiceError("no_reply", f"Couldn't reach the running Capstan: {e}")


def request(cmd: str, args: dict | None = None, timeout: float = 5.0) -> dict | None:
    """Ask the queue owner. None if nobody owns the queue."""
    box: dict = {}

    def run():
        try:
            c = _connect()
            if c is None:
                box["none"] = True
                return
            try:
                c.send({"protocol": PROTOCOL, "cmd": cmd, "args": args or {}})
                box["reply"] = c.recv()
            finally:
                c.close()
        except ServiceError as e:
            box["err"] = e
        except (OSError, EOFError) as e:
            box["err"] = ServiceError("no_reply", f"The running Capstan hung up: {e}")

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(timeout)
    if t.is_alive():
        raise ServiceError("no_reply", f"The running Capstan didn't answer within {timeout:g} s.")
    if "err" in box:
        raise box["err"]
    if box.get("none"):
        return None
    reply = box["reply"]
    if not isinstance(reply, dict) or reply.get("protocol") != PROTOCOL or "error" in reply:
        msg = (reply.get("error") or {}).get("message") if isinstance(reply, dict) else None
        raise ServiceError("protocol", msg or "The running Capstan speaks a different version. Update both.")
    return reply["result"]


def follow(timeout: float = 5.0) -> Iterator[dict]:
    """Every event the owner broadcasts, starting with {"type": "following"}, until it stops."""
    box: dict = {}

    def run():
        try:
            box["c"] = _connect()
        except ServiceError as e:
            box["err"] = e

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(timeout)
    if t.is_alive():
        raise ServiceError("no_reply", f"The running Capstan didn't answer within {timeout:g} s.")
    if "err" in box:
        raise box["err"]
    c = box.get("c")
    if c is None:
        return
    try:
        c.send({"protocol": PROTOCOL, "cmd": "follow", "args": {}})
        while True:
            try:
                yield c.recv()
            except (EOFError, OSError):
                return
    finally:
        try:
            c.close()
        except OSError:
            pass
