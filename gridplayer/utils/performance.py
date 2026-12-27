"""Resource counters sampled only while the performance window is open."""

import contextlib
import ctypes as ct
import sys
import time

import psutil


class CounterValue(ct.Structure):
    _fields_ = [("status", ct.c_uint32), ("value", ct.c_double)]


class CounterItem(ct.Structure):
    _fields_ = [("name", ct.c_wchar_p), ("data", CounterValue)]


def engine_usage(items, pids):
    """Sum processes on each engine, then report the busiest engine per kind."""
    engines = {}
    for item in items:
        if item.data.status not in (0, 1) or not item.name:
            continue
        parts = item.name.lower().split("_", 2)
        if len(parts) != 3 or parts[0] != "pid" or parts[1] not in pids:
            continue
        engine = parts[2]
        engines[engine] = engines.get(engine, 0) + item.data.value
    result = {}
    for kind in ("videodecode", "3d"):
        values = [v for k, v in engines.items() if k.endswith("_engtype_" + kind)]
        if values:
            result["gpu_" + kind + "_percent"] = round(min(100, max(values)), 1)
    return result


class GPU:
    """Windows PDH wildcard query. Unsupported counters stay absent."""

    def __init__(self):
        self.query = ct.c_void_p()
        self.counter = ct.c_void_p()
        if sys.platform == "win32":
            with contextlib.suppress(OSError, AttributeError):
                self.pdh = ct.windll.pdh
                if self.pdh.PdhOpenQueryW(None, 0, ct.byref(self.query)) == 0:
                    path = r"\GPU Engine(*)\Utilization Percentage"
                    if self.pdh.PdhAddEnglishCounterW(
                        self.query, path, 0, ct.byref(self.counter)
                    ):
                        self.close()

    def read(self, pids):
        if (
            not self.query
            or not self.counter
            or self.pdh.PdhCollectQueryData(self.query)
        ):
            return {}
        size, count = ct.c_uint32(), ct.c_uint32()
        args = self.counter, 0x200, ct.byref(size), ct.byref(count)  # PDH_FMT_DOUBLE
        read = self.pdh.PdhGetFormattedCounterArrayW
        read(*args, None)
        if not 0 < size.value <= 16 * 1024 * 1024:
            return {}
        buf = ct.create_string_buffer(size.value)
        if read(*args, buf) or count.value * ct.sizeof(CounterItem) > len(buf):
            return {}
        return engine_usage((CounterItem * count.value).from_buffer(buf), pids)

    def close(self):
        if self.query:
            self.pdh.PdhCloseQuery(self.query)
            self.query = ct.c_void_p()


class Monitor:
    def __init__(self):
        self.root = psutil.Process()
        self.gpu = GPU()
        self.previous = {}
        self.last = time.monotonic()
        self.received = None

    def sample(self):
        now = time.monotonic()
        seconds = max(now - self.last, 0.001)
        current = {}
        memory = browsers = 0
        used = 0.0
        children = []
        with contextlib.suppress(psutil.Error):
            children = self.root.children(recursive=True)
        for proc in [self.root, *children]:
            with contextlib.suppress(psutil.Error), proc.oneshot():
                key = (proc.pid, proc.create_time())
                cpu = proc.cpu_times()
                current[key] = cpu.user + cpu.system
                used += max(0, current[key] - self.previous.get(key, current[key]))
                memory += proc.memory_info().rss
                if (
                    proc.name()
                    .lower()
                    .startswith(("chrome", "chromium", "msedge", "headless_shell"))
                ):
                    browsers += 1
        result = {"rss_mib": round(memory / 2**20, 1), "browser_processes": browsers}
        if self.previous:
            result["cpu_percent"] = round(
                100 * used / seconds / (psutil.cpu_count() or 1), 1
            )
        self.last, self.previous = now, current
        with contextlib.suppress(OSError, RuntimeError):
            net = psutil.net_io_counters()
            if net:
                if self.received is not None:
                    result["system_receive_mbps"] = round(
                        max(0, net.bytes_recv - self.received) * 8 / seconds / 1e6, 2
                    )
                self.received = net.bytes_recv
        result.update(self.gpu.read({str(pid) for pid, _ in current}))
        return result
