"""Offline provider-shaped responses; zero provider network access."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lexagent.config import Settings
from lexagent.db import Database
from lexagent.model_router import ModelRouter
from lexagent.cloud_worker import run_agent_step


class EmptyModelOutputTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.settings = Settings(data_dir=Path(temp.name), gemini_api_key="fixture",
                                 free_tier_only=True, daily_token_cap=12000)
        self.db = Database(self.settings.db_path)

    async def complete(self, transport, **kwargs):
        router = ModelRouter(self.settings, self.db, custom_transport=transport)
        return await router.complete(capability="complex", system_prompt="sys", user_prompt="test",
            agent_id="chief-supervisor", max_tokens=220, retries_per_provider=0, **kwargs)

    async def test_empty_response_uses_budgeted_fallback(self):
        calls = []
        async def transport(spec, *args):
            calls.append(spec.id)
            if len(calls) == 1:
                return {"text": "  ", "tokens_in": 10, "tokens_out": 220}
            return {"text": "verified answer", "tokens_in": 10, "tokens_out": 5}
        result = await self.complete(transport)
        self.assertTrue(result.ok)
        self.assertEqual(result.text, "verified answer")
        self.assertEqual(calls, ["gemini-hydrogen", "gemini-flash"])
        rows = self.db.query_all("SELECT status,tokens_out FROM usage_ledger ORDER BY id")
        self.assertEqual(rows, [{"status":"error","tokens_out":220},{"status":"ok","tokens_out":5}])

    async def test_all_empty_responses_fail(self):
        async def transport(*args):
            return {"text": "", "tokens_in": 10, "tokens_out": 0}
        result = await self.complete(transport)
        self.assertFalse(result.ok)
        self.assertEqual(result.inference_type, "error")
        self.assertTrue(result.attempts)
        self.assertTrue(all(not a["ok"] for a in result.attempts))

    async def test_truncated_partial_text_is_not_success(self):
        async def transport(spec, *args):
            if spec.id == "gemini-hydrogen":
                return {"text":"incomplete", "finish_reason":"MAX_TOKENS", "tokens_in":10,"tokens_out":220}
            return {"text":"complete","finish_reason":"STOP","tokens_in":10,"tokens_out":5}
        result = await self.complete(transport)
        self.assertEqual(result.text, "complete")

    async def test_retry_cannot_bypass_request_cap(self):
        from dataclasses import replace
        self.settings = replace(self.settings, daily_request_cap=1)
        calls = []
        async def transport(spec, *args):
            calls.append(spec.id)
            return {"text":"", "tokens_in":10, "tokens_out":0}
        result = await self.complete(transport)
        self.assertFalse(result.ok)
        self.assertEqual(result.inference_type,"blocked_quota")
        self.assertEqual(len(calls),1)

    async def test_cloud_specialist_hydrogen_only_gets_bounded_extra_output(self):
        calls=[]
        async def transport(spec, _sys, _usr, maximum):
            calls.append((spec.id,maximum))
            return {"text":"" if spec.id=="gemini-hydrogen" else "complete",
                    "tokens_in":10, "tokens_out":10}
        router=ModelRouter(self.settings,self.db,custom_transport=transport)
        async def context(*args):
            return {"tool_calls":[{"tool":"fixture","ok":True}],"evidence":{}}
        with patch("lexagent.cloud_worker._gather_specialist_context",context):
            result=await run_agent_step({"router":router},"chief-supervisor","Audit local test",
                run_id="fixture",max_tokens=220,use_llm=True)
        self.assertTrue(result["ok"])
        self.assertEqual(calls,[("gemini-hydrogen",768),("gemini-flash",220)])

    async def test_gemini_parser_uses_visible_parts_and_accounts_thinking(self):
        import httpx
        router=ModelRouter(self.settings,self.db)
        router.shared_reserve=lambda _:True
        class Client:
            async def __aenter__(self): return self
            async def __aexit__(self,*args): pass
            async def post(self,*args,**kwargs):
                return httpx.Response(200,request=httpx.Request("POST","https://fixture.invalid"),
                    json={"candidates":[{"finishReason":"STOP","content":{"parts":[
                        {"text":"hidden thought","thought":True},{"text":"visible "},{"text":"answer"}]}}],
                          "usageMetadata":{"promptTokenCount":20,"candidatesTokenCount":7,"thoughtsTokenCount":90}})
        with patch("lexagent.model_router.httpx.AsyncClient",return_value=Client()):
            raw=await router._default_http_call(router.providers[0],"sys","test",220)
        self.assertEqual(raw["text"],"visible answer")
        self.assertEqual(raw["tokens_out"],97)
