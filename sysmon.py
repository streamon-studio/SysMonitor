#!/usr/bin/env python3
"""Ultra-lightweight System & Task Monitor.

Exits completely when the window is closed (0 background usage).
"""

import glob
import os
import shutil
import subprocess
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk


def read_cpu_times():
    with open("/proc/stat", "r") as f:
        parts = f.readline().split()[1:]
    vals = [int(x) for x in parts]
    idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
    total = sum(vals)
    return idle, total


def read_mem_info():
    info = {}
    with open("/proc/meminfo", "r") as f:
        for line in f:
            k, v = line.split(":", 1)
            info[k] = int(v.strip().split()[0])
    total_kb = info.get("MemTotal", 1)
    avail_kb = info.get("MemAvailable", info.get("MemFree", 0))
    used_kb = total_kb - avail_kb
    pct = (used_kb / total_kb) * 100.0
    swap_total = info.get("SwapTotal", 0)
    swap_free = info.get("SwapFree", 0)
    swap_used = swap_total - swap_free
    return (
        used_kb / (1024 * 1024),
        total_kb / (1024 * 1024),
        pct,
        swap_used / (1024 * 1024),
        swap_total / (1024 * 1024),
    )


def read_uptime():
    with open("/proc/uptime", "r") as f:
        secs = int(float(f.read().split()[0]))
    hrs, rem = divmod(secs, 3600)
    mins, _ = divmod(rem, 60)
    return f"{hrs}h {mins}m"


def read_temps():
    temps = []
    for tz in sorted(glob.glob("/sys/class/thermal/thermal_zone*")):
        try:
            with open(os.path.join(tz, "temp"), "r") as f:
                raw = int(f.read().strip())
            if raw <= 0:
                continue
            c = raw / 1000.0 if raw > 200 else float(raw)
            t_type = os.path.basename(tz)
            type_path = os.path.join(tz, "type")
            if os.path.exists(type_path):
                with open(type_path, "r") as f:
                    t_type = f.read().strip()
            temps.append((t_type, c))
        except (OSError, ValueError):
            continue
    return temps


def read_gpu_info():
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            stderr=subprocess.DEVNULL,
        )
        line = out.strip().splitlines()[0]
        name, util, mem_used, mem_total, temp = [x.strip() for x in line.split(",")]
        util_f = float(util)
        vram_pct = (float(mem_used) / float(mem_total)) * 100.0 if float(mem_total) > 0 else 0.0
        return f"{name}: {util}% | VRAM: {mem_used}/{mem_total} MB | {temp}°C", util_f, vram_pct
    except (OSError, subprocess.SubprocessError, IndexError, ValueError):
        return None, 0.0, 0.0


def read_throttle_info():
    base = "/sys/devices/system/cpu/cpu0/thermal_throttle"
    try:
        with open(os.path.join(base, "package_throttle_count"), "r") as f:
            pkg = int(f.read().strip())
        with open(os.path.join(base, "core_throttle_count"), "r") as f:
            core = int(f.read().strip())
        return f"Pkg: {pkg} | Core: {core}"
    except (OSError, ValueError):
        return None


