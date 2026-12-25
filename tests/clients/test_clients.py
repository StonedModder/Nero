"""Two local MCP client runs. No account configuration or model calls."""
import asyncio
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
ARGS = ['-I', '-B', str(ROOT / 'mcp/server.py')]
NAMES = ('doctor', 'capabilities', 'status', 'capture', 'input', 'logs')


async def exercise(session):
    tools = await session.list_tools()
    names = sorted(t.name for t in tools.tools)
    if names != sorted(NAMES):
        raise ValueError('Unexpected tools')
    output = {}
    for name in NAMES:
        args = {'button': 'cross', 'scope': 'paired_app'} if name == 'input' else {}
        result = await session.call_tool(name, args)
        if len(result.content) != 1 or result.content[0].type != 'text':
            raise ValueError('Unexpected result type')
        record = json.loads(result.content[0].text)
        if name in ('doctor', 'capabilities'):
            if (result.is_error or record.get('ok') is not True or record.get('paired') is not False
                    or record.get('capabilities') != [] or record.get('input_scope') != 'paired_app'):
                raise ValueError('Standalone service must not claim a device')
        elif (not result.is_error or record.get('ok') is not False
              or record.get('error') != 'disconnected' or record.get('reason') != 'no_adapter'
              or record.get('connection_scope') != 'this_server'):
            raise ValueError('Standalone action did not identify the missing local adapter')
        output[name] = record
    return output


async def hermes():
    from tools.mcp.connection import MCPServerTask
    client = MCPServerTask('nero-local-check')
    try:
        await client.start({'command': sys.executable, 'args': ARGS, 'timeout': 10})
        if client.session is None:
            raise RuntimeError('Hermes session unavailable')
        return await exercise(client.session)
    finally:
        await client.shutdown()


async def sdk():
    from mcp import StdioServerParameters
    from mcp.client.session import ClientSession
    from mcp.client.stdio import stdio_client
    server = StdioServerParameters(command=sys.executable, args=ARGS)
    async with stdio_client(server) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            info = await session.initialize()
            if info.server_info.name != 'nero-host':
                raise ValueError('Unexpected server')
            return await exercise(session)


def results():
    first = asyncio.run(asyncio.wait_for(hermes(), 40))
    second = asyncio.run(asyncio.wait_for(sdk(), 40))
    if first != second:
        raise ValueError('Client results disagree')
    return {'clients': ['Hermes MCPServerTask', 'Python MCP ClientSession'], 'mcp': version('mcp'),
            'server': sha256((ROOT/'mcp/server.py').read_bytes()).hexdigest(), 'calls_each': len(first),
            'results': {k: v.get('error', 'ok') for k,v in first.items()}, 'paired': first['doctor']['paired']}


class GuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import compare
        cls.reader = compare

    def test_unexpected_tool(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        fake = AsyncMock()
        fake.list_tools.return_value = SimpleNamespace(tools=[SimpleNamespace(name='unknown')])
        with self.assertRaisesRegex(ValueError, 'Unexpected tools'):
            asyncio.run(exercise(fake))
        fake.call_tool.assert_not_called()

    def test_false_pairing(self):
        from types import SimpleNamespace as Obj
        from unittest.mock import AsyncMock
        fake = AsyncMock()
        fake.list_tools.return_value = Obj(tools=[Obj(name=n) for n in NAMES])
        fake.call_tool.return_value = Obj(content=[Obj(type='text', text='{"ok":true,"paired":true}')], is_error=False)
        with self.assertRaisesRegex(ValueError, 'claim a device'):
            asyncio.run(exercise(fake))

    def test_invalid_log(self):
        c = self.reader
        records = [dict(build='a'*16, event=v, scene='menu', ms=0, frame=0, beat=0,
                        fps=0, background=0, counter=0, stars=0) for v in c.EVENTS]
        def parse():
            return c.log_records('\n'.join(map(json.dumps, records)), 'a'*16)
        self.assertEqual(parse(), records)
        for key, value in [('event','unexpected'), ('unused','hidden'), ('ms',False), ('counter',-1)]:
            original = records[0].copy()
            records[0][key] = value
            with self.assertRaises(ValueError):
                parse()
            records[0] = original

    def test_corrupt_picture(self):
        from types import SimpleNamespace
        c = self.reader
        f = SimpleNamespace(width=3, height=2, rgb=bytes(range(18)))
        b = c.png(f)
        c.validate_picture(b, f)
        for bad in (b[:-1], b[:41]+bytes([b[41]^1])+b[42:], b[::-1]):
            with self.assertRaises(ValueError):
                c.validate_picture(bad, f)

    def test_unknown_digit(self):
        from types import SimpleNamespace
        with self.assertRaises(ValueError):
            self.reader.digit(SimpleNamespace(pixel=lambda x,y:(0,0,0)),0,0)

    def test_sizes(self):
        self.assertEqual(self.reader.costs(100,20)['reduction_pct'],80)
        with self.assertRaises(ValueError):
            self.reader.costs(0,0)


if __name__ == '__main__':
    print(json.dumps(results(), sort_keys=True))