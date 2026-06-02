"""
Regression test for the SPA deep-link fallback (api.main.SPAStaticFiles).

Plain StaticFiles(html=True) 404s on any path that isn't a real file, which
breaks hard loads / refreshes / new-tab opens of client-side routes like
/privacy and /login. SPAStaticFiles must fall back to index.html on 404 while
still serving real files and re-raising non-404 errors.
"""

import asyncio
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from starlette.exceptions import HTTPException as StarletteHTTPException

sys.path.insert(0, str(Path(__file__).parent.parent))

from api.main import SPAStaticFiles


def test_spa_falls_back_to_index_on_404(tmp_path):
    spa = SPAStaticFiles(directory=str(tmp_path), html=True)
    calls = []

    async def fake(path, scope):
        calls.append(path)
        if path != "index.html":
            raise StarletteHTTPException(status_code=404)
        return "INDEX_HTML"

    with patch("starlette.staticfiles.StaticFiles.get_response", side_effect=fake):
        result = asyncio.run(spa.get_response("privacy", {}))

    assert result == "INDEX_HTML"
    assert calls == ["privacy", "index.html"]   # tried path, then fell back


def test_spa_serves_real_files_unchanged(tmp_path):
    spa = SPAStaticFiles(directory=str(tmp_path), html=True)

    async def fake(path, scope):
        return f"FILE:{path}"

    with patch("starlette.staticfiles.StaticFiles.get_response", side_effect=fake):
        result = asyncio.run(spa.get_response("assets/app.js", {}))

    assert result == "FILE:assets/app.js"


def test_spa_reraises_non_404_errors(tmp_path):
    spa = SPAStaticFiles(directory=str(tmp_path), html=True)

    async def fake(path, scope):
        raise StarletteHTTPException(status_code=500)

    with patch("starlette.staticfiles.StaticFiles.get_response", side_effect=fake):
        with pytest.raises(StarletteHTTPException):
            asyncio.run(spa.get_response("x", {}))
