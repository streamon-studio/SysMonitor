# SysMonitor

Ultra-lightweight Linux system & task monitor built with Python and GTK3.

## Features
- **Zero Background Usage:** Closing the window exits the process completely (`0%` CPU/RAM in the background).
- **System Overview:** CPU %, Uptime, RAM, Swap, Disk (`/`), and 1m/5m Load Averages.
- **GPU & Throttling:** NVIDIA GPU utilization, VRAM usage, GPU temperature (`nvidia-smi`), and CPU thermal throttle counts.
- **Limiting Factor Detection:** Highlights active bottlenecks (`CPU`, `RAM`, `GPU`, `VRAM`, or `Thermal >= 85°C`).
- **Temperatures:** Reads thermal zones from `/sys/class/thermal/thermal_zone*`.
- **Top Processes:** Live table of the top 25 processes by CPU usage (PID, Name, CPU %, RAM MB), refreshing every 2 seconds.

## Usage
Run directly:
```bash
./launch.sh
```
Or double-click `SysMonitor.desktop` in the folder.