def read_top_processes(limit=25):
    try:
        out = subprocess.check_output(
            ["ps", "-eo", "pid,pcpu,rss,comm", "--sort=-pcpu", "--no-headers"],
            text=True,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    procs = []
    for line in out.splitlines()[:limit]:
        parts = line.split(None, 3)
        if len(parts) < 4:
            continue
        pid, cpu, rss_kb, name = parts[0], parts[1], int(parts[2]), parts[3]
        procs.append((int(pid), name, float(cpu), rss_kb / 1024.0))
    return procs


class SysMonWindow(Gtk.Window):
    def __init__(self):
        super().__init__(title="SysMonitor")
        self.set_default_size(460, 480)
        self.set_border_width(10)
        self.connect("delete-event", Gtk.main_quit)

        self.prev_idle, self.prev_total = read_cpu_times()

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.add(vbox)

        # System summary
        self.summary_label = Gtk.Label(xalign=0)
        self.gpu_label = Gtk.Label(xalign=0)
        self.temp_label = Gtk.Label(xalign=0)
        vbox.pack_start(self.summary_label, False, False, 0)
        vbox.pack_start(self.gpu_label, False, False, 0)
        vbox.pack_start(self.temp_label, False, False, 0)

        # Top processes table
        proc_header = Gtk.Label(xalign=0)
        proc_header.set_markup("<b>Top Processes (by CPU)</b>")
        vbox.pack_start(proc_header, False, False, 0)

        self.store = Gtk.ListStore(int, str, str, str)
        tree = Gtk.TreeView(model=self.store)
        for idx, (title, align) in enumerate([
            ("PID", 1.0),
            ("Name", 0.0),
            ("CPU %", 1.0),
            ("RAM (MB)", 1.0),
        ]):
            renderer = Gtk.CellRendererText(xalign=align)
            col = Gtk.TreeViewColumn(title, renderer, text=idx)
            col.set_expand(idx == 1)
            tree.append_column(col)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroll.add(tree)
        vbox.pack_start(scroll, True, True, 0)

        self.update_stats()
        GLib.timeout_add_seconds(2, self.update_stats)

    def update_stats(self):
        # CPU
        idle, total = read_cpu_times()
        d_idle = idle - self.prev_idle
        d_total = total - self.prev_total
        self.prev_idle, self.prev_total = idle, total
        cpu_pct = ((d_total - d_idle) / d_total * 100.0) if d_total > 0 else 0.0

        # Memory & Swap
        used_gb, total_gb, mem_pct, swap_used, swap_total = read_mem_info()

        # Disk
        du = shutil.disk_usage("/")
        d_used_gb = du.used / (1024 ** 3)
        d_total_gb = du.total / (1024 ** 3)
        d_pct = (du.used / du.total) * 100.0

        uptime = read_uptime()

        self.summary_label.set_markup(
            f"<b>CPU:</b> {cpu_pct:.1f}%   |   <b>Uptime:</b> {uptime}\n"
            f"<b>RAM:</b> {used_gb:.2f} / {total_gb:.2f} GB ({mem_pct:.1f}%)   |   "
            f"<b>Swap:</b> {swap_used:.2f} / {swap_total:.2f} GB\n"
            f"<b>Disk (/):</b> {d_used_gb:.1f} / {d_total_gb:.1f} GB ({d_pct:.1f}%)"
        )

        # GPU & Throttling
        gpu_str, gpu_util, vram_pct = read_gpu_info()
        throttle = read_throttle_info()
        gpu_text = f"<b>GPU:</b> {gpu_str}" if gpu_str else "<b>GPU:</b> N/A"
        if throttle:
            gpu_text += f"   |   <b>Throttle:</b> {throttle}"

        # Overall limiting factors
        limits = []
        if cpu_pct >= 85.0:
            limits.append(f"CPU ({cpu_pct:.0f}%)")
        if mem_pct >= 85.0:
            limits.append(f"RAM ({mem_pct:.0f}%)")
        if gpu_util >= 85.0:
            limits.append(f"GPU ({gpu_util:.0f}%)")
        if vram_pct >= 85.0:
            limits.append(f"VRAM ({vram_pct:.0f}%)")
        temps = read_temps()
        if any(t >= 85.0 for _, t in temps):
            limits.append("Thermal (>=85°C)")
        load1, load5, _ = os.getloadavg()
        limit_str = ", ".join(limits) if limits else "None (Healthy)"
        gpu_text += f"\n<b>Load:</b> {load1:.2f}, {load5:.2f}   |   <b>Limiting:</b> {limit_str}"
        self.gpu_label.set_markup(gpu_text)

        # Temperatures
        if temps:
            temp_str = "  |  ".join(f"{name}: {val:.1f}°C" for name, val in temps[:4])
            self.temp_label.set_markup(f"<b>Temps:</b> {temp_str}")
        else:
            self.temp_label.set_markup("<b>Temps:</b> N/A")

        # Processes
        self.store.clear()
        for pid, name, cpu, ram_mb in read_top_processes():
            self.store.append([pid, name, f"{cpu:.1f}%", f"{ram_mb:.1f}"])

        return True


if __name__ == "__main__":
    win = SysMonWindow()
    win.show_all()
    Gtk.main()
