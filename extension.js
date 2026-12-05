import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import St from 'gi://St';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';

function percent(value) {
    return value == null ? '—' : `${Math.round(value)}%`;
}

function temperature(value) {
    return value == null ? '—' : `${Math.round(value)}°C`;
}

function speed(bytes, seconds) {
    if (bytes == null)
        return '—';

    const bits = bytes * 8 / seconds;
    if (bits >= 1e9)
        return `${(bits / 1e9).toFixed(1)} Gb/s`;
    if (bits >= 1e6)
        return `${(bits / 1e6).toFixed(1)} Mb/s`;
    if (bits >= 1e3)
        return `${(bits / 1e3).toFixed(1)} kb/s`;
    return `${Math.round(bits)} b/s`;
}

export default class GnomeMonitor extends Extension {
    enable() {
        this._indicator = new PanelMenu.Button(0, 'GNOME Monitor', true);
        this._label = new St.Label({
            text: 'CPU —  ♨ —   GPU —  ♨ —   ↓ —  ↑ —',
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._indicator.add_child(this._label);
        Main.panel.addToStatusArea(this.uuid, this._indicator);
        this._sample();
        this._timer = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 2, () => {
            this._sample();
            return GLib.SOURCE_CONTINUE;
        });
    }

    disable() {
        GLib.Source.remove(this._timer);
        this._timer = null;
        const process = this._process;
        this._process = null;
        process?.force_exit();
        this._previous = null;
        this._indicator.destroy();
        this._indicator = null;
        this._label = null;
    }

    _sample() {
        if (this._process)
            return;

        const now = GLib.get_monotonic_time();
        let process;
        try {
            process = Gio.Subprocess.new(
                ['/usr/bin/python3', GLib.build_filenamev([this.path, 'monitor.py'])],
                Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE);
        } catch (error) {
            console.error(`GNOME Monitor: ${error.message}`);
            return;
        }

        this._process = process;
        let timeout = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 5, () => {
            timeout = 0;
            process.force_exit();
            return GLib.SOURCE_REMOVE;
        });

        process.communicate_utf8_async(null, null, (source, result) => {
            if (timeout)
                GLib.Source.remove(timeout);

            try {
                const [, output, stderr] = source.communicate_utf8_finish(result);
                if (this._process !== process)
                    return;
                if (!source.get_successful())
                    throw new Error(stderr.trim() || 'Pengambilan data gagal');
                this._render(JSON.parse(output), now);
            } catch (error) {
                if (this._process === process) {
                    this._previous = null;
                    this._label.text = 'CPU —  ♨ —   GPU —  ♨ —   ↓ —  ↑ —';
                    console.error(`GNOME Monitor: ${error.message}`);
                }
            } finally {
                if (this._process === process)
                    this._process = null;
            }
        });
    }

    _render(sample, now) {
        const previous = this._previous;
        let cpu = null;
        let download = null;
        let upload = null;
        const seconds = previous ? (now - previous.now) / 1e6 : 0;

        if (sample.cpu && previous?.cpu) {
            const total = sample.cpu[0] - previous.cpu[0];
            const idle = sample.cpu[1] - previous.cpu[1];
            if (total > 0 && idle >= 0 && idle <= total)
                cpu = 100 * (total - idle) / total;
        }

        if (seconds > 0) {
            for (const [name, [rx, tx]] of Object.entries(sample.network)) {
                if (!Object.hasOwn(previous.network, name))
                    continue;
                const [oldRx, oldTx] = previous.network[name];
                if (rx >= oldRx)
                    download = (download ?? 0) + rx - oldRx;
                if (tx >= oldTx)
                    upload = (upload ?? 0) + tx - oldTx;
            }
        }

        this._previous = {...sample, now};
        this._label.text = `CPU ${percent(cpu)}  ♨ ${temperature(sample.cpuTemp)}   ` +
            `GPU ${percent(sample.gpu)}  ♨ ${temperature(sample.gpuTemp)}   ` +
            `↓ ${speed(download, seconds)}  ↑ ${speed(upload, seconds)}`;
        this._indicator.accessible_name = this._label.text;
    }
}
