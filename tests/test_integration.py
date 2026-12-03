"""Интеграция: настоящий Chrome (headless, временный профиль, порт 9444) + страница-регистратор событий."""
import asyncio
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

from human_browser.browser import HumanBrowser
from human_browser.cdp import CDPError
from human_browser.config import load_config

PAGE = (Path(__file__).parent / "page.html").as_uri()


@pytest.fixture(scope="function")
def browser():
    profile = str(Path(tempfile.mkdtemp(prefix="hb-test-")).resolve())
    cfg = load_config(overrides={"chrome": {"port": 0, "profile_dir": profile, "headless": True,
                                            "window_size": [1200, 800]},
                                 "security": {"allow_file_urls": True},
                                 "typing": {"cpm": 900, "think_rate": 0},
                                 "reading": {"pause_s": [0.5, 1.0]}})
    b = HumanBrowser(cfg, seed=42)
    yield b
    subprocess.run(["pkill", "-f", f"user-data-dir={profile}"], check=False)
    shutil.rmtree(profile, ignore_errors=True)


def run(coro):
    return asyncio.run(coro)


def test_end_to_end(browser):
    b = browser

    async def scenario():
        await b.ensure_chrome()
        assert "page.html" in await b.navigate(PAGE)
        assert await b.js("navigator.webdriver") is False

        # клик в поиск + печать с опечатками + Enter
        out = await b.type_text("Молоко Простоквашино", into="Поиск товаров", submit=True)
        log = await b.js("window.log")
        assert log["submitted"] == "Молоко Простоквашино", out
        assert len(log["moves"]) > 15 and log["trusted"]
        codes = {k["key"]: k["code"] for k in log["keys"]}
        assert codes["М"] == "KeyV" and codes["о"] == "KeyJ"
        assert all(k["trusted"] for k in log["keys"])

        # нажать «В корзину» именно у молока
        await b.click(text="В корзину", near="Молоко 3,2%")
        log = await b.js("window.log")
        assert log["added"] == ["Молоко 3,2%"]
        assert log["clicks"][-1]["trusted"]

        # кнопка далеко внизу: докрутка колесом
        res = await b.click(text="Оформить заказ")
        log = await b.js("window.log")
        assert log["clicks"][-1]["id"] == "far", res
        assert log["wheels"] > 5 and await b.js("scrollY") > 1000

        # скриншот в CSS px
        img = await b.screenshot()
        assert img[:2] == b"\xff\xd8" and len(img) > 1000

        assert "Оформить" in "\n".join(await b.elements())
        assert "pause" in await b.pause()

        # clear через Cmd+A
        await b.navigate(PAGE)
        await b.type_text("abc", selector="#q")
        await b.type_text("xyz", selector="#q", clear=True)
        assert await b.js("document.querySelector('#q').value") == "xyz"

        # липкий элемент после прокрутки: кликается без бесконечной докрутки
        await b.scroll(900)
        t = asyncio.get_running_loop().time()
        await b.click(text="Корзина (0)")
        assert (await b.js("window.log"))["clicks"][-1]["text"] == "Корзина (0)"
        assert asyncio.get_running_loop().time() - t < 6

        # alert: инструменты сразу говорят про диалог (а не висят 30 с), handle_dialog закрывает
        await b.js("document.getElementById('go').onclick = () => alert('Удалить товар?'), 1")
        t = asyncio.get_running_loop().time()
        with pytest.raises(CDPError, match="Удалить товар"):
            await b.click(selector="#go")
        with pytest.raises(CDPError, match="handle_dialog"):
            await b.js("1")
        assert asyncio.get_running_loop().time() - t < 10
        assert "accepted" in await b.handle_dialog()
        assert await b.js("1 + 1") == 2
        assert await b.handle_dialog() == "no open dialogs"

        # назад по истории
        await b.navigate(PAGE + "?step=2")
        assert "step=2" not in await b.back()

        # новая вкладка сохраняет #fragment и %-кодировку
        await b.new_tab(PAGE + "?q=a%26b#frag")
        assert await b.js("location.hash") == "#frag"
        assert await b.js("new URLSearchParams(location.search).get('q')") == "a&b"

        # ошибка загрузки — исключение, а не «открыто: chrome-error://»
        with pytest.raises(RuntimeError):
            await b.navigate("http://nonexistent-host.invalid/")

    run(scenario())
