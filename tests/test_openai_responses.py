from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from acceptance_agent.planning import ModelSettings, Planner, load_settings
from acceptance_agent.schema import WorkbenchError


def _events(events: list[dict]) -> bytes:
    return "".join(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events).encode()


class OpenAIResponsesTests(unittest.IsolatedAsyncioTestCase):
    async def test_terra_sends_responses_request_and_reads_model_text_and_usage(self):
        sent = []

        async def upstream(request):
            sent.append((str(request.url), request.headers["authorization"], json.loads(request.content)))
            return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, content=_events([
                {"type": "response.output_text.delta", "delta": '{"cases":'},
                {"type": "response.output_text.delta", "delta": '[]}'},
                {"type": "response.completed", "response": {"status": "completed", "usage": {"total_tokens": 18}}},
            ]))

        metrics = []
        client = httpx.AsyncClient(transport=httpx.MockTransport(upstream))
        settings = ModelSettings(
            model="gpt-6.1-terra", base_url="https://api.openai.com/v1", api_key="fake-api-key", api_mode="responses",
        )
        with patch("acceptance_agent.planning.httpx.AsyncClient", return_value=client):
            reply = await Planner(settings, metrics).ask("生成验收计划", {"requirements": []}, "规划 R1")
        self.assertEqual(reply, {"cases": []})
        url, authorization, body = sent[0]
        self.assertEqual(url, "https://api.openai.com/v1/responses")
        self.assertEqual(authorization, "Bearer fake-api-key")
        self.assertFalse(body["store"])
        self.assertEqual(body["input"][0]["role"], "system")
        self.assertEqual(metrics[0]["tokens"], 18)
        self.assertNotIn("fake-api-key", json.dumps(metrics))

    async def test_incomplete_terra_stream_does_not_return_partial_plan(self):
        async def upstream(_request):
            return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, content=_events([
                {"type": "response.output_text.delta", "delta": '{"cases":[]}'},
                {"type": "response.incomplete", "response": {"status": "incomplete"}},
            ]))

        client = httpx.AsyncClient(transport=httpx.MockTransport(upstream))
        settings = ModelSettings(model="gpt-6.1-terra", base_url="https://api.openai.com/v1", api_mode="responses")
        with patch("acceptance_agent.planning.httpx.AsyncClient", return_value=client), self.assertRaises(WorkbenchError):
            await Planner(settings, []).ask("生成验收计划", {}, "规划 R1")

    def test_official_profile_reads_key_from_env_when_local_file_is_blank(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / ".model.json").write_text(json.dumps({
                "model": "gpt-6.1-terra", "base_url": "https://api.openai.com/v1", "api_key": "",
            }), encoding="utf-8")
            # Clearing the real process environment loses empty Git settings on Windows.
            with patch("acceptance_agent.planning.os.environ", {}):
                self.assertIsNone(load_settings(root))
                os.environ["OPENAI_API_KEY"] = "test"
                configured = load_settings(root)
                self.assertEqual(configured.api_mode, "responses")
                self.assertEqual(configured.api_key, "test")
