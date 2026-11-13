"""Task list of the new tab page (taken from the Tabliss widget).

A task: {id, text, done}. Done tasks are kept; the page hides them by default.
Storage: tasks.json in the data folder of the service.
"""
import json
import threading
import uuid


def _own(text):
    return " ".join(str(text).split())[:300]


class Tasks:
    def __init__(self, file):
        self.file = file
        self.lock = threading.Lock()

    def list(self):
        try:
            tasks = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return [{"done": False, **t} for t in tasks]

    def _write(self, tasks):
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(tasks, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.file)
        return tasks

    def add(self, text):
        with self.lock:
            tasks = self.list()
            if _own(text):
                tasks.append({"id": uuid.uuid4().hex[:12], "text": _own(text), "done": False})
            return self._write(tasks)

    def modify(self, ident, text=None, done=None):
        """Empty text: the task is deleted (as in Tabliss)."""
        with self.lock:
            tasks = []
            for t in self.list():
                if t["id"] == ident:
                    if text is not None:
                        t["text"] = _own(text)
                    if done is not None:
                        t["done"] = bool(done)
                    if not t["text"]:
                        continue
                tasks.append(t)
            return self._write(tasks)

    def delete(self, ident):
        with self.lock:
            return self._write([t for t in self.list() if t["id"] != ident])
