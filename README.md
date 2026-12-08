# Launchpad for Roblox

Launchpad is an unofficial Windows launcher for the Roblox desktop player. Open a public game from its Roblox link or place ID, or open the player directly.

## Getting started

1. Install the Roblox desktop player and Python 3.11 or newer with Tkinter.
2. Download or clone this repository. Keep `Launchpad.pyw` and `Launchpad.ico` in the same folder.
3. Double-click `Launchpad.pyw`, or run `python Launchpad.pyw` from the project folder.
4. Open **Play**, paste a public experience link or enter a numeric place ID, and select **Launch game**.

## Settings

- **Graphics** manages local Fast Flags for rendering, textures, mesh detail, and visual effects. You can import a graphics JSON file and review the planned changes under **Write preview**.
- **Player & audio** and **Input & accessibility** edit the local Roblox preferences you select. **Keep current** leaves the existing value in place.
- **Fast Mode on launch** is enabled by default. It uses lower texture and mesh detail, lighter graphics settings, and no default grass. Keep Launchpad open while playing so it can restore your previous graphics settings when Roblox exits. If you close Launchpad first, reopen it after Roblox exits to recover the previous settings.
- **Undo last apply** restores the last manual settings change if the files still match Launchpad's last write.

Close any active Roblox player before writing settings or starting Fast Mode. Roblox controls which local graphics overrides the client accepts. [Roblox Fast Flag allowlist](https://devforum.roblox.com/t/allowlist-for-local-client-configuration-via-fast-flags/3966569)
