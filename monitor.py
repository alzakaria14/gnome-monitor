"""Read Linux counters and NVIDIA telemetry outside the GNOME Shell process."""

import ctypes as C
import json
from pathlib import Path
import shutil
import subprocess


def command(*args):
    try:
        return subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL, timeout=1)
    except (OSError, subprocess.SubprocessError):
        return ""


def read(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return ""


def cpu_counters():
    fields = read("/proc/stat").splitlines()
    if not fields:
        return None
    row = fields[0].split()
    if row[0] != "cpu" or len(row) < 9:
        return None
    # Guest time is already included in user and nice.
    times = list(map(int, row[1:9]))
    return [sum(times), times[3] + times[4]]


def cpu_hotspot():
    readings = []
    for hwmon in Path("/sys/class/hwmon").glob("hwmon*"):
        if read(hwmon / "name") != "coretemp":
            continue
        for label_path in hwmon.glob("temp*_label"):
            if read(label_path).startswith(("Core ", "Package id ")):
                value = read(label_path.with_name(label_path.name.replace("_label", "_input")))
                if value.lstrip("-").isdigit():
                    readings.append(int(value) / 1000)
    return max(readings, default=None)


def network_counters():
    interfaces = set()
    for family in ("-4", "-6"):
        routes = json.loads(command("ip", "-j", family, "route", "show", "default") or "[]")
        routes = [route for route in routes if route.get("dev")]
        if routes:
            route = min(routes, key=lambda route: route.get("metric", 0))
            if route["dev"] != "lo":
                interfaces.add(route["dev"])

    counters = {}
    for line in read("/proc/net/dev").splitlines()[2:]:
        name, _, values = line.partition(":")
        name = name.strip()
        if name in interfaces:
            fields = values.split()
            counters[name] = [int(fields[0]), int(fields[8])]
    return counters


def system_metrics():
    memory = {}
    for line in read("/proc/meminfo").splitlines():
        key, _, value = line.partition(":")
        if key in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree"):
            memory[key] = int(value.split()[0]) * 1024

    def usage(total_key, free_key):
        if total_key in memory and free_key in memory:
            return [memory[total_key] - memory[free_key], memory[total_key]]
        return None

    try:
        disk = shutil.disk_usage("/")
        disk_usage = [disk.used, disk.total]
    except OSError:
        disk_usage = None

    uptime = read("/proc/uptime").split()
    load = read("/proc/loadavg").split()
    return dict(ram=usage("MemTotal", "MemAvailable"),
                swap=usage("SwapTotal", "SwapFree"), disk=disk_usage,
                uptime=float(uptime[0]) if uptime else None,
                load=load[:3] or None)


class ThermalSensors(C.Structure):
    _fields_ = [
        ("version", C.c_uint32),
        ("mask", C.c_uint32),
        ("temperatures", C.c_int32 * 40),
    ]


def gpu_hotspot(bus_id):
    # Linux NVAPI's undocumented thermal query uses signed 8.8 temperatures.
    # The sensor mapping can differ on other GPU generations or drivers.
    try:
        library = C.CDLL("libnvidia-api.so.1")
        query = library.nvapi_QueryInterface
        query.argtypes = [C.c_uint32]
        query.restype = C.c_void_p

        def bind(identifier, *arguments):
            address = query(identifier)
            if not address:
                raise LookupError(identifier)
            return C.CFUNCTYPE(C.c_int, *arguments)(address)

        initialize = bind(0x0150E828)
        enumerate_gpus = bind(0xE5AC921F, C.POINTER(C.c_void_p), C.POINTER(C.c_uint32))
        get_bus = bind(0x1BE0B8E5, C.c_void_p, C.POINTER(C.c_uint32))
        get_thermal = bind(0x65FE3AAD, C.c_void_p, C.POINTER(ThermalSensors))

        handles = (C.c_void_p * 64)()
        count = C.c_uint32()
        if initialize() or enumerate_gpus(handles, C.byref(count)):
            return None

        bus = int(bus_id.split(":")[-2], 16)
        for handle in handles[:count.value]:
            current_bus = C.c_uint32()
            if get_bus(handle, C.byref(current_bus)) or current_bus.value != bus:
                continue
            # On the RTX 3050, request bit 1 fills hotspot output slot 9.
            sensors = ThermalSensors(C.sizeof(ThermalSensors) | (2 << 16), 1 << 1)
            if get_thermal(handle, C.byref(sensors)) == 0:
                temperature = sensors.temperatures[9] / 256
                if 0 < temperature < 255:
                    return temperature
    except (OSError, AttributeError, LookupError, ValueError):
        pass
    return None


def gpu_metrics():
    output = command("nvidia-smi",
                     "--query-gpu=name,pci.bus_id,utilization.gpu,temperature.gpu,memory.used,memory.total",
                     "--format=csv,noheader,nounits")

    def number(value):
        return int(value) if value.isdigit() else None

    for line in output.splitlines():
        fields = [field.strip() for field in line.split(",")]
        if len(fields) == 6 and "RTX 3050" in fields[0]:
            name, bus, utilization, core_temp, used, total = fields
            vram = [int(used) * 1024**2, int(total) * 1024**2] if used.isdigit() and total.isdigit() else None
            return dict(gpu=number(utilization), gpuTemp=gpu_hotspot(bus),
                        gpuName=name, gpuCoreTemp=number(core_temp), vram=vram)
    return dict(gpu=None, gpuTemp=None)


if __name__ == "__main__":
    cpu = cpu_counters()
    cpu_temp = cpu_hotspot()
    network = network_counters()
    print(json.dumps(dict(cpu=cpu, cpuTemp=cpu_temp, network=network,
                          **gpu_metrics(), **system_metrics())))
