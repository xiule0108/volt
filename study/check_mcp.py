import asyncio
from importlib.metadata import version
import json
from pathlib import Path
import sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def test():
    server=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path(__file__).resolve().with_name("volt_mcp.py")
    async with stdio_client(StdioServerParameters(command=sys.executable,args=["-B",str(server)])) as (reader,writer):
        async with ClientSession(reader,writer) as client:
            await client.initialize()
            tools=await client.list_tools()
            assert {"list_grids","evaluate_grid"}<={t.name for t in tools.tools}
            assert "market.json" in str((await client.call_tool("list_grids",{})).content)
            for k,expected in ((1,18000),(2,12000)):
                response=await client.call_tool("evaluate_grid",{"case":"market.json","operation":"dcopf","line_factor":k})
                assert not response.isError,response
                row=json.loads(response.content[0].text)
                assert abs(row["result"]["cost_per_hour"]-expected)<0.0001
            for args in (dict(case="../secret",operation="fault"),dict(case="market.json",operation="opf",load_factor=-1)):
                assert (await client.call_tool("evaluate_grid",args)).isError
            print(json.dumps(dict(client="mcp",version=version("mcp"),tools=len(tools.tools),
                                  price_scenarios=2,negative_cases=2)))
asyncio.run(test())
