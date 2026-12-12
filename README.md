# perkons-re

New features for the **Erica Synths Pērkons HD-01**: pick the mods you want and build
your own firmware from the official one.

## Install

**macOS or Linux:** paste this in a terminal

```sh
curl -fsSL https://raw.githubusercontent.com/kiteless/perkons-re/main/install.sh | sh
```

**Windows:** paste this in PowerShell

```powershell
irm https://raw.githubusercontent.com/kiteless/perkons-re/main/install.ps1 | iex
```

That sets up the Mod Matrix and opens it in your browser. No admin rights needed. Then
follow [Get modded firmware](#get-modded-firmware).

If you'd prefer an application to install, remixed123 made one for you!
[Mod Matrix Desktop](https://github.com/remixed123/modmatrix-desktop) runs all the same
stuff under the hood, plus some extra utilities to predict processor load. Get it at
https://github.com/remixed123/modmatrix-desktop/releases. **Thanks mate!**

## Overview

Reverse-engineering and modding framework and firmware builder for the **Erica Synths Pērkons HD-01**. For end-users, you can get a firmware with a bunch of new features, for developers, this package aims to be a package manager for Perkons mods, providing a base to analyze the hardware, build out out new features, and distribute them in a hopefully compatible way. The core features the firmware provides are:

- Engine selection for voices. Any voice can have any engine, selectable via KIT+MOD, including copies of engines running in parallel. Engines in use are stored with kits.
- A framework to create new custom engines and more general mods, and a format for describing these to minimize memory and interface conflicts
- An installer that allows you to select any subset of compatible mods, with memory usage tracking.

A bunch of stuff has been built on this already. Some highlights are:

- Multiple new synthesis engines, some even have patch management
- A sample-based voice that can stream arbitrary-length samples from SD, 64 per bank, with sample slicing
- Multiple LFOs, per voice or voice group
- BPMs can be stored with patterns
- Off-grid / unquantized recording 
- BBD Delay can be swapped for a Clouds-like reverb, optionally with infinite freeze/hold

> This is all unofficial and not affiliated with Erica Synths. Flashing modified firmware is at your
> own risk; read [Get modded firmware](#get-modded-firmware) first (flashing and going back
> to the official firmware).
> No firmware binaries are distributed here: bring the official update files.

## Get modded firmware

You pick the mods you want in the **Mod Matrix**, a small app that runs in your browser,
on your own computer. It patches the official firmware you downloaded from Erica Synths
and gives you a new firmware file to flash. It's all local.

![The Mod Matrix: load your official image, tick the mods, click patch it](docs/img/modmatrix.jpg)

### What you need

* The official Pērkons firmware **1.3.0** from Erica Synths (the file is called
  `perkons_v1.3.0-0-force.img`).
* The Pērkons's SD card and a way to read it on your computer.
* A Mac, Linux or Windows computer.

### 1. Install the Mod Matrix

Paste the install line from [Install](#install) (or use Mod Matrix Desktop).

It needs no admin rights and installs nothing system-wide: everything goes in one folder,
`~/.perkons` (Windows: `%LOCALAPPDATA%\perkons`). A Python (3.9 or newer) or Arm compiler
(arm-none-eabi-gcc 14.2 or newer) you already have is used as it is. If one is missing it
asks, then downloads it into that folder: Python about 25 MB, the compiler about 300 MB (it
keeps the 65 MB the builds use). Each download is checked against a checksum kept in this
repo (`tools/pins.json`). Then the Mod Matrix opens in your browser at
http://127.0.0.1:6464/. To stop it, press Ctrl-C in its terminal window.

Next time, start it from **Perkons Mod Matrix** in `~/Applications` (macOS), the Start
menu (Windows) or the applications menu (Linux), or run `~/.perkons/modmatrix`. It gets
the list of mods from GitHub each time it starts, and downloads only the mods you build.
To update perkons-re, run the install line again. To remove everything, delete the folder
and that menu entry.

From a clone (for development): with git and Python 3.9 or newer,

```sh
git clone https://github.com/kiteless/perkons-re
cd perkons-re
python3 start_modmatrix.py        # Windows: py start_modmatrix.py
```

This makes a private Python environment in the `perkons-re` folder, and offers the same
compiler download (into `~/.perkons/toolchain`) if there is no arm-none-eabi-gcc 14.2 or
newer. After updating perkons-re or the mods, stop it and start it again (the page says so
if you don't).

### 2. Build your firmware

1. The start screen asks for your firmware: drop the official `perkons_v1.3.0-0-force.img`
   on it (or click to choose it). It only accepts an unmodified official image; once it has
   loaded, the Mod Matrix opens with it. To use another image, reload the page.
2. Select the mod source repos: mod repos on GitHub. The main one
   ([perkons-re-mods](https://github.com/kiteless/perkons-re-mods)) is ticked and listed
   first; others come from other authors. Only tick repos you trust: their code runs on your
   computer when you build, and on your Pērkons. Treat all mods as experimental. Press
   **CONTINUE**; the browser's back button brings you back here to change them.
3. On the **MODS** tab, tick the mods you want. Some need another mod; the page ticks it
   for you.
4. To add voice engines, go to the **ENGINES** tab and click voices in AVAILABLE to install
   them. They take voice slots 5, 6, … in the order you add them (slots 1–4 are the
   official voices); click one in TO BE INSTALLED to remove it. That order is the engine
   page's columns on the unit, so keep it the same when you rebuild. Every build has the
   [voice map](docs/voice-map.md) (any engine on any voice, chosen per kit on the unit),
   with or without other mods.
5. Press **PATCH IT** and wait about a minute.
6. Press **DOWNLOAD**. You get a new `perkons_v1.3.0-0-force.img`.

### 3. Flash it

1. Copy the new `perkons_v1.3.0-0-force.img` to the **root of the SD card**. It must have
   exactly that name and be the only `.img` file there: replace any old one.
2. Put the card in the Pērkons. Power off, **hold all four voice trigger keys**, and power
   on. Let go when the first row of steps starts lighting; rows light 1 → 3 → 2 → 4, then
   the Pērkons starts.
3. Check it worked: `INFO.TXT` on the card now shows a tag after the version, e.g.
   `1.3.0 - mm-rvzb`. Plain `1.3.0 - gd5b5810` means the official firmware is still on it.

### 4. Use the mods

[The voice map](docs/voice-map.md) (in every build) chooses each voice's engine. Each mod's
page says how to use it. Some of these are:
[voice-zibens](https://github.com/kiteless/perkons-re-mods/tree/main/voice-zibens),
[voice-akords](https://github.com/remixed123/perkons-re-mods/tree/main/voice-akords),
[voice-step-sampler](https://github.com/kiteless/perkons-re-mods/tree/main/voice-step-sampler),
[fx-reverb](https://github.com/kiteless/perkons-re-mods/tree/main/fx-reverb),
[fx-freeze](https://github.com/kiteless/perkons-re-mods/tree/main/fx-freeze),
[per-track-lfo](https://github.com/kiteless/perkons-re-mods/tree/main/per-track-lfo),
[pattern-bpm](https://github.com/kiteless/perkons-re-mods/tree/main/pattern-bpm),
[off-grid](https://github.com/kiteless/perkons-re-mods/tree/main/off-grid).

### Going back to the official firmware

Flash the official `perkons_v1.3.0-0-force.img` the same way (step 3). Do this before
any warranty service. If a unit doesn't start after flashing a modified image, flash the
official image the same way: the update mode lives in the unit's bootloader, which no
build touches.

> A firmware file you build contains Erica Synths' firmware: it's for your own Pērkons,
> please don't share it. Modified firmware is used at your own risk.

# For developers

## What's here

| path | |
|---|---|
| `tools/fwtool.py` | inspect / unpack / repack / verify `.img` update files |
| `tools/thumbdis.py`, `tools/xref.py` | Thumb-2 disassembly with literal annotation; find references to an address |
| `tools/render_voices.py` | emulate the M7 DSP and render every stock voice/algo/mode to WAV |
| `tools/build.py` | apply patches → `.img`, then check every output against stock in the emulator |
| `tools/release.py` | versioned release: patches + `version_stamp`, regression, image + `RELEASE.md` with exact commits |
| `tools/check_symbols.py` | behavioural checks of a symbols file (each symbol does what we think, in the emulator) |
| `tools/port_symbols.py` | port symbols to another firmware version: matching + probes + checks + report |
| `tools/run_tests.py` | framework tests + mod tests |
| `start_modmatrix.py`, `install.sh`, `install.ps1` | one-step setup + start of the Mod Matrix (see [Get modded firmware](#get-modded-firmware)); `tools/pin.py` pins what they may download in `tools/pins.json` |
| `tools/modmatrix.py`, `ui/modmatrix/` | **Mod Matrix**: pick mods with checkboxes, build modded firmware from your own official image in the browser |
| `tools/perkons/` | library: `fwimage` (container), `emu` (`M7Emu`, `M7System`, `M4Emu` + virtual SD card), `patch` (guarded byte patches), `cbuild` (C → code cave), `verify` (behavioural checks), `mods` (out-of-tree patches), `m4host` (shared M4 plumbing for mods), `voicemap` (the voice map: any engine on any voice), `catalog` (Mod Matrix options and image checks), `ram` (MAIN / VOICE / STORE areas), `flash` (the mods' code budgets: M4 CODE, M7 CODE) |
| `include/m4`, `include/m7` | C headers describing the firmware for patch code |
| `patches/` | `voice_map` (the platform, in every build: [docs/voice-map.md](docs/voice-map.md)), `tag_build` (string-only smoke test), `example_hook` (template C patch), `version_stamp` (identify a build in `INFO.TXT` + boot banner), `axi_canary` (test image: reports in `CANARY.TXT` whether the STORE area stays untouched), `flash_test` (test image: fills both flash regions to the end and reports in `FLASHTST.TXT` whether every sector was written) |
| `symbols/` | per-version functions, globals, struct offsets and named patch sites; the only place addresses live (read by the emulator, C builds, patches and Ghidra) |
| `ghidra/` | headless import + analysis, decompile, and "who references X" query scripts |
| `docs/porting.md` | moving mods to a new official firmware: symbol porter, probes, checks, rehearsal results |
| `docs/writing-mods.md` | making a new mod, step by step |

## Setup

Prerequisites (macOS/Homebrew shown):

| tool | for | install |
|---|---|---|
| Python ≥ 3.9 | all tools | system / `brew install python` |
| Arm GNU GCC | compiling C patch code | `brew install arm-none-eabi-gcc arm-none-eabi-binutils` |
| Ghidra | interactive analysis, decompiler | `brew install ghidra` (brings its own Java) |

```sh
make setup          # .venv with pinned capstone + unicorn
make tools-check    # confirm everything is found
# put the official .img files in the repo root or firmware/ (they're gitignored)
make test           # ~10 s for the framework; skips tests whose firmware image is missing
make help           # everything else
```

## Quick start

```sh
make unpack                                   # firmware/unpacked/v1.3.0/{m4,m7}.bin
make ghidra                                   # analyze both cores (~40 s), then: ghidraRun
ghidra/query.sh v1.3.0 m4 samples 'str:SAMPLES'   # who uses this string? -> pseudo-C
make render                                   # out/stock/*.wav
make build PATCHES=example_hook               # builds/example_hook.img + regression check
```

## Writing a mod

Step by step, from RE to Mod Matrix to hardware: **[docs/writing-mods.md](docs/writing-mods.md)**.
The short version:

Start from `patches/example_hook.py` + `patches/src/m7/example_hook.c`. A patch module
declares `TARGET` (firmware version, or `None` for any), `SUMMARY` and
`apply(p, arg=None)`. Patch by **name**, never by address: `p.redirect_call(core, site,
...)`, `p.replace_with_call`, `p.replace_word`, with sites, offsets and constants from
`symbols/` (C code gets them as `SYM_`/`OFF_`/`CONST_` defines). Every write states the
bytes it expects to replace, so a patch can't apply to the wrong firmware, and a mod
written this way ports to a new firmware by porting its symbols (docs/porting.md).

Mods can live outside this repo. Point `PERKONS_MODS` at a mod directory (or a directory
of mods), e.g. in an untracked `local.mk`:

```make
PERKONS_MODS = ../my-mods
```

A mod has `patches/` (patch modules), optionally `src/<core>/` (C), `lib/` (Python
helpers) and `tests/` (picked up by `make test`). `make build PATCHES=my_patch:arg` finds
patches in either place. See `tools/perkons/mods.py`.

## Mod Matrix

`python3 start_modmatrix.py` (or `make ui`, `UI_ARGS=--no-intro` to skip the start screen's animation) runs
`tools/modmatrix.py`: a Python standard-library server on 127.0.0.1 and a plain
HTML/JS page in `ui/modmatrix/`. It reads only the image's header (version), CRCs and
hash (`symbols/official-images.json`), builds with `tools/build.py` (the platform, the voice
map, always; the ticked mods on it), stamps the build with `version_stamp` (`mm-<codes>`,
`mm-base` for the platform alone), and serves the result for download. Options: `--port N`,
`--no-browser`, `--no-intro`.

Mods come from **mod repos** on GitHub (`tools/perkons/repos.py`): the list is
`repos.json` in [perkons-re-mods](https://github.com/kiteless/perkons-re-mods), and each
repo's `perkons-mods.json` (written by `make manifest`) says what mods it has and what they
take of each RAM area, so the Mod Matrix can list them and draw the meters without
downloading anything. A build downloads the chosen mods (from the commit each repo is at)
into `.cache/repos/`. A repo on disk in `PERKONS_MODS` (a developer's clone) is used from
there instead, and its mods are measured by building them.

The **MEMORY** pane has a meter for each of the three RAM blocks mods use: **MAIN** (the
M4's D2 SRAM, 288 KB), **VOICE** (the M7's DTCM, 128 KB) and **STORE** (the AXI SRAM,
512 KB). Each meter is the whole block in address order, with the firmware's own parts
shown grey; the mods' part of each (64 KB, 76 KB and 111 KB) fills green as mods are
ticked (in VOICE, the voice map's engine arenas from the start), and FREE is what's left of it. A mod that takes over one of the firmware's own
parts (STEP SAMPLER: the stock custom-sample memory) shows it green instead. The meters
follow the ticks, and a mod that wouldn't fit can't be ticked; the build itself checks
again, exactly (`tools/perkons/ram.py`).

The mods' code in flash has a fixed budget per core, the same for every build and every
supported firmware version: **128 KB on the M7** (after the M7 firmware, which may grow to
768 KB) and **256 KB on the M4** (after the M4 firmware, which may grow to 256 KB). The
**FLASH** meter is all 2 MB of flash with everything but these two budgets grey; a mod
that would overrun a budget can't be ticked and says so, and the build refuses code that
doesn't fit (`tools/perkons/flash.py`).

### Adding a mod to it

Mods appear through a `mod.json` in the mod folder (see `tools/perkons/catalog.py`):
title, summary, the patch specs, a two-letter code for the build tag, and optional
`conflicts` (option ids that can't be combined). The target version comes from the
patch modules. Mods without a `mod.json` (and development patches not listed in one)
aren't offered. To offer mods of your own without merging them into perkons-re-mods,
publish a mod repo: [docs/writing-mods.md](docs/writing-mods.md#9-your-own-mod-repo).

## Releases

A release definition (JSON, see `tools/release.py`) names the base firmware, the patches
and a version tag. `make release REL=path/to/release.json` builds it with
`version_stamp`, runs the regression and writes `builds/releases/<name>-<version>/` with
the image (official file name) and a `RELEASE.md` recording the base firmware and the
exact commits used. A stamped unit shows the tag in `INFO.TXT` on its SD card
(`… version: 1.3.0 - <tag>`).

## License

MIT, see [LICENSE](LICENSE). Covers the code and documentation in this repository only.
