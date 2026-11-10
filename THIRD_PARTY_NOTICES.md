# Third-party notices

statusdots itself is under the [MIT license](LICENSE). These third-party works are shipped with it or used by it.

## Shipped in this repository

| Work | Where | License |
|---|---|---|
| [Feather icons](https://github.com/feathericons/feather) | `statusdots/web/vendor/feather.min.js` | MIT, see `statusdots/web/vendor/feather-LICENSE.txt` |
| [Simple Icons](https://github.com/simple-icons/simple-icons) (Proxmox and Syncthing logos) | `statusdots/web/grandes-icones.js` | CC0 1.0 |
| [Lucide](https://github.com/lucide-icons/lucide) (backup icon) | `statusdots/web/grandes-icones.js` | ISC, text below |

Proxmox and Syncthing are trademarks of their respective owners. statusdots is not affiliated with them.

### Lucide license

ISC License

Copyright (c) for portions of Lucide are held by Cole Bemis 2013-2022 as part of Feather (MIT). All other copyright (c) for Lucide are held by Lucide Contributors 2022.

Permission to use, copy, modify, and/or distribute this software for any purpose with or without fee is hereby granted, provided that the above copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.

## Installed separately

The optional `windows` extra installs [pystray](https://github.com/moses-palmer/pystray), [Pillow](https://github.com/python-pillow/Pillow) and [pywebview](https://github.com/r0x0r/pywebview). They are not shipped here and keep their own licenses.

## Online services

The new tab page can call these services, each under its own terms:

- [Open-Meteo](https://open-meteo.com/) for the weather. Its data is under CC BY 4.0.
- [Unsplash](https://unsplash.com/) for background photos, with your own access key. Photo credits are shown on the page.
- Bing, for the photo of the day.

## Inspiration

The new tab page reproduces features of [Tabliss](https://github.com/joelshepherd/tabliss), and its default Unsplash collection is the one Tabliss uses. statusdots contains no Tabliss code.
