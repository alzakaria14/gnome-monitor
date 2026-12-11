# GNOME Monitor

GNOME Monitor is a native GNOME Shell 50 extension for the Intel Core i5-12400F and NVIDIA GeForce RTX 3050. It updates the top bar every two seconds with CPU and GPU utilization, hotspot temperatures, and network throughput.

Click the indicator to open the details tray. The tray updates while it is open and shows CPU load averages, GPU core temperature and VRAM usage, RAM and swap usage, root filesystem usage, uptime, and the default-route interfaces with current speeds and cumulative byte counters. The network counters reflect traffic recorded by the active interfaces, including local traffic. Unavailable readings appear as `—`.

## Installation

Run this command from your GNOME desktop session as a regular user.

```bash
./install.sh
```

Log out of GNOME and log back in to load the extension. The indicator appears automatically on subsequent logins while the extension is enabled. To disable it, use the Extensions app or run `gnome-extensions disable gnome-monitor@al-zakaria`.

The extension uses Python 3, GJS, the `ip` command from iproute2, and `nvidia-smi` from the NVIDIA driver.

## Metrics

- **CPU** shows overall utilization and the highest current temperature reported by the Intel `coretemp` package and core sensors.
- **GPU** shows RTX 3050 utilization from `nvidia-smi` and queries the hotspot sensor through NVAPI on Linux (`libnvidia-api.so.1`). Hotspot availability depends on driver support. The indicator shows `—` when the reading is unavailable.
- **↓ / ↑** show current download and upload rates in bits per second. The extension counts traffic on the interfaces used by the default IPv4 and IPv6 routes, including local traffic on those interfaces. Rates appear after two consecutive samples on the same interface.

Run `python3 monitor.py` to inspect the raw JSON readings. A value of `null` indicates an unavailable measurement.

## License

GNOME Monitor is available under the [MIT License](LICENSE).
