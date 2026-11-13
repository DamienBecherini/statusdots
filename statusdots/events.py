"""Event stream of the service (SSE, GET /api/events?topics=state,tab,…): the pages receive the changes instead
of polling the service.

Each topic has a function that provides its complete state (for example "state": the one of /api/state). A
subscriber receives the state of each requested topic when it connects, then every time that content changes.
The content is compared (fingerprint, without the volatile fields such as the generation time): a signal without
a real change sends nothing, and a change that goes through no signal (dot that ages and turns grey) leaves at
the latest at the next wake-up (25 s, like the ping). No queue: a slow or reconnected subscriber receives the
current state.

Who signals: the engine after each measurement and each action ("state"), the service when the settings are
saved ("tab"), the modules for their own topics (for example "ai").

Shared conventions of the SSE streams of the project: named messages (`event:` = topic), increasing `id:`,
`retry:` given on connection, `: ping` comment after 25 s of silence, complete state on each connection.
"""
import hashlib
import json
import logging
import threading

log = logging.getLogger(__name__)
PING = 25           # seconds of silence before a ping (and re-evaluation of all topics)
MAX_SUBSCRIBERS = 20    # beyond this, refused (503): each subscriber holds a thread of the service


class EventBus:
    def __init__(self):
        self.cond = threading.Condition()
        self.sources = {}           # topic -> (provide, fields ignored in the comparison)
        self.number = 0             # increases with each signal
        self.subscribers = 0

    def topic(self, name, provide, ignore=()):
        self.sources[name] = (provide, tuple(ignore))

    def signal(self, name=None):
        """The content of a topic has (maybe) changed: wakes up the subscribers, which compare before sending."""
        with self.cond:
            self.number += 1
            self.cond.notify_all()

    def wait(self, number, delay=PING):
        """Waits for a signal later than `number` (at most `delay` s). -> (new number, signalled?)"""
        with self.cond:
            self.cond.wait_for(lambda: self.number != number, delay)
            return self.number, self.number != number

    def provide(self, name):
        provide, ignore = self.sources[name]
        d = provide()
        comparable = {k: v for k, v in d.items() if k not in ignore} if isinstance(d, dict) else d
        fingerprint = hashlib.sha1(json.dumps(comparable, sort_keys=True, ensure_ascii=False, default=str)
                                 .encode()).hexdigest()
        return d, fingerprint

    def enter(self):
        with self.cond:
            if self.subscribers >= MAX_SUBSCRIBERS:
                return False
            self.subscribers += 1
            return True

    def exit(self):
        with self.cond:
            self.subscribers -= 1


def message(event, data, number):
    return (f"id: {number}\nevent: {event}\ndata: "
            + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n\n")


def broadcast(events, topics, write, halt=None, ping=PING):
    """Loop of a subscriber: `write(text)` sends to the client (raises OSError when it has left).
    `halt` (threading.Event, optional) and `ping`: for the tests."""
    sent, id_ = {}, 0
    number = events.number
    write("retry: 5000\n\n")
    while halt is None or not halt.is_set():
        parts = []
        for s in topics:
            try:
                d, fingerprint = events.provide(s)
            except Exception:                            # a topic that fails does not cut the others
                log.exception("Flux : sujet %s indisponible", s)
                continue
            if sent.get(s) != fingerprint:
                sent[s] = fingerprint
                id_ += 1
                parts.append(message(s, d, id_))
        if parts:
            write("".join(parts))
        number, flagged = events.wait(number, ping)
        if not flagged:
            write(": ping\n\n")


def read_sse(response, receive):
    """Client side: reads an SSE stream line by line (iterable HTTP response); receive(event, JSON data) for each
    message, receive("ping", None) for each comment. Returns the advised `retry` (s) or None."""
    event, data, retry = "message", [], None
    for raw in response:
        row = raw.decode("utf-8").rstrip("\r\n")
        if not row:
            if data:
                receive(event, json.loads("\n".join(data)))
            event, data = "message", []
        elif row.startswith(":"):
            receive("ping", None)
        else:
            field, _, value = row.partition(":")
            value = value.removeprefix(" ")
            if field == "event":
                event = value
            elif field == "data":
                data.append(value)
            elif field == "retry" and value.isdigit():
                retry = int(value) / 1000
    return retry
