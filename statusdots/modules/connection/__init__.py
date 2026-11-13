"""Internet access indicator of the new tab page."""
from statusdots.registry import Route

from .service import Connection


def routes(connection):
    return [Route("GET", "/api/connection", lambda _req: connection.state())]


def create(_ctx):
    return {"routes": routes(Connection())}
