"""Independent observations: timed wait samples and per-link TCP payload counts."""
from contextlib import contextmanager
from select import select
import socket
import socketserver
import threading
import time


class Relay(socketserver.BaseRequestHandler):
    def handle(self):
        client = self.request
        with socket.create_connection(("127.0.0.1", self.server.target)) as upstream:
            peers = {client: upstream, upstream: client}
            for s in peers:
                s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            try:
                while True:
                    for s in select(list(peers), [], [])[0]:
                        data = s.recv(65536)
                        if not data:
                            return
                        # The observation window opens only after authentication and warm-up.
                        window = self.server.window
                        if window is not None:
                            if s is upstream:
                                window["down"] += len(data)
                            else:
                                window["up"].extend(data)
                        peers[s].sendall(data)
            except ConnectionError:
                return


@contextmanager
def relay(port, target):
    with socketserver.ThreadingTCPServer(("127.0.0.1", port), Relay) as srv:
        srv.daemon_threads = True
        srv.target = target
        srv.window = None
        thread = threading.Thread(target=srv.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            yield srv
        finally:
            srv.shutdown()
            thread.join()


def traffic(db, sql, expected, links, size):
    if db.execute(sql).fetchall() != expected:
        raise ValueError("Relay warm-up mismatch")
    for srv in links:
        srv.window = {"up": bytearray(), "down": 0}
    if db.execute(sql).fetchall() != expected:
        raise ValueError("Relay result mismatch")
    for shard, srv in enumerate(links, 1):
        data, srv.window = srv.window, None
        # libpq sends unencrypted FETCH commands here; this is not a packet count.
        count = data["up"].count(f"FETCH {size} FROM ".encode("ascii"))
        if not count:
            raise ValueError("Missing FETCH; check postgres_fdw version and SSL settings")
        yield shard, count, len(data["up"]), data["down"]


def sample(db, observer, sql, expected, repeats=3):
    pid = db.info.backend_pid
    records = []
    done = threading.Event()
    start = time.perf_counter()

    def watch():
        while not done.is_set():
            state, kind, event = observer.execute(
                "SELECT state, wait_event_type, wait_event FROM pg_stat_activity WHERE pid=%s",
                (pid,)).fetchone()
            if state == "active":
                records.append((round((time.perf_counter() - start) * 1000, 3),
                                kind or "not_waiting", event or "none"))
            done.wait(0.001)

    thread = threading.Thread(target=watch)
    thread.start()
    try:
        for _ in range(repeats):
            if db.execute(sql).fetchall() != expected:
                raise ValueError("Sampling result mismatch")
    finally:
        done.set()
        thread.join()
    if not records:
        raise ValueError("No active samples")
    return records
