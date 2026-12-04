"""LLE-4: image requests must retain JSON masks through the native GENI protocol."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from unittest import mock

from serve import constrain
from serve.frontend import ChatTemplate
from serve.server import ByteTokenizer, Service, StrataEngine, serve

ROOT = Path(__file__).resolve().parents[1]
PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jfYQAAAAASUVORK5CYII="
SCHEMA = {"type": "object", "properties": {"n": {"type": "integer", "const": 1}},
          "required": ["n"], "additionalProperties": False}


class ImageEncoder:
    """Keep vision numerics out of a protocol test; still build real embedding files."""
    def __init__(self, directory):
        self.dir = directory
        self.rows = directory / "synthetic.sve"
        self.rows.write_bytes(b"synthetic-image-embedding-rows")
        self.calls = 0

    def encode(self, source):
        if source != PNG:
            raise AssertionError("Only the synthetic image is permitted")
        self.calls += 1
        return self.rows, 3


@unittest.skipUnless(constrain.available(), "llguidance is required")
@unittest.skipIf(os.name == "nt", "the fake native engine uses a POSIX launcher")
class ImageJSONMask(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="lle4-image-mask-")
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.commands = self.directory / "commands.jsonl"
        self.replies = self.directory / "masks.log"
        environment = mock.patch.dict(os.environ, {
            "FAKE_SCRIPT": '{"n":1}', "FAKE_SCRIPT_FILE": "",
            "FAKE_EARLY_EOS": "1", "FAKE_COMMAND_LOG": str(self.commands),
            "FAKE_LOG": str(self.replies), "STRATA_TOOL_MASK_STRICT": "1"})
        environment.start()
        self.addCleanup(environment.stop)
        executable = self.directory / "strata"
        executable.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{ROOT / "serve/fake_mask_engine.py"}" "$@"\n')
        executable.chmod(0o700)
        self.engine = StrataEngine(str(executable), ["--max-context", "8192"])
        self.addCleanup(self.engine.close)
        tokenizer = ByteTokenizer()
        self.vision = ImageEncoder(self.directory)
        self.service = Service(self.engine, tokenizer,
                               ChatTemplate(ROOT / "serve/chat_template.jinja"), vision=self.vision)
        self.service.api_monitor = True
        server = serve(self.service, port=0)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.base = f"http://127.0.0.1:{server.server_address[1]}"

    def request(self, mode, image):
        content = [{"type": "input_text", "text": 'Return exactly {"n":1}.'}]
        if image:
            content.append({"type": "input_image", "image_url": PNG})
        format_spec = {"type": mode}
        if mode == "json_schema":
            format_spec.update(name="synthetic", schema=SCHEMA, strict=True)
        body = {"model": "synthetic", "input": [{"role": "user", "content": content}],
                "text": {"format": format_spec}, "max_output_tokens": 128,
                "reasoning": {"effort": "none"}}
        request = urllib.request.Request(self.base + "/v1/responses", json.dumps(body).encode(),
                                         {"Content-Type": "application/json"})
        try:
            response = urllib.request.urlopen(request, timeout=10)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            return response.status, json.load(response)

    def assert_masked_response(self, mode, image):
        status, response = self.request(mode, image)
        commands = [json.loads(line) for line in self.commands.read_text().splitlines()]
        self.assertEqual(len(commands), 1)
        self.assertEqual(commands[0]["command"], "GENI" if image else "GEN")
        self.assertEqual(self.vision.calls, int(image))
        self.assertTrue(commands[0]["mask_requested"],
                        f"{mode} lost its mask on {commands[0]['command']}; HTTP {status}, "
                        f"error={(response.get('error') or {}).get('code')}")
        self.assertEqual(status, 200, response)
        record = self.service.api_requests[-1]
        self.assertEqual(record["response_format"], mode)
        self.assertTrue(record["constraint_used"])
        self.assertFalse(record["constraint_fallback"])
        self.assertGreater(self.replies.read_text().splitlines().count("MK"), 0)
        text = "".join(part.get("text", "") for item in response.get("output", [])
                       if item.get("type") == "message" for part in item.get("content", [])
                       if part.get("type") == "output_text")
        self.assertEqual(json.loads(text), {"n": 1})

    def test_text_json_object_blocks_early_eos(self):
        self.assert_masked_response("json_object", image=False)

    def test_text_json_schema_blocks_early_eos(self):
        self.assert_masked_response("json_schema", image=False)

    def test_image_json_object_blocks_early_eos(self):
        self.assert_masked_response("json_object", image=True)

    def test_image_json_schema_blocks_early_eos(self):
        self.assert_masked_response("json_schema", image=True)



if __name__ == "__main__":
    unittest.main()
