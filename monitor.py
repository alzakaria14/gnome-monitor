"""Read Linux counters and NVIDIA telemetry outside the GNOME Shell process."""

import ctypes as C
import json
from pathlib import Path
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
    output = command("nvidia-smi", "--query-gpu=name,pci.bus_id,utilization.gpu",
                     "--format=csv,noheader,nounits")
    for line in output.splitlines():
        fields = [field.strip() for field in line.split(",")]
        if len(fields) == 3 and "RTX 3050" in fields[0]:
            _, bus, utilization = fields
            return int(utilization) if utilization.isdigit() else None, gpu_hotspot(bus)
    return None, None


if __name__ == "__main__":
    cpu = cpu_counters()
    cpu_temp = cpu_hotspot()
    network = network_counters()
    gpu, gpu_temp = gpu_metrics()
    print(json.dumps(dict(cpu=cpu, cpuTemp=cpu_temp, network=network, gpu=gpu, gpuTemp=gpu_temp)))
