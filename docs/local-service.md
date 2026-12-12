# The "local service" contract

**English** · [Français](fr/local-service.md) · [README](../README.md)

A local service is a separate program, in the language of your choice, that the new tab page starts, stops and opens. Only the service knows whether it is working. It does not depend on statusdots, and runs without it.

Current version: **contract 2** (`GET /api/health`, English fields). Contract 1 (`GET /api/sante`, French fields) is no longer read.

## On the statusdots side

```toml
[[local_service]]
id = "my-service"
name = "My service"
command = ["my-program", "serve"]      # only the commands declared here can be started
cwd = "/path/to/the/program"
port = 4500                            # also used to stop a server started in a terminal
url = "http://127.0.0.1:4500/"         # "Open" button
health = "http://127.0.0.1:4500/api/health"   # default: /api/health on the host and port of `url`
```

The « Ouvrir » (Open) button also works on a stopped service: it starts it, and the tab opens right away on a waiting page, which moves on to the service as soon as `health` answers (or says why it did not start). One click instead of two; « Lancer » (Start) and « Arrêter » (Stop) remain, to start without opening and to stop.

The health address must not count as activity for the idle stop: this is why it is separate from `url`.

## Health answer

`GET` on the `health` address, code 200, JSON object:

```json
{
  "state": "ready",
  "contract": 2,
  "service": "my-service",
  "version": "1.2.0",
  "busy": true,
  "activity": "batch 3/22",
  "remaining_work_s": 720,
  "idle": { "timeout_s": 3600, "remaining_s": null }
}
```

| Field | Required | Meaning |
|---|---|---|
| `state` | yes | `ready`, or `loading` as long as the service cannot serve yet |
| `contract` | yes | Version of the contract: 2 |
| `service` | yes | Name of the service |
| `version` | no | Version of the program |
| `busy` | yes | `true` as long as some work goes on without the user |
| `activity` | no | Short text shown by the module, for example `batch 3/22` |
| `remaining_work_s` | no | Estimated seconds before the end of the work, `null` when the service cannot estimate it |
| `idle.timeout_s` | yes | Idle delay before stopping, in seconds; 0 if the service never stops by itself |
| `idle.remaining_s` | yes | Seconds before the stop, `null` when no countdown is running |

A service without `contract` is still accepted: any 2xx answer means "ready", with no notion of being busy.

## Idle rules

1. An action of the user restarts the delay: a write request, a page load, data asked for by hand.
2. These do not count: the health check, and the regular polling of a tab left open. Each service lists its own.
3. Work in progress blocks the stop, and the delay runs from the end of the work.
4. Waiting for the user (a pause, a review) is not being busy, provided that the work can resume after a stop.
5. When the delay expires, the service stops cleanly and exits with code 0. Any other code is shown as « Erreur » (Error), with the end of the log.
6. A delay of 0 turns the automatic stop off. The delay is checked at least every 30 seconds.

When the user asks to stop a busy service, the module asks for a confirmation.

## Reference implementation

To copy into the service, without dependency. `busy` is a function of the service, and so is `timeout_s` (so that a changed setting applies at once):

```python
import time

class IdleTimer:
    def __init__(self, timeout_s, busy, clock=time.monotonic):
        self.timeout_s, self.busy, self.clock = timeout_s, busy, clock
        self.last = clock()

    def touch(self):
        self.last = self.clock()

    def expired(self) -> bool:
        if self.busy():
            self.touch()                 # the delay runs from the end of the work
            return False
        timeout = self.timeout_s()
        return timeout > 0 and self.clock() - self.last >= timeout

    def remaining_s(self):
        timeout = self.timeout_s()
        if timeout <= 0 or self.busy():
            return None
        return max(0.0, timeout - (self.clock() - self.last))
```

## Checking a service

```
python -m statusdots.check_service http://127.0.0.1:4500/api/health
```

The program checks the shape of the answer, then that the health check does not restart the delay.
