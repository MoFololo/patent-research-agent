"""Single-worker task journal and cooperative I/O cancellation, no automatic resend."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import threading
import time
from uuid import UUID, uuid4

_local = threading.local()
TERMINAL = {'complete', 'failed', 'cancelled', 'interrupted'}


def now():
    return datetime.now(timezone.utc).isoformat()


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path.parent, 0o700)
    tmp = path.parent / (str(uuid4()) + '.tmp')
    try:
        with tmp.open('x', encoding='utf-8') as stream:
            os.chmod(tmp, 0o600)
            json.dump(value, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


class TaskStopped(RuntimeError):
    pass


class TaskJournal:
    def __init__(self, root):
        self.root = Path(root)

    def path(self, key):
        return self.root / 'tasks' / (str(UUID(str(key))) + '.json')

    def read(self, key):
        return json.loads(self.path(key).read_text())

    def save(self, row):
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.root.name == 'private':
            os.chmod(self.root, 0o700)
        atomic_json(self.path(row['id']), row)

    def rows(self):
        rows = []
        for path in (self.root / 'tasks').glob('*.json'):
            try:
                rows.append(self.read(path.stem))
            except (OSError, ValueError):
                continue
        return sorted(rows, key=lambda r: r['created_at'], reverse=True)


class TaskControl:
    def __init__(self, journal, row, timeout=600):
        self.journal, self.row = journal, row
        self.cancelled = threading.Event()
        self.deadline = time.monotonic() + timeout
        self.lock = threading.RLock()
        self.guard = None

    def update(self, **values):
        with self.lock:
            self.row.update(values, updated_at=now())
            self.journal.save(self.row)

    def check(self):
        if self.cancelled.is_set():
            raise TaskStopped('Cancelled. Already issued requests may have run; no subsequent stage was started.')
        if time.monotonic() >= self.deadline:
            raise TaskStopped('Task deadline exceeded. Saved evidence can be regenerated without search.')
        if self.guard:
            self.guard()

    def wait(self, seconds):
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            self.check()
            self.cancelled.wait(min(0.1, until - time.monotonic()))
        self.check()

    def checkpoint(self, value):
        atomic_json(self.journal.root / 'checkpoints' / (self.row['id'] + '.json'), value)
        self.update(checkpoint=True)

    @contextmanager
    def bind(self):
        previous = getattr(_local, 'control', None)
        _local.control = self
        try:
            yield
        finally:
            _local.control = previous


def current():
    return getattr(_local, 'control', None)


def check():
    if current():
        current().check()


def checkpoint(value):
    if current():
        current().checkpoint(value)


@contextmanager
def operation(kind):
    control = current()
    if control:
        control.check()
        counter = 'external_requests' if kind.startswith('external') else 'model_requests'
        with control.lock:  # several channels may run at once
            control.active = getattr(control, 'active', 0) + 1
            control.update(in_flight=kind, **{counter: control.row.get(counter, 0) + 1})
    try:
        yield
    finally:
        if control:
            with control.lock:
                control.active -= 1
                if not control.active:
                    control.update(in_flight=None)
    if control:
        control.check()


def parallel(function, items, workers, on_done=lambda index, value: None):
    """Ordered results of function(item) on a few threads that share the task's
    cancellation and deadline. The first exception stops queued items and is raised."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    items = list(items)
    if workers <= 1 or len(items) <= 1:
        results = []
        for index, item in enumerate(items):
            results.append(function(item))
            on_done(index, results[-1])
        return results
    control = current()

    def bound(item):
        if control is None:
            return function(item)
        with control.bind():
            return function(item)
    results = [None] * len(items)
    executor = ThreadPoolExecutor(max_workers=min(workers, len(items)), thread_name_prefix='patent-channel')
    try:
        futures = {executor.submit(bound, item): index for index, item in enumerate(items)}
        for future in as_completed(futures):
            index = futures[future]
            results[index] = future.result()
            on_done(index, results[index])
    except BaseException:
        executor.shutdown(wait=True, cancel_futures=True)
        raise
    executor.shutdown(wait=True)
    return results
