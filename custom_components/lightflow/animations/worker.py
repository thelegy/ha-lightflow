"""Private JSON-lines worker. Only the guest VM evaluates animation code."""

import json
import sys
import zlib
from pathlib import Path

# -I omits HA's optional dependency directory. The parent supplies its trusted path.
if __name__ == "__main__":
    sys.path.extend((sys.argv[1], str(Path(__file__).resolve().parents[1])))

import wasmtime as wasm
from quickjs_vm import VM

ROOT = Path(__file__).parent
SDK = (ROOT / "v1.js").read_bytes()
TRANSPILE = (ROOT / "transpile.js").read_text()
GUEST_ERRORS = (
    ValueError,
    KeyError,
    TypeError,
    RuntimeError,
    MemoryError,
    wasm.WasmtimeError,
)


class Guest(VM):
    def evaluate(self, code, *, module=False, string=False):
        value = self.evaluate_value(code, module)
        if module and self.call("qjs_is_promise", value):
            state = self.call("qjs_promise_state", value)
            if state == 0:
                raise ValueError("Cannot suspend collection initialization")
            if state == 2:
                raise ValueError(self.text(self.call("qjs_promise_result", value)))
        result = self.text(value) if string else None
        self.call("qjs_free_value", value)
        return result

    def load(self, code):
        self.evaluate(
            'import "lightflow/v1"; '
            "delete globalThis.Date; delete globalThis.performance; "
            "delete globalThis.Atomics; delete globalThis.SharedArrayBuffer",
            module=True,
        )
        self.evaluate(code, module=True)

    def start(self, animation, members, elapsed, counts, seed):
        self.evaluate(
            f"globalThis.__lightflow.start(...{json.dumps([animation, members, elapsed, counts, seed])})"
        )

    def advance(self, until):
        self.store.set_fuel(100_000_000)
        return json.loads(
            self.evaluate(f"globalThis.__lightflow.advance({until})", string=True)
        )

    def logs(self):
        """Bound guest diagnostics independently of the animation batch."""
        try:
            rows = json.loads(
                self.evaluate("globalThis.__lightflow.logs()", string=True)
            )
            if not isinstance(rows, list):
                return []
            # Sixteen messages plus one suppression notice per request.
            return [
                (level, at, text[:512])
                for level, at, text in rows[:17]
                if level in ("debug", "info", "warn", "error")
                and type(at) in (float, int)
                and 0 <= at <= sys.float_info.max
                and isinstance(text, str)
            ]
        except (wasm.Trap, *GUEST_ERRORS):
            # The VM may have run out of fuel. Preserve the original failure.
            return []


def main():
    runs = {}
    for line in sys.stdin:
        request = json.loads(line)
        key = request["id"]
        result = None
        try:
            if "source" in request:
                if not request.get("discover") and len(runs) >= 32:
                    raise ValueError("Too many simultaneous animations")
                # The type stripper never shares globals with the animation.
                compiler = Guest()
                try:
                    compiler.evaluate(TRANSPILE)
                    source = json.dumps(request["source"])
                    code = compiler.evaluate(f"stripTypes({source})", string=True)
                finally:
                    compiler.store.close()
                guest = runs[key] = Guest(SDK)
                guest.label = request.get("label", request.get("animation", key))
                guest.load(code)
                if request.get("discover"):
                    ids = guest.evaluate("globalThis.__lightflow.ids()", string=True)
                    result = json.loads(ids)
                else:
                    guest.start(
                        request["animation"],
                        request["members"],
                        request.get("elapsed", 0),
                        request.get("counts"),
                        zlib.crc32(key.encode()),
                    )
            if "until" in request:
                result = runs[key].advance(request["until"])
            reply = {"batch": result}
        except wasm.Trap as exc:
            reply = {
                "error": f"Animation execution stopped: {exc.message.splitlines()[-1]}"
            }
            result = None
        except GUEST_ERRORS as exc:
            reply = {"error": str(exc)[:512] or type(exc).__name__}
            result = None
        if key in runs and ("source" in request or "until" in request):
            guest = runs[key]
            if logs := guest.logs():
                reply.update(label=guest.label, logs=logs)
        if (result is None or request.get("discover")) and key in runs:
            runs.pop(key).store.close()
        print(json.dumps(reply), flush=True)


if __name__ == "__main__":
    main()
