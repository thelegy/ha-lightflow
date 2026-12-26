"""Bounded QuickJS bindings shared by the host and isolated animation process."""

from functools import cache
from pathlib import Path

import wasmtime as wasm

NAME = b"lightflow/v1\0"


@cache
def compiled():
    """Cache only immutable machine code, never a JS heap or a store."""
    config = wasm.Config()
    config.consume_fuel = True
    config.parallel_compilation = False
    engine = wasm.Engine(config)
    path = Path(__file__).parent / "animations" / "quickjs.wasm"
    return wasm.Module.from_file(engine, str(path)), engine


class VM:
    """One bounded QuickJS heap per run, sharing the compiled Wasm module."""

    def __init__(self, sdk: bytes | None = None):
        module, engine = compiled()
        self.sdk = sdk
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
            if sdk:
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
            if (
                not self.sdk
                or self.memory.read(self.store, name, name + len(NAME)) != NAME
            ):
                return 0
            self.memory.write(self.store, len(self.sdk).to_bytes(4, "little"), length)
            return self.alloc(self.sdk)

        def normalize(base, name):
            if (
                not self.sdk
                or self.memory.read(self.store, name, name + len(NAME)) != NAME
            ):
                return 0
            return self.alloc(NAME[:-1])

        def zeros(*args):
            ptr, size = (args[2], 8) if len(args) == 3 else args
            if size > 4096:
                return 52
            self.memory.write(self.store, bytes(size), ptr)
            return 0

        functions = {
            "host_module_load": load,
            "host_module_normalize": normalize,
            "clock_time_get": zeros,
            "random_get": zeros,
        }
        result = 52 if item.module.startswith("wasi") else 0
        if not item.type.results:
            result = None
        return wasm.Func(
            self.store, item.type, functions.get(item.name, lambda *args: result)
        )

    def text(self, value, limit=256 * 1024):
        length = self.alloc(b"\0" * 4)
        ptr = self.call("qjs_get_string_len", value, length)
        size = int.from_bytes(
            self.memory.read(self.store, length, length + 4), "little"
        )
        if not ptr or size > limit:
            raise ValueError("Invalid or oversized guest response")
        data = self.memory.read(self.store, ptr, ptr + size)
        self.call("qjs_free_cstring", ptr)
        self.call("free", length)
        return data.decode()

    def evaluate_value(self, code, module=False):
        data = code.encode()
        ptr = self.alloc(data)
        value = self.call("qjs_eval", ptr, len(data), ptr + len(data), int(module))
        self.call("free", ptr)
        if self.call("qjs_is_exception", value):
            raise ValueError(self.text(self.call("qjs_get_exception")))
        return value


class Bundle(VM):
    """Call the installed engine repeatedly with data, never generated source."""

    def __init__(self):
        super().__init__()
        try:
            code = Path(__file__).with_name("engine.js").read_text()
            self.function = self.evaluate_value(code + "\nlightflow.processBatch")
            self.undefined = self.call("qjs_get_undefined")
        except Exception:
            self.store.close()
            raise

    def invoke(self, data: bytes) -> str:
        # A trap or memory error discards the entire store in the caller.
        self.store.set_fuel(500_000_000)
        ptr = self.alloc(data)
        arg = self.call("qjs_new_string", ptr, len(data))
        self.call("free", ptr)
        argv = self.alloc(arg.to_bytes(4, "little"))
        value = self.call("qjs_call", self.function, self.undefined, 1, argv)
        self.call("free", argv)
        self.call("qjs_free_value", arg)
        if self.call("qjs_is_exception", value):
            raise ValueError("Engine invocation failed")
        result = self.text(value, 4 << 20)
        self.call("qjs_free_value", value)
        return result
