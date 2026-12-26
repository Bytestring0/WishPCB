"""Launch an actual stdio subprocess with the optional MCP SDK."""
import importlib.util
from pathlib import Path
import sys
import os
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(importlib.util.find_spec("mcp"), "install requirements-mcp.txt")
class StdioTests(unittest.IsolatedAsyncioTestCase):
    async def test_review_session(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        with tempfile.TemporaryDirectory() as tmp:
            server = StdioServerParameters(command=sys.executable, cwd=tmp, args=[
                str(ROOT / "wishpcb_stdio.py"), "--source", str(ROOT / "docs/evidence/segment/before.json"),
                "--candidate", str(ROOT / "docs/evidence/segment/after.json"), "--jobs", tmp])
            async with stdio_client(server) as (r, w), ClientSession(r, w) as client:
                await client.initialize()
                tools = (await client.list_tools()).tools
                self.assertEqual({t.name for t in tools}, {
                    "list_targets", "plan_width", "complete_width", "job_status", "compare_width"})
                for t in tools:
                    self.assertFalse({"source","path","candidate","apply","wish"} &
                                     set(t.inputSchema["properties"]))

                async def invoke(name, **kwargs):
                    result = await client.call_tool(name, arguments=kwargs)
                    self.assertFalse(result.isError, result.content)
                    return result.structuredContent

                targets = await invoke("list_targets")
                segment = "e9b7779281805de9"
                self.assertIn(segment, {t["segment"] for t in targets["tracks"]})
                task = await invoke("plan_width", segment=segment)
                self.assertEqual(task["state"], "waiting_input")
                job = task["job_id"]
                result = await invoke("complete_width", job_id=job, width="16mil")
                self.assertEqual(result["plan"]["write_count"], 1)
                self.assertEqual(result["plan"]["revision"], targets["revision"])
                self.assertTrue((await client.call_tool("complete_width", arguments={
                    "job_id":job, "width":"18mil"})).isError)
                self.assertTrue((await client.call_tool("job_status", arguments={
                    "job_id":"../other"})).isError)
                self.assertEqual((await invoke("compare_width", job_id=job))["state"], "compared")
                status = await invoke("job_status", job_id=job)
                self.assertEqual(status["result"]["protected_tracks"], 8)
                self.assertNotIn(tmp, str(status))
                self.assertFalse((Path(tmp) / job / "candidate").exists())

    @unittest.skipUnless(os.getenv("WISH_TEST_EPRJ3"), "requires local WishPCB case 01")
    async def test_live_project_preview(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        from wishpcb.jobs import fingerprint

        source = Path(os.environ["WISH_TEST_EPRJ3"]).resolve(strict=True)
        baseline = fingerprint(source)
        with tempfile.TemporaryDirectory() as tmp:
            server = StdioServerParameters(command=sys.executable, cwd=str(ROOT), args=[
                "-m", "wishpcb.mcp_server", "--source", str(source), "--jobs", tmp])
            async with stdio_client(server) as (r, w), ClientSession(r, w) as client:
                await client.initialize()
                self.assertEqual({t.name for t in (await client.list_tools()).tools},
                                 {"list_targets", "plan_width", "complete_width", "job_status"})
                result = await client.call_tool("list_targets", arguments={})
                self.assertFalse(result.isError, result.content)
                self.assertEqual(result.structuredContent["total"], 9)
                response = await client.call_tool("plan_width", arguments={"net":"MID","width":"16mil"})
                self.assertFalse(response.isError, response.content)
                task = response.structuredContent
                self.assertEqual(task["state"], "planned", task)
                self.assertEqual(task["plan"]["write_count"], 3)
                self.assertEqual(task["plan"]["revision"], result.structuredContent["revision"])
                self.assertFalse((Path(tmp) / task["job_id"] / "candidate").exists())
        self.assertEqual(fingerprint(source), baseline)
