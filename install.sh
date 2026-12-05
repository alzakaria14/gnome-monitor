#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
uuid=gnome-monitor@al-zakaria
destination="${XDG_DATA_HOME:-$HOME/.local/share}/gnome-shell/extensions/$uuid"

mkdir -p -- "$destination"
install -m 0644 -- metadata.json extension.js monitor.py "$destination/"

# An extension copied during a session may only be discovered at the next login.
# Add its UUID to the session's existing GNOME settings without removing others.
GNOME_MONITOR_UUID="$uuid" gjs -c '
const {Gio, GLib} = imports.gi;
const settings = new Gio.Settings({schema_id: "org.gnome.shell"});
const uuid = GLib.getenv("GNOME_MONITOR_UUID");
const enabled = settings.get_strv("enabled-extensions");
const disabled = settings.get_strv("disabled-extensions");
if (disabled.includes(uuid) &&
    !settings.set_strv("disabled-extensions", disabled.filter(id => id !== uuid)))
    throw new Error("Gagal memperbarui daftar ekstensi nonaktif");
if (!enabled.includes(uuid) && !settings.set_strv("enabled-extensions", [...enabled, uuid]))
    throw new Error("Gagal menyimpan pengaturan ekstensi");
Gio.Settings.sync();
if (settings.get_boolean("disable-user-extensions"))
    print("Aktifkan ekstensi pengguna di aplikasi Extensions.");
'

printf '%s\n' 'GNOME Monitor dipasang. Keluar lalu masuk kembali ke GNOME untuk memuatnya.'
