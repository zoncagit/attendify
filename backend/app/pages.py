"""The frontend: its files, and the service worker that keeps them on the device."""
import hashlib
import json
from functools import lru_cache

from fastapi import APIRouter, Response
from fastapi.staticfiles import StaticFiles

from app.config import BACKEND_DIR, get_settings

FRONTEND = BACKEND_DIR / "frontend"
ALL_CHANGES = "no-cache"  # check with the server whether a file has changed

# While developing, changes have to show up at once.
NO_WORKER = """self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (event) => event.waitUntil((async () => {
  await Promise.all((await caches.keys()).map((name) => caches.delete(name)));
  await self.registration.unregister();
})()));
"""

router = APIRouter(include_in_schema=False)


@lru_cache
def _worker() -> str:
    paths = sorted(p for p in FRONTEND.rglob("*") if p.is_file() and not p.name.startswith((".", "LICENSE")))
    version = hashlib.sha256()
    for path in paths:
        version.update(path.read_bytes())
    files = ["/" + p.relative_to(FRONTEND).as_posix() for p in paths]
    source = (BACKEND_DIR / "app/sw.js").read_text(encoding="utf-8")
    return source.replace("__VERSION__", version.hexdigest()[:12]).replace("__FILES__", json.dumps(files))


@router.get("/sw.js")
def service_worker():
    script = _worker() if get_settings().environment == "production" else NO_WORKER
    return Response(script, media_type="text/javascript", headers={"Cache-Control": ALL_CHANGES})


class Pages(StaticFiles):
    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = ALL_CHANGES
        return response
