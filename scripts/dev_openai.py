"""A stand-in for the paid APIs (OpenAI and Apify) so end-to-end tests exercise the real backend
for free and deterministically. TEST ONLY.

    OPENAI_BASE_URL=http://localhost:54331/v1  APIFY_BASE_URL=http://localhost:54331
"""

import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("DEV_OPENAI_PORT", "54331"))
ANSWER = "Stub answer: the scorecard is the source for this. "
USAGE = {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20}


def instance(schema: dict, defs: dict):
    """The emptiest value that satisfies a JSON schema (what 'the model found nothing' looks like)."""
    if "$ref" in schema:
        return instance(defs[schema["$ref"].split("/")[-1]], defs)
    if "anyOf" in schema:
        if any(s.get("type") == "null" for s in schema["anyOf"]):
            return None
        return instance(schema["anyOf"][0], defs)
    if "enum" in schema:
        return schema["enum"][0]
    kind = schema.get("type")
    if kind == "object":
        return {k: instance(v, defs) for k, v in schema.get("properties", {}).items()}
    return {"array": [], "string": "", "integer": 0, "number": 0, "boolean": False}.get(kind)


class Handler(BaseHTTPRequestHandler):
    def reply(self, body: dict) -> None:
        payload = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        self.reply({"ok": True})

    def scrape(self) -> None:
        """One new Honda Civic per run (a fresh URL, so it raises a fresh alert)."""
        item = {
            "title": "2016 Honda Civic EX, clean title", "price": "9100", "year": "2016",
            "make": "Honda", "model": "Civic", "mileage": "71000", "description": "One owner.",
            "url": f"https://sfbay.craigslist.org/stub/{time.time_ns()}.html",
        }  # fmt: skip
        self.reply([item])

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        if "/run-sync-get-dataset-items" in self.path:
            return self.scrape()
        model = body.get("model", "stub")
        if self.path.endswith("/embeddings"):
            texts = body["input"] if isinstance(body["input"], list) else [body["input"]]
            data = [
                {"object": "embedding", "index": i, "embedding": [0.01] * 1536}
                for i in range(len(texts))
            ]
            return self.reply({"object": "list", "model": model, "data": data, "usage": USAGE})
        base = {"id": "stub", "created": 0, "model": model}
        if body.get("stream"):
            return self.stream(base)
        fmt = (body.get("response_format") or {}).get("json_schema", {}).get("schema")
        content = json.dumps(instance(fmt, fmt.get("$defs", {}))) if fmt else ANSWER
        message = {"role": "assistant", "content": content}
        choice = {"index": 0, "message": message, "finish_reason": "stop"}
        self.reply({**base, "object": "chat.completion", "choices": [choice], "usage": USAGE})

    def stream(self, base: dict) -> None:
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.end_headers()
        chunk = {**base, "object": "chat.completion.chunk"}
        for word in ANSWER.split(" "):
            delta = {"index": 0, "delta": {"content": word + " "}, "finish_reason": None}
            self.wfile.write(f"data: {json.dumps({**chunk, 'choices': [delta]})}\n\n".encode())
        self.wfile.write(
            f"data: {json.dumps({**chunk, 'choices': [], 'usage': USAGE})}\n\n".encode()
        )
        self.wfile.write(b"data: [DONE]\n\n")


if __name__ == "__main__":
    print(f"stub OpenAI on http://localhost:{PORT}/v1 (test only)")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
