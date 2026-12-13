# Writing a module

**English** · [Français](fr/modules.md) · [README](../README.md)

A module is a folder, placed in `statusdots/modules/` or in a folder listed in the configuration:

```toml
[modules]
paths = ["/path/to/my-modules"]
```

```
my-modules/usb_disk/
  module.toml
  __init__.py
```

`module.toml`:

```toml
id = "usb_disk"
name = "USB disk"
api = 1
checks = ["usb_disk"]             # types that can be used in [[check]]
platforms = ["windows", "linux"]  # optional: windows, linux, macos
data_files = ["usb_disk.json"]    # optional: files kept in the data folder, moved with it
```

`__init__.py`:

```python
from types import SimpleNamespace

from statusdots.model import Unavailable, Result


def check(p, ctx):
    if not ctx.platform.listeners(p["port"]):
        raise Unavailable("service stopped")
    return [Result("usb_disk/main", "USB disk", "ok", "plugged in")]


def create(ctx):
    return {"checks": {"usb_disk": SimpleNamespace(check=check)}}
```

`ctx` gives: `id`, `config` (the section of the configuration named after the module), `folder` (data), `engine`, `secrets` (`ctx.secrets.read("env:NAME", p)`), `platform` and `log`.

`create` can also return:

- `routes`: a list of `statusdots.registry.Route(method, path, function, prefix=False, public=False)`. `function(request)` returns the JSON body, or `(code, body)`; `request` has `method`, `path`, `params`, `headers` and `body(maximum=4096)`. A route stays behind the Host and Origin checks and the sign-in, unless `public=True`, to keep for a route protected by a token.
- `start`: a function without argument, called once the service is running. Start threads and processes here, not in `create`.
- `stop`: `function(restarting)`, called when the service stops.

For a part in the new tab page, add a `page.js` and, if needed, a `page.css` to the folder of the module. With `page = true` in `module.toml`, the module is active as soon as the page exists.

```js
Tab.module({
  type: "example", name: "Example", sizes: [12, 40], fallback: { size: 20, settings: {} },
  render(el, settings) { el.textContent = "Hello"; },
  settings(module) { return ""; },                  // HTML of the settings panel (optional)
  input(target, module) {},                         // a field was changed (optional)
  actions: { name(button, module) {} },             // data-action buttons (optional)
  load() {}, ready() {},                            // before and after the first display (optional)
  resize: ".list",                                  // size set with the handles (optional)
});
```

With `resize`, the module is sized like the status dots: with the lock open, the handle in the middle of the right edge sets the width, and the handles in the middle of the top and bottom edges set the maximum height of the designated element (drawn by `render`), which scrolls beyond it. A double click on a handle goes back to automatic. The values go in the settings of the module (`width`, `height_max`).

A type whose module is missing keeps its place and its settings: it is simply not shown.

A check that takes over the dots of another service declares `RELAYS = True`: its results are not sent back to the server in the summary of the machine.

A module is only imported when a check of the configuration uses one of its types, when the configuration has a section named after it, or when it has a part in the new tab page (`page = true`) and that page exists. If it cannot be loaded, or if it targets another `api` or another system, its checks give a grey dot with the reason; the service and the other modules go on.

A check that raises `Unavailable` keeps its last values, which turn grey as they age.

The code (identifiers, routes, JSON fields, configuration keys, comments) is in English; the interface of statusdots, and so the texts displayed by its own modules, are in French for now.
