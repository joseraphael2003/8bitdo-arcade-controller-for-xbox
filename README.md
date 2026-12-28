# 8BitDo Arcade Controller for Xbox: Linux configurator

Configure the **8BitDo Arcade Controller for Xbox** (the leverless one) on Linux: button mapping, key colours, SOCD cleaning and profiles. No Windows, no Wine.

![Mapping page](docs/images/mapping.png)

There is a graphical app, `arcade-gui`, and a command-line tool, `arcadectl`.

> **Unofficial.** Not affiliated with or endorsed by 8BitDo or Microsoft. Their names are used only to say what this works with. It comes without warranty.

## Is my controller supported?

Run `lsusb -d 2dc8:` with the controller plugged in by USB cable (`lsusb` is in the `usbutils` package). You need **`2dc8:202c`**.

| Controller | Works |
|---|---|
| Arcade Controller **for Xbox**, USB cable (`2dc8:202c`) | Yes |
| The same controller over 2.4G wireless | No, plug in the cable |
| Arcade Controller (non-Xbox), Arcade Controller Pro | No |

This is an early release. It has been tested on **one** controller (USB device revision 1.01) on one PC running CachyOS, and I cannot test others. If you try it, please [tell me how it went](../../issues), even if everything worked.

## Install

1. Install Git and PySide6. The tool also needs libusb 1.0.

   ```bash
   sudo pacman -S --needed git pyside6 libusb                              # Arch, CachyOS
   sudo dnf install git python3-pyside6 libusb1                            # Fedora 44 or later
   sudo apt install git python3-pyside6.qtwidgets libusb-1.0-0             # Debian 13, Ubuntu 26.04 or later
   ```

2. Download the project and allow your user to talk to the controller:

   ```bash
   git clone https://github.com/joseraphael2003/8bitdo-arcade-controller-for-xbox.git
   cd 8bitdo-arcade-controller-for-xbox
   sudo install -m644 packaging/70-8bitdo-arcade.rules /etc/udev/rules.d/
   sudo udevadm control --reload
   ```

3. Unplug the controller and plug it back in, then run `./arcade-gui`.

4. Optional: `packaging/install-launcher` adds the app to your menu. Run it again if you move the folder.

The rule lets any program you run while logged in talk to this one controller model over USB. Your distribution needs `systemd-logind`, which nearly all desktops have.

## Use

1. Change the mapping, colours or SOCD mode in the app. Nothing reaches the controller yet.
2. Click **Sync to Controller**.
3. If the profile light is off, press the **profile button**, just right of the Xbox button. The controller only uses your setup while the profile is on.

On the command line:

```bash
./arcadectl dump                                  # read and back up the current setup
./arcadectl set P1=A colour.Up=0000ff socd=last   # preview a change
./arcadectl set P1=A --save                       # write it
./arcadectl set --help
```

| SOCD mode | Holding two opposite directions |
|---|---|
| `neutral` | Sends neither |
| `up` | Up beats Down; Left + Right sends neither |
| `last` | The key pressed last wins |
| `first` | The key pressed first wins |

**Lighting effects** (breathing, ripple and so on) and brightness are chosen with the controller's own RGB button. The app sets a colour for each of the 12 lit keys.

## Is it safe?

- The current setup is backed up to `~/.local/share/arcadectl/backups/` before every write, and read back afterwards to check it.
- The code can only read, write and save the profile. It contains no firmware update function.
- The app and `arcadectl set` leave a setup they do not understand alone, unless you choose Factory Setting. `arcadectl write` replaces a whole setup, and only if the current one matches `--expect` (default: empty).
- **Do not read or sync during a match.** The app borrows the controller for a moment, and a running game may lose it until you reconnect.

To undo a change, open **Profiles → Backups**, load one and sync. **Factory Setting** clears the saved profile.

## The original app's pictures

The app's pictures are our own drawings. 8BitDo's artwork is not included, because it is theirs. If you already have the Ultimate Software X package file (`.appxbundle`), the app can import its pictures and font for your own use. Click **Artwork…** on the Profiles page. You do not need it: everything works without.

## Remove

```bash
sudo rm /etc/udev/rules.d/70-8bitdo-arcade.rules
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/applications/arcade-gui.desktop"
```

Then delete the project folder. Your backups and profiles stay in `~/.local/share/arcadectl/` until you delete them too. If you set `XDG_DATA_HOME`, look there instead of `~/.local/share`.

## Help out

- [docs/PROTOCOL.md](docs/PROTOCOL.md): how the controller stores and transfers its setup.
- [docs/BIBLE.md](docs/BIBLE.md): current state, code overview and what is still unknown.
- [research/](research/README.md): recordings, scripts and how it was worked out.

Reports from other controllers, firmware versions and distributions are the most useful thing you can send. Tests need no controller: `python3 -B -m unittest discover -s tests`. On Debian and Ubuntu they also need `python3-pyside6.qttest`.

## License

[MIT](LICENSE). The bundled font, Barlow Semi Condensed, is under the [SIL Open Font License](fonts/OFL.txt).
