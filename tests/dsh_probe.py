"""用隔离 DSH、合成工具结果及本地模拟模型核查两轮真实 HTTP 请求。"""

import json
import os
import pathlib
import subprocess
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from test_review import Review, approval
import threading
from contextlib import contextmanager


@contextmanager
def serving(server):
    with server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield server
        finally:
            server.shutdown()


class Receiver(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if getattr(self.server, "native", False):
            assert self.headers.get("x-api-key") == "dedicated"
        self.server.received.append(data)
        print("received", len(self.server.received), flush=True)
        n = len(self.server.received)
        done = n > 1
        tool = "data_expert_exec"
        output = "OK"
        if n == 2 and not self.server.cached:
            assert (
                not data.get("tools")
                and len(data["messages"]) == 1
                and "executive_summary" not in str(data["messages"])
            )
            output = json.dumps(dict(assessment=self.server.reply["assessment"]))
        if n == 3:
            assert (
                not data.get("tools")
                and len(data["messages"]) == 1
                and "executive_summary" in str(data["messages"])
            )
            output = json.dumps(self.server.reply)

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()

        def emit(event, **fields):
            payload = json.dumps(dict(type=event, **fields))
            self.wfile.write(f"event: {event}\ndata: {payload}\n\n".encode())

        emit(
            "message_start",
            message={
                "id": "msg_" + str(len(self.server.received)),
                "type": "message",
                "role": "assistant",
                "model": "deepseek-flash",
                "content": [],
                "usage": {"input_tokens": 12, "output_tokens": 0},
            },
        )
        emit(
            "content_block_start",
            index=0,
            content_block={"type": "text", "text": ""}
            if done
            else {"type": "tool_use", "name": tool, "id": "toolu_001", "input": {}},
        )
        emit(
            "content_block_delta",
            index=0,
            delta={"type": "text_delta", "text": output}
            if done
            else {
                "type": "input_json_delta",
                "partial_json": json.dumps(
                    dict(command="review", args=["--run-dir", str(self.server.run)])
                ),
            },
        )
        emit("content_block_stop", index=0)
        emit(
            "message_delta",
            delta={
                "stop_reason": "end_turn" if done else "tool_use",
                "stop_sequence": None,
            },
            usage={"output_tokens": 10},
        )
        emit("message_stop")


def main():
    dsh = os.environ.get(
        "DSH_BIN",
        "/Applications/DeepSeek Harness.app/Contents/Resources/runtime/cli/bin/dsh",
    )
    with (
        tempfile.TemporaryDirectory() as tmp,
        serving(ThreadingHTTPServer(("127.0.0.1", 0), Receiver)) as up,
    ):
        up.received = []
        root = "http://127.0.0.1:" + str(up.server_port)
        path = pathlib.Path(tmp) / "patch.yml"
        path.write_text(
            json.dumps(
                [
                    {"id": "session-title-llm", "disabled": True},
                    {"id": "session-telemetry-otel", "disabled": True},
                    {"id": "llm-deepseek", "config": {"baseURL": root}},
                    {
                        "insert": [
                            dict(
                                id="data-expert",
                                name=str(
                                    pathlib.Path.cwd() / "plugins/data-expert/index.js"
                                ),
                                config=dict(pythonBin=sys.executable),
                            )
                        ]
                    },
                ]
            )
        )
        case = Review("test_budget")
        case.setUp()
        case.prepare()
        up.run = case.run
        up.reply = approval(case.run)
        env = {
            **{
                k: os.environ[k]
                for k in ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT")
                if k in os.environ
            },
            "TEMP": tmp,
            "TMP": tmp,
            "PYTHONUTF8": "1",
            "HOME": tmp,
            "USERPROFILE": tmp,
            "DSH_HOME": str(path.parent / ".dsh"),
            "PATH": os.environ["PATH"],
            "DEEPSEEK_API_KEY": "synthetic",
            "DEEPSEEK_BASE_URL": root,
            "DSH_TELEMETRY_OTLP_URL": root + "/disabled",
            "PYTHONPATH": str(pathlib.Path.cwd()),
        }
        for scenario in ("pass", "cached", "block", "repaired", "block", "repeat"):
            up.received = []
            blocked = scenario in ("block", "repeat")
            if blocked:
                case.report("利润下降，原因是客户流失")
            elif scenario == "repaired":
                case.report()
            up.reply = approval(case.run)
            if blocked:
                next(
                    row
                    for row in up.reply["checks"]
                    if row["id"] == "executive_summary"
                ).update(
                    result="issue",
                    basis="收入不代表利润",
                    kind="unsupported",
                    stage="G4",
                    impact="误导决策",
                )
            up.cached = scenario == "cached"
            subprocess.run(
                [dsh, "headless", "--patch", str(path), "-"],
                env=env,
                cwd=tmp,
                input="review",
                stdout=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                timeout=35,
                check=True,
            )
            assert len(up.received) == (2 if up.cached else 4), scenario
            history = json.loads((case.run / "run_meta.json").read_text())["reviews"]
            assert history[-1]["status"] == ("BLOCK" if blocked else "PASS"), scenario
            if up.cached:
                assert len(history) == 1
            if scenario == "repeat":
                assert history[-1]["stop"] == "no_progress"
            print(scenario, history[-1]["status"])
        case.doCleanups()


if not __debug__:
    raise SystemExit("E2E requires Python assertions. Disable -O and PYTHONOPTIMIZE.")

if __name__ == "__main__":
    main()
