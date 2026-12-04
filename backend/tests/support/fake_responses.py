import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


class FakeResponsesServer:
    def __init__(self) -> None:
        self.turns: list[list[dict[str, Any]]] = []
        self.requests: list[dict[str, Any]] = []
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        assert self._server is not None
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}/v1"

    def script(self, turns: list[list[dict[str, Any]]]) -> None:
        self.turns = list(turns)

    def __enter__(self) -> "FakeResponsesServer":
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                del format, args

            def do_POST(self) -> None:
                if self.path != "/v1/responses":
                    self.send_response(404)
                    self.end_headers()
                    return
                length = int(self.headers.get("content-length", "0"))
                body = json.loads(self.rfile.read(length) or b"{}")
                outer.requests.append(body)
                turn = outer.turns.pop(0) if outer.turns else [{"type": "text", "text": "已完成。"}]
                chunks = outer._sse_chunks(turn, body)
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.send_header("cache-control", "no-cache")
                self.send_header("connection", "close")
                self.end_headers()
                for pause_seconds, chunk in chunks:
                    if pause_seconds:
                        time.sleep(pause_seconds)
                    self.wfile.write(chunk.encode("utf-8"))
                    self.wfile.flush()
                self.close_connection = True

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        del exc
        assert self._server is not None
        self._server.shutdown()
        self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=2)

    def _sse_chunks(
        self,
        turn: list[dict[str, Any]],
        request: dict[str, Any],
    ) -> list[tuple[float, str]]:
        response_id = f"resp_fake_{len(self.requests)}"
        output: list[dict[str, Any]] = []
        events: list[dict[str, Any]] = []
        sequence = 0
        output_index = 0
        text_parts: list[str] = []
        text_pause = 0.0
        for item_index, item in enumerate(turn):
            if item["type"] == "function_call":
                item_id = f"fc_fake_{len(self.requests)}_{item_index}"
                call_id = f"call_fake_{len(self.requests)}_{item_index}"
                arguments = json.dumps(item.get("arguments", {}), ensure_ascii=False)
                call_item = {
                    "id": item_id,
                    "type": "function_call",
                    "call_id": call_id,
                    "name": item["name"],
                    "arguments": "",
                    "status": "in_progress",
                }
                sequence += 1
                events.append(
                    {
                        "type": "response.output_item.added",
                        "item": call_item,
                        "output_index": output_index,
                        "sequence_number": sequence,
                    },
                )
                sequence += 1
                events.append(
                    {
                        "type": "response.function_call_arguments.delta",
                        "delta": arguments,
                        "item_id": item_id,
                        "output_index": output_index,
                        "sequence_number": sequence,
                    },
                )
                sequence += 1
                events.append(
                    {
                        "type": "response.function_call_arguments.done",
                        "arguments": arguments,
                        "item_id": item_id,
                        "output_index": output_index,
                        "sequence_number": sequence,
                    },
                )
                final_item = dict(call_item)
                final_item["arguments"] = arguments
                final_item["status"] = "completed"
                output.append(final_item)
                output_index += 1
            elif item["type"] == "text":
                text_parts.extend(item.get("chunks") or [item["text"]])
                text_pause = max(text_pause, float(item.get("pause_ms", 0)) / 1000)
        if text_parts:
            item_id = f"msg_fake_{len(self.requests)}"
            full_text = "".join(text_parts)
            for part_index, part in enumerate(text_parts):
                sequence += 1
                events.append(
                    {
                        "type": "response.output_text.delta",
                        "content_index": 0,
                        "delta": part,
                        "item_id": item_id,
                        "logprobs": [],
                        "output_index": output_index,
                        "sequence_number": sequence,
                        "_pause": text_pause if part_index > 0 else 0.0,
                    },
                )
            output.append(
                {
                    "id": item_id,
                    "type": "message",
                    "role": "assistant",
                    "status": "completed",
                    "content": [
                        {
                            "type": "output_text",
                            "text": full_text,
                            "annotations": [],
                        },
                    ],
                },
            )
        response = {
            "id": response_id,
            "object": "response",
            "created_at": int(time.time()),
            "model": request.get("model", "fake-model"),
            "output": output,
            "parallel_tool_calls": True,
            "tool_choice": "auto",
            "tools": [],
            "status": "completed",
            "usage": {
                "input_tokens": 1,
                "output_tokens": 1,
                "total_tokens": 2,
                "input_tokens_details": {"cached_tokens": 0},
                "output_tokens_details": {"reasoning_tokens": 0},
            },
        }
        sequence += 1
        events.append(
            {
                "type": "response.completed",
                "response": response,
                "sequence_number": sequence,
            },
        )
        chunks: list[tuple[float, str]] = []
        for event in events:
            pause = float(event.pop("_pause", 0.0))
            data = json.dumps(event, ensure_ascii=False)
            chunks.append((pause, f"event: {event['type']}\ndata: {data}\n\n"))
        return chunks
