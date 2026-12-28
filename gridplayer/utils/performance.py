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


def _process_values(items, pids):
    for item in items:
        if item.data.status not in (0, 1) or not item.name:
            continue
        parts = item.name.lower().split("_", 2)
        if len(parts) == 3 and parts[0] == "pid" and parts[1] in pids:
            value = item.data.value
            if 0 <= value < float("inf"):
                yield parts[2], value


def engine_usage(items, pids):
    """Sum processes on each engine, then report the busiest engine per kind."""
    engines = {}
    for engine, value in _process_values(items, pids):
        engines[engine] = engines.get(engine, 0) + value
    result = {}
    for kind in ("videodecode", "3d"):
        values = [v for k, v in engines.items() if k.endswith("_engtype_" + kind)]
        if values:
            result["gpu_" + kind + "_percent"] = round(min(100, max(values)), 1)
    return result


class GPU:
    """Share one Windows PDH query across all available process counters."""

    paths = {
        "engines": r"\GPU Engine(*)\Utilization Percentage",
        "gpu_dedicated_mib": r"\GPU Process Memory(*)\Dedicated Usage",
        "gpu_shared_mib": r"\GPU Process Memory(*)\Shared Usage",
    }

    def __init__(self):
        self.query = ct.c_void_p()
        self.counters = {}
        self.buffers = {}
        if sys.platform != "win32":
            return
        try:
            self.pdh = ct.windll.pdh
            if self.pdh.PdhOpenQueryW(None, 0, ct.byref(self.query)):
                return
            for key, path in self.paths.items():
                counter = ct.c_void_p()
                if not self.pdh.PdhAddEnglishCounterW(
                    self.query, path, 0, ct.byref(counter)
                ):
                    self.counters[key] = counter
        except (OSError, AttributeError):
            self.close()
        if not self.counters:
            self.close()

    def _items(self, key, counter):
        # Reuse the array until another process or adapter needs more room.
        read = self.pdh.PdhGetFormattedCounterArrayW
        buf = self.buffers.get(key)
        for _ in range(2):
            size = ct.c_uint32(len(buf) if buf is not None else 0)
            count = ct.c_uint32()
            status = read(counter, 0x200, ct.byref(size), ct.byref(count), buf)
            if not status and buf is not None:
                if count.value * ct.sizeof(CounterItem) <= len(buf):
                    return (CounterItem * count.value).from_buffer(buf)
                break
            if status & 0xFFFFFFFF != 0x800007D2:  # PDH_MORE_DATA
                break
            if not 0 < size.value <= 16 * 1024 * 1024:
                break
            buf = self.buffers[key] = ct.create_string_buffer(size.value)
        return ()

    def read(self, pids):
        if not self.query or self.pdh.PdhCollectQueryData(self.query):
            return {}
        result = {}
        for key, counter in self.counters.items():
            items = self._items(key, counter)
            if key == "engines":
                result.update(engine_usage(items, pids))
            else:
                values = [v for _, v in _process_values(items, pids)]
                if values:
                    result[key] = round(sum(values) / 2**20, 1)
        return result

    def close(self):
        if self.query:
            self.pdh.PdhCloseQuery(self.query)
            self.query = ct.c_void_p()
        self.buffers.clear()
        self.counters.clear()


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
        private = []
        handles = []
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
                info = proc.memory_info()
                memory += info.rss
                if hasattr(info, "private"):
                    private.append(info.private)
                if hasattr(proc, "num_handles"):
                    with contextlib.suppress(psutil.Error):
                        handles.append(proc.num_handles())
                if (
                    proc.name()
                    .lower()
                    .startswith(("chrome", "chromium", "msedge", "headless_shell"))
                ):
                    browsers += 1
        result = {"rss_mib": round(memory / 2**20, 1), "browser_processes": browsers}
        # Omit partial totals when a child disappeared during sampling.
        if len(private) == len(children) + 1:
            result["private_mib"] = round(sum(private) / 2**20, 1)
        if len(handles) == len(children) + 1:
            result["handles"] = sum(handles)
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
