# Desk

An Omarchy bar widget for an IKEA IDÅSEN desk. It reads the height over Bluetooth and moves the desk between a sit position and a stand position you save yourself.

The catalog has plenty of AirPlay and cast widgets. It has no desk control. This talks only to the desk on your machine. It does not use an account or the network.

The desk is a Linak controller. The Bluetooth button is on the front of the up/down switch, between the bell and the star. It is not inside the motor box under the top.

## Requirements

- Omarchy with the plugin shell
- BlueZ, which Omarchy already includes
- `python-bleak`

One Bluetooth client can drive the desk at a time. The phone app and this widget cannot both be connected.

## Install

```sh
omarchy plugin add https://github.com/ne0vo1d/omarchy-idasen.git --enable
omarchy bar put io.github.ne0vo1d.idasen --section right
sudo pacman -S --needed python-bleak
```

## Use

1. Hold the Bluetooth button on the front of the switch until its light blinks.
2. Click the desk mark on the bar and choose Scan. When only one desk answers, it is remembered automatically. If several answer, choose one from the list.
3. Move the desk with its own switch to the height you sit at, and click **Set sit**. Move it to the height you stand at, and click **Set stand**.
4. **Sit** and **Stand** then move to those heights. **Up** and **Down** nudge it. **Stop** lets go of any move, including one started by voice.

Until a height is saved, that button reads **Set sit** or **Set stand** and records the current height. It does not move the desk. Right-click either button to save the current height again.

The bar shows the height in centimeters after the first successful read. Right-click the bar mark to read it again. The widget does not keep a Bluetooth connection open while the card is closed, except for the sit reminder.

While the card is open it reads the height every 15 seconds. While you are at the saved sit height it reads about once a minute, so standing up with the switch clears the reminder. A reminder at 50 minutes is the default. Set `sitReminderMinutes` to `0` to turn it off:

```sh
omarchy bar set io.github.ne0vo1d.idasen sitReminderMinutes 0
```

Saved heights and the desk address live in `${XDG_STATE_HOME:-~/.local/state}/io.github.ne0vo1d.idasen/desk.json`, mode `0600`.

## Capability notes

- Bluetooth stays on the local BlueZ stack. The plugin talks only to the remembered desk MAC; it does not use the network or an account.
- On first pair of an unpaired desk, the plugin briefly registers as the BlueZ default agent and accepts passkey confirmation for that desk path only. Requests for any other device are rejected. The plugin does not restart `bt-agent.service`. If the session agent does not reclaim the default role afterward, `systemctl --user try-restart bt-agent.service` restores it.
- Desk discovery uses a short Bleak scan of the configured adapter and stops only that scan. Discovery started by other apps is left alone; if another scan is already running, pairing may fail until it ends.
- `Stop` (bar or voice) signals the running `idasen-ctl` move or nudge via a runtime PID file under `$XDG_RUNTIME_DIR`, so either path can halt a move started by the other.

## Voice

Hold AltGr and say “set desk to stand” or “set desk to sit”. “stand”, “sit”, “stand up”, “sit down”, “stop”, “up”, and “down” work when that is the whole dictation. The words are taken back out of the window, and the desk moves. Any other sentence stays typed, and a short tap of AltGr still types the symbol.

F10 is a desk-only key. What you say there is transcribed and never typed.

These keys are not installed with the plugin. Add them in `~/.config/hypr/bindings.lua`. On a UK layout AltGr is `ISO_Level3_Shift`. The `hl.unbind` line replaces Omarchy’s dictation hold on that key so a desk phrase is not typed and then left there.

```lua
local desk_home = os.getenv("HOME")
if desk_home and desk_home ~= "" then
  local desk_voice = desk_home .. "/.config/omarchy/plugins/io.github.ne0vo1d.idasen/bin/idasen-voice"
  o.bind_hold("F10", "Desk: listen", desk_voice .. " start", "Desk: do what you said", desk_voice .. " stop")
  o.bind("SUPER + CTRL + UP", "Desk stand", desk_voice .. " stand")
  o.bind("SUPER + CTRL + DOWN", "Desk sit", desk_voice .. " sit")
  hl.unbind("ISO_Level3_Shift")
  o.bind_hold("ISO_Level3_Shift", "Superwhisper: start dictation (AltGr)", "superwhisper start", "Desk or dictation (AltGr)", desk_voice .. " after-dictation", { ignore_mods = true, long_press = true, non_consuming = true })
end
```

Then `hyprctl reload`. `hyprctl configerrors` should print nothing.

| Key | Action |
| --- | --- |
| AltGr, hold | Dictate. A desk phrase moves the desk and is deleted. Anything else is typed. |
| F10, hold | Listen for a desk command. Nothing is typed. |
| Super + Ctrl + Up | Stand |
| Super + Ctrl + Down | Sit |

F9, Alt + Space, and Super + Ctrl + X stay on their existing dictation bindings.

The same commands can be run directly:

```sh
~/.config/omarchy/plugins/io.github.ne0vo1d.idasen/bin/idasen-voice stand
~/.config/omarchy/plugins/io.github.ne0vo1d.idasen/bin/idasen-voice sit
```

## Command line

`bin/idasen-ctl` prints one JSON object and exits `0` on success. An operation error exits `1`. Bad usage exits `2`.

```sh
idasen-ctl scan
idasen-ctl status
idasen-ctl save sit
idasen-ctl save stand
idasen-ctl move sit
idasen-ctl move stand
idasen-ctl nudge up
idasen-ctl nudge down
idasen-ctl stop
```

`--address MAC` is accepted before or after the subcommand. `cached` prints the last saved state and does not use Bluetooth.

## Remove

```sh
omarchy plugin disable io.github.ne0vo1d.idasen
omarchy plugin remove io.github.ne0vo1d.idasen
rm -rf "${XDG_STATE_HOME:-$HOME/.local/state}/io.github.ne0vo1d.idasen"
```

Take the voice lines back out of `~/.config/hypr/bindings.lua` if you added them. Omarchy’s own AltGr dictation returns on the next `hyprctl reload`.

## Development

Clone the repository and point the plugin directory at that checkout. Saving a file there reloads the shell.

```sh
ln -sfn ~/Work/omarchy-idasen ~/.config/omarchy/plugins/io.github.ne0vo1d.idasen
python3 -m unittest discover -s tests
```

## License

MIT. Copyright 2026 ne0vo1d.
