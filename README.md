# 8BitDo Arcade Controller for Xbox on Linux

8BitDo's official app, Ultimate Software X, does not work on Linux. So we built our own.

Change your buttons, key colours and SOCD mode, and save your setups as profiles. No Windows needed.

![Mapping page](docs/images/mapping.png)

> **Unofficial.** Not made or supported by 8BitDo or Microsoft. Use it at your own risk.

## Which controller?

Only the **Arcade Controller for Xbox** (the all-button one), plugged in with its **USB cable**. The non-Xbox Arcade Controller and the Pro are not supported.

## Install

**1. Install what it needs.** Copy the line for your system:

```bash
# Arch, CachyOS
sudo pacman -S --needed git pyside6 libusb

# Fedora 44 or later
sudo dnf install git python3-pyside6 libusb1

# Debian 13, Ubuntu 26.04 or later
sudo apt install git python3-pyside6.qtwidgets libusb-1.0-0
```

**2. Download it and allow access to the controller:**

```bash
git clone https://github.com/joseraphael2003/8bitdo-arcade-controller-for-xbox.git
cd 8bitdo-arcade-controller-for-xbox
sudo install -m644 packaging/70-8bitdo-arcade.rules /etc/udev/rules.d/
sudo udevadm control --reload
```

**3. Unplug the controller and plug it back in.**

**4. Add the app to your menu:**

```bash
packaging/install-launcher
```

Now open **8BitDo Arcade Controller for Xbox** from your menu. Keep the downloaded folder, because the app runs from it.

## Use

1. Change what you want on the **Mapping**, **Light** and **SOCD** pages.
2. Click **Sync to Controller**.
3. If the profile light is off, press the **profile button**, just right of the Xbox button.

**Don't sync during a match.** The game may lose the controller for a moment.

- **Undo a change:** go to **Profiles → Backups**, load one and sync. The app makes a backup before every sync.
- **Start over:** click **Factory Setting**.
- **Light effects and brightness:** use the RGB button on the controller.

## Did it work for you?

We have only tested one controller, on CachyOS. Please [tell us how it went](../../issues), even if everything worked.

## Our research

We worked out how the controller stores its settings, and everything we learned is here for anyone to use or build on:

- [How it works](docs/PROTOCOL.md): the commands, settings layout and button codes.
- [How we found out](research/README.md): our test recordings and scripts.
- [What is still unknown](docs/BIBLE.md): current state and open questions.

## Support me

I'm the developer behind this project. It's mostly done, since I only have this one controller, but if it has helped you in any way, please consider supporting me!

☕ **[Buy me a coffee](https://buymeacoffee.com/sakuraphael)**

## More

<details>
<summary>Command line</summary>

```bash
./arcadectl dump                                  # read and back up the current setup
./arcadectl set P1=A colour.Up=0000ff socd=last   # preview a change
./arcadectl set P1=A --save                       # write it
./arcadectl set --help
```

`arcadectl write` replaces the whole setup, and only if the current one matches `--expect` (default: empty).

</details>

<details>
<summary>Use the original app's pictures</summary>

The pictures here are our own drawings. If you have the Ultimate Software X package file (`.appxbundle`), click **Artwork…** on the Profiles page to import the originals for your own use.

</details>

<details>
<summary>Remove it</summary>

```bash
sudo rm /etc/udev/rules.d/70-8bitdo-arcade.rules
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/applications/arcade-gui.desktop"
```

Then delete the downloaded folder. Your backups and profiles stay in `~/.local/share/arcadectl/` (or under `XDG_DATA_HOME`, if you set it) until you delete them too.

</details>

<details>
<summary>For developers</summary>

- The controller's USB ID is `2dc8:202c`. The access rule lets programs you run while logged in talk to this controller model only, and needs `systemd-logind`.
- The code can read, write and save the profile. It has no firmware update function.
- The [code overview](docs/BIBLE.md) says what each file does.
- Tests need no controller: `python3 -B -m unittest discover -s tests`. Debian and Ubuntu also need `python3-pyside6.qttest`.

</details>

[MIT license](LICENSE). The font, Barlow Semi Condensed, uses the [SIL Open Font License](fonts/OFL.txt).
