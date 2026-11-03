"""Bounded in-memory event history; disk errors never stop the flight loop."""
import collections
import json
import os
import shutil
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path


class Journal:
    def __init__(self, directory, max_bytes=128*1024*1024, min_free_bytes=256*1024*1024):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.session = uuid.uuid4().hex
        self.path = self.directory / (self.session+'.jsonl')
        self.events = collections.deque(maxlen=1000)
        self.queue = collections.deque(maxlen=256)
        self.sequence = 0
        self.max_bytes, self.min_free_bytes = max_bytes, min_free_bytes
        self.error = None
        self.inject_full=False
        self.lock = threading.RLock()
        self.wake = threading.Event()
        self.active = True
        self.writer = threading.Thread(target=self._write_loop, daemon=True, name='journal-writer')
        self.writer.start()

    def add(self, kind, **data):
        with self.lock:
            self.sequence += 1
            event = dict(sequence=self.sequence, session_id=self.session, type=kind,
                         monotonic_s=time.monotonic(), clock_domain='process_monotonic',
                         wall_time=datetime.now(timezone.utc).isoformat(), **data)
            self.events.append(event)
            if len(self.queue) == self.queue.maxlen:
                self.error = 'Journal queue overflow; disk recording stopped'
            if not self.error:
                self.queue.append(event)
        self.wake.set()
        return event

    def _write_loop(self):
        written = 0
        checked_at = 0
        total_bytes = 0
        try:
            with self.path.open('x', encoding='utf-8') as stream:
                os.chmod(self.path, 0o600)
                while self.active or self.queue:
                    with self.lock:
                        batch = list(self.queue)
                        self.queue.clear()
                    if batch and not self.error:
                        payload = ''.join(json.dumps(event, allow_nan=False)+'\n' for event in batch)
                        if time.monotonic()-checked_at > 5:
                            total_bytes = sum(p.stat().st_size for p in self.directory.glob('*.jsonl') if p.is_file())
                            checked_at = time.monotonic()
                        if written+len(payload.encode()) > self.max_bytes or total_bytes > self.max_bytes*2 or shutil.disk_usage(self.directory).free < self.min_free_bytes:
                            self.error = 'Storage limit reached; journal recording stopped'
                        else:
                            if self.inject_full:
                                # /dev/full produces a real OS ENOSPC without filling a user disk.
                                with open('/dev/full','wb',buffering=0) as full:
                                    full.write(payload.encode())
                            stream.write(payload)
                            stream.flush()
                            written += len(payload.encode())
                    if not batch:
                        self.wake.wait(.25)
                        self.wake.clear()
        except (OSError, ValueError) as exc:
            self.error = 'Journal unavailable: '+str(exc)

    def since(self, sequence=0):
        with self.lock:
            return [dict(event) for event in self.events if event['sequence'] > sequence]

    def close(self):
        self.active = False
        self.wake.set()
        self.writer.join(timeout=3)
