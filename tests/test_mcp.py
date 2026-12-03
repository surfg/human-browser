import asyncio
import sys


def test_stdio_protocol_and_default_js_restriction(tmp_path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def check():
        params = StdioServerParameters(command=sys.executable,
                                       args=['-m', 'human_browser', 'serve'],
                                       env={'HUMAN_BROWSER_HOME': str(tmp_path / 'data')})
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                names = {t.name for t in (await session.list_tools()).tools}
                assert {'open_url', 'type_text', 'screenshot', 'run_js', 'read_text'} <= names
                result = await session.call_tool('run_js', {'code': '1 + 1'})
                assert result.is_error
                assert 'disabled' in ''.join(getattr(c, 'text', '') for c in result.content)
                assert not (tmp_path / 'data').exists()
    asyncio.run(check())
