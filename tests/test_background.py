import asyncio
from unittest.mock import AsyncMock, patch
import pytest
from human_browser.browser import HumanBrowser
from human_browser.config import load_config


def test_background_attach_does_not_raise_window():
    async def check(background):
        browser = HumanBrowser(load_config(overrides={'chrome': {'background': background}}))
        browser.tabs = AsyncMock(return_value=[{'id': 'tab', 'webSocketDebuggerUrl': 'ws://local'}])
        session = AsyncMock()
        with patch('human_browser.browser.CDPSession', return_value=session):
            await browser.attach('tab')
        methods = [call.args[0] for call in session.send.call_args_list]
        assert 'Page.enable' in methods
        assert ('Page.bringToFront' in methods) is (not background)
    asyncio.run(check(True))
    asyncio.run(check(False))


def test_new_target_is_created_in_background():
    async def check():
        browser = HumanBrowser(load_config())
        browser._http = AsyncMock(return_value={'webSocketDebuggerUrl': 'ws://local'})
        session = AsyncMock()
        session.send.return_value = {'targetId': 'new'}
        with patch('human_browser.browser.CDPSession', return_value=session):
            assert await browser._create_tab() == {'id': 'new'}
        session.send.assert_awaited_once_with('Target.createTarget', url='about:blank', background=True)
        session.close.assert_awaited_once()
    asyncio.run(check())


@pytest.mark.parametrize('binary,app', [
    ('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', '/Applications/Google Chrome.app'),
    ('/Applications/Human Browser.app/Contents/MacOS/Google Chrome', '/Applications/Human Browser.app'),
])
def test_macos_cold_launch_uses_background_app_launch(binary, app):
    async def check():
        browser = HumanBrowser(load_config(overrides={'chrome': {'binary': binary, 'port': 0}}))
        browser.is_up = AsyncMock(return_value=False)
        browser._bootstrap = AsyncMock(return_value=True)
        with patch('human_browser.browser.free_loopback_port', return_value=49123), patch('human_browser.browser.chrome_binary', return_value=binary), patch('human_browser.browser.subprocess.Popen') as popen, patch('human_browser.browser.sys.platform', 'darwin'):
            assert await browser.ensure_chrome() == 'launched'
        args = popen.call_args.args[0]
        assert args[:5] == ['/usr/bin/open', '-g', '-n', '-a', app]
        assert any(a.startswith('--remote-debugging-port=') and a != '--remote-debugging-port=0' for a in args)
    asyncio.run(check())
