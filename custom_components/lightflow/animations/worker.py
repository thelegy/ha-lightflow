"""Private JSON-lines worker. Only the guest VM evaluates animation code."""

import json
import sys
from pathlib import Path
from zlib import crc32

# -I omits HA's optional dependency directory. The parent supplies its trusted path.
if __name__ == "__main__":
    sys.path.append(sys.argv[1])

import wasmtime as wasm

ROOT = Path(__file__).parent
SDK = (ROOT / "v1.js").read_bytes()
TRANSPILE = (ROOT / "transpile.js").read_text()
NAME = b"lightflow/v1\0"


class VM:
    """One bounded QuickJS heap per run, sharing the compiled Wasm module."""

    def __init__(self, module: wasm.Module, engine: wasm.Engine, *, seed: str = ""):
        # QuickJS seeds Math.random() from clock_time_get at context creation.
        # Give it a stable, synthetic timestamp in whole milliseconds, encoded
        # as WASI nanoseconds. No wall time or virtual playback time is exposed.
        self.clock_ns = (crc32(seed.encode()) * 1_000_000).to_bytes(8, "little")
        self.store = wasm.Store(engine)
        self.store.set_limits(memory_size=32 << 20)
        self.store.set_fuel(500_000_000)
        try:
            imports = [self._import(i) for i in module.imports]
            self.api = wasm.Instance(self.store, module, imports).exports(self.store)
            self.memory = self.api["memory"]
            self.call("_initialize")
            if self.call("qjs_init") != 0:
                raise RuntimeError("Cannot initialize QuickJS")
            self.call("qjs_set_module_loader", 1)
        except Exception:
            self.store.close()
            raise

    def call(self, name, *args):
        return self.api[name](self.store, *args)

    def alloc(self, data: bytes):
        ptr = self.call("malloc", len(data) + 1)
        if not ptr:
            raise MemoryError("Guest memory exhausted")
        self.memory.write(self.store, data + b"\0", ptr)
        return ptr

    def _import(self, item):
        # No WASI linker, file handles, clocks, environment or network.
        def load(name, length):
            if self.memory.read(self.store, name, name + len(NAME)) != NAME:
                return 0
            self.memory.write(self.store, len(SDK).to_bytes(4, "little"), length)
            return self.alloc(SDK)

        def normalize(base, name):
            if self.memory.read(self.store, name, name + len(NAME)) != NAME:
                return 0
            return self.alloc(NAME[:-1])

        def clock_time_get(clock_id, precision, ptr):
            self.memory.write(self.store, self.clock_ns, ptr)
            return 0

        def random_get(ptr, size):
            if size > 4096:
                return 52
            self.memory.write(self.store, bytes(size), ptr)
            return 0

        functions = {
            "host_module_load": load,
            "host_module_normalize": normalize,
            "clock_time_get": clock_time_get,
            "random_get": random_get,
        }
        result = 52 if item.module.startswith("wasi") else 0
        if not item.type.results:
            result = None
        return wasm.Func(
            self.store, item.type, functions.get(item.name, lambda *args: result)
        )

    def text(self, value):
        length = self.alloc(b"\0" * 4)
        ptr = self.call("qjs_get_string_len", value, length)
        size = int.from_bytes(
            self.memory.read(self.store, length, length + 4), "little"
        )
        if not ptr or size > 256 * 1024:
            raise ValueError("Invalid or oversized guest response")
        data = self.memory.read(self.store, ptr, ptr + size)
        self.call("qjs_free_cstring", ptr)
        self.call("free", length)
        return data.decode()

    def evaluate(self, code, *, module=False, string=False):
        data = code.encode()
        ptr = self.alloc(data)
        value = self.call("qjs_eval", ptr, len(data), ptr + len(data), int(module))
        self.call("free", ptr)
        if self.call("qjs_is_exception", value):
            raise ValueError(self.text(self.call("qjs_get_exception")))
        if module and self.call("qjs_is_promise", value):
            self.drain()
            state = self.call("qjs_promise_state", value)
            if state == 0:
                raise ValueError("Cannot suspend collection initialization")
            if state == 2:
                raise ValueError(self.text(self.call("qjs_promise_result", value)))
        result = self.text(value) if string else None
        self.call("qjs_free_value", value)
        return result

    def drain(self):
        for _ in range(2048):
            job = self.call("qjs_execute_pending_job")
            if not job:
                return
            if job < 0:
                raise ValueError(self.text(self.call("qjs_get_exception")))
        raise ValueError("Too many microtasks")

    def load(self, code):
        self.evaluate(
            "delete globalThis.Date; delete globalThis.performance; "
            "delete globalThis.Atomics; delete globalThis.SharedArrayBuffer"
        )
        self.evaluate(code, module=True)

    def start(self, animation, members, elapsed):
        self.evaluate(
            f"globalThis.__lightflow.start({json.dumps(animation)}, {members}, {elapsed})"
        )

    def advance(self, until):
        self.store.set_fuel(100_000_000)
        for _ in range(1024):
            self.drain()
            if (
                self.evaluate(f"globalThis.__lightflow.step({until})", string=True)
                == "false"
            ):
                return json.loads(
                    self.evaluate("globalThis.__lightflow.take()", string=True)
                )
        raise ValueError("Too many deadlines in one playback window")


def main():
    config = wasm.Config()
    config.consume_fuel = True
    config.parallel_compilation = False
    engine = wasm.Engine(config)
    module = wasm.Module.from_file(engine, str(ROOT / "quickjs.wasm"))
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
                compiler = VM(module, engine)
                try:
                    compiler.evaluate(TRANSPILE)
                    source = json.dumps(request["source"])
                    code = compiler.evaluate(f"stripTypes({source})", string=True)
                finally:
                    compiler.store.close()
                seed = "" if request.get("discover") else request.get("seed") or key
                guest = runs[key] = VM(module, engine, seed=seed)
                guest.load(code)
                if request.get("discover"):
                    ids = guest.evaluate("globalThis.__lightflow.ids()", string=True)
                    result = json.loads(ids)
                else:
                    guest.start(
                        request["animation"],
                        request["members"],
                        request.get("elapsed", 0),
                    )
            if "until" in request:
                result = runs[key].advance(request["until"])
            reply = {"batch": result}
        except wasm.Trap as exc:
            reply = {
                "error": f"Animation execution stopped: {exc.message.splitlines()[-1]}"
            }
            result = None
        except (
            ValueError,
            KeyError,
            TypeError,
            RecursionError,
            RuntimeError,
            MemoryError,
            wasm.WasmtimeError,
        ) as exc:
            reply = {"error": str(exc)[:512] or type(exc).__name__}
            result = None
        if (result is None or request.get("discover")) and key in runs:
            runs.pop(key).store.close()
        print(json.dumps(reply), flush=True)


if __name__ == "__main__":
    main()
