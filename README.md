# Sodium64

**Play Super Nintendo games on real Nintendo 64 hardware.**

Sodium64 is an experimental SNES emulator written in MIPS and RSP assembly, using the N64’s Reality Signal Processor (RSP) for rendering. This fork focuses on bringing more games closer to their intended speed, restoring missing graphical effects, improving audio behavior, and broadening compatibility without trading away emulation fidelity.

[![Build and Validate](https://github.com/ironangelo/sodium64/actions/workflows/autobuild.yml/badge.svg?branch=master)](https://github.com/ironangelo/sodium64/actions/workflows/autobuild.yml)

**[Download the latest build](https://github.com/ironangelo/sodium64/releases/latest/download/sodium64.zip)** · [Releases](https://github.com/ironangelo/sodium64/releases) · [Roadmap](docs/ROADMAP.md)

> [!NOTE]
> Work in progress. Some tested games and scenes run at native-frame cadence, while others still have slowdown, rendering errors, or compatibility issues. The aim is native speed with accurate graphics and full-rate audio, not simply a higher FPS counter.

## What's improved

The fork has moved beyond the original renderer and timing limitations in several areas. The following are documented results from **physical N64 testing**, not desktop-emulator benchmarks or promises for entire games.

| Game / tested scene | Measured improvement | Evidence |
| --- | --- | --- |
| **Super Mario Kart** — Mario Circuit 1 | Lower map and road perspective reconstructed; the ordinary 420-frame race window rose from **29.43 to ~43.67 FPS** over successive changes. The rear-view correction reduced lower-view pixel disagreements by **88.4%** in the matched Mario Circuit captures. Residual differences remain. | [#81](https://github.com/ironangelo/sodium64/pull/81) · [#82](https://github.com/ironangelo/sodium64/pull/82) · [#86](https://github.com/ironangelo/sodium64/pull/86) · [#87](https://github.com/ironangelo/sodium64/pull/87) |
| **F-Zero** — Mute City I | The same race segment rose from **39.76 to ~42.88 FPS**; the distance shading and road projection have been improved. | [#82](https://github.com/ironangelo/sodium64/pull/82) · [#83](https://github.com/ironangelo/sodium64/pull/83) · [#85](https://github.com/ironangelo/sodium64/pull/85) · [#86](https://github.com/ironangelo/sodium64/pull/86) |
| **Super Mario World** — title and Yoshi's Island 2 | The title aperture rose from **~45.5 to ~59 FPS** in a short matched window. Later changes removed the remaining repeated intervals in the tested opening and preserved single-refresh gameplay over 454 intervals. | [#66](https://github.com/ironangelo/sodium64/pull/66) · [#69](https://github.com/ironangelo/sodium64/pull/69) · [#73](https://github.com/ironangelo/sodium64/pull/73) |
| **Donkey Kong Country** — opening and Jungle Hijinxs | Restored Cranky's missing platform and the Rare logo transition. All **294 aligned logo frames** matched the visible RGB555 reference in the final comparison; the gameplay window retained 395 single-refresh intervals. | [#68](https://github.com/ironangelo/sodium64/pull/68) · [#77](https://github.com/ironangelo/sodium64/pull/77) · [#78](https://github.com/ironangelo/sodium64/pull/78) |
| **The Legend of Zelda: A Link to the Past** — bedroom and storm | Recovered dark-room lighting, rain and lightning; the selected outdoor segment retained **469 consecutive single-refresh intervals**. The bedroom is still below native speed. | [#70](https://github.com/ironangelo/sodium64/pull/70) · [#71](https://github.com/ironangelo/sodium64/pull/71) |

The numbers refer to the specific hardware, input sequences, settings, and frame windows documented in the linked PRs. They are not a compatibility list or whole-game averages. Subsequent changes are checked for regressions; for example, [#87](https://github.com/ironangelo/sodium64/pull/87) preserved the observed F-Zero frame-delivery cadence in paired tests with a small repeatable raw timing cost (~0.0195 ms per frame).

### Recent highlights

- **Mode 7:** per-scanline perspective projection, wider course maps, fixed-color effects, and a second horizontally flipped perspective view with guarded color-window handling. [#81](https://github.com/ironangelo/sodium64/pull/81) · [#82](https://github.com/ironangelo/sodium64/pull/82) · [#85](https://github.com/ironangelo/sodium64/pull/85) · [#87](https://github.com/ironangelo/sodium64/pull/87)
- **Lighting and color:** restored specific missing light, shadow, window, and palette effects through general PPU rules rather than game-name detection. [#68](https://github.com/ironangelo/sodium64/pull/68) · [#70](https://github.com/ironangelo/sodium64/pull/70) · [#71](https://github.com/ironangelo/sodium64/pull/71) · [#80](https://github.com/ironangelo/sodium64/pull/80)
- **Timing and audio:** improved NTSC video/audio synchronization, reduced CPU work for memory transfers, and optimized DSP mixing and SPC700 block execution while preserving measured digital output. [#67](https://github.com/ironangelo/sodium64/pull/67) · [#74](https://github.com/ironangelo/sodium64/pull/74) · [#86](https://github.com/ironangelo/sodium64/pull/86)
- **Development:** production builds exclude remote-control and profiling infrastructure; linked regressions and ares validation run in CI. [Build details](docs/RELEASE_BUILDS.md) · [Validation](docs/VALIDATION.md)

## Getting started

### What you'll need

- A real Nintendo 64 and a compatible flashcart or other way to boot N64-format ROMs. Physical benchmarks in this fork use an NTSC console with 8 MiB of RAM (Expansion Pak); other configurations are not equally validated.
- SNES cartridge images you are legally entitled to use, in `.sfc` or `.smc` format. Games are not included.
- [Python 3](https://www.python.org/downloads/) if you want to create standalone N64-format ROMs.

### Recommended: convert and launch individual games

1. Download [`sodium64.zip`](https://github.com/ironangelo/sodium64/releases/latest/download/sodium64.zip) and extract it to an empty folder. It contains `sodium64.z64` and `rom-converter.py`.
2. Copy your SNES images into that folder. Keep original dumps and saves backed up.
3. Open a terminal **in that folder** and run:

   On Windows:

   ```powershell
   py -3 rom-converter.py
   ```

   On Linux or macOS:

   ```sh
   python3 rom-converter.py
   ```

4. The converter places the bootable N64 `.z64` files in `out/`. Copy the converted games to your flashcart, then launch them as N64 ROMs.

> [!IMPORTANT]
> If the converter offers to rewrite the original inputs as headerless `.smc` files, answer **N** unless you specifically need that format and are working on copies. Answering **y** replaces the input files. Existing files with the same output name can also be overwritten.

### Alternative: direct loading on a supported flashcart

Some flashcart menus can launch SNES images through an external emulator. For an EverDrive with the documented external-emulator feature, copy `sodium64.z64` to `ED64/emu/` on its SD card and rename it to `smc.v64`. Use **headerless `.smc`** game images. The converter's optional input conversion can produce these (use copies only).

Other flashcarts, including SummerCart64, have menu- and firmware-dependent integration. If your menu does not support Sodium64 directly, try the standalone converted-ROM approach above. The public download does not require or include the project's private benchmark menu.

## Controls

The N64 controller's C-buttons serve as the four SNES face buttons.

| Nintendo 64 controller | Emulated SNES input |
| :--- | :--- |
| C-up | X |
| C-right | A |
| C-down | B |
| C-left | Y |
| D-pad | D-pad |
| L / R | L / R |
| A | Start |
| B | Select |
| Start | Sodium64 settings |

In the settings menu, use the D-pad to navigate and change options; press Start again to return to the game.

For fidelity-focused play and comparable testing, leave **Frames Skipped = 0**, **Audio Output = On**, and **APU Underclock = Off**. Frame Precision defaults to Medium. The FPS Counter can be enabled for observation, but it does not by itself establish frame pacing, stereo fidelity, or native SNES timing. Legacy adjustment options remain available; speed achieved by skipping frames or underclocking the audio processor is not credited toward the project's native-speed goal.

## Compatibility and limitations

Sodium64 remains experimental. Compatibility varies with the game, cartridge hardware, and graphical effects.

- Complex Mode 7 transforms, color calculations, windows, and timing-sensitive effects are still incomplete. The rear-view corrections are not a guarantee against every intermittent track corruption.
- Demanding scenes, including portions of **F-Zero**, **Super Mario Kart**, and **A Link to the Past**, still miss the native frame budget. A few smooth sequences do not prove a complete game runs at full speed.
- DSP-1 support is partial. **Super FX / Super FX 2 and SA-1 are roadmap goals**, not currently supported implementations.
- The public build does not offer a save-state system; normal cartridge SRAM behavior depends on the game and flashcart save setup. Back up your saves.
- PAL and NTSC should be judged against their own intended cadence. Most published physical benchmarks are NTSC; compatibility and analog audio or controller-to-TV latency are not comprehensively validated.

For useful bug reports, record the exact build, N64/flashcart and video region, game and revision, settings, and a reproducible sequence. Please do not share commercial game ROMs or copyrighted cartridge data.

## Building from source

Sodium64 uses the [libdragon](https://github.com/DragonMinded/libdragon) toolchain and build tools. With the compatible N64 SDK configured, build from the repository root:

```sh
make
```

The normal output is `sodium64.z64`. The reproducible CI SDK setup is documented in [`scripts/setup_n64_ci.sh`](scripts/setup_n64_ci.sh), and the [build workflow](.github/workflows/autobuild.yml) shows the exact validation commands. Use [`docs/RELEASE_BUILDS.md`](docs/RELEASE_BUILDS.md) for the separated profiling and USB laboratory variants; those are for development, not ordinary play.

## Development direction

The goal is a high-fidelity SNES implementation at intended native temporal speed on real Nintendo 64 hardware, with synchronized full-rate audio and broader cartridge support.

Development is organized around isolated experiments and reproducible evidence: linked CPU/RSP tests, emulator smoke checks, and physical N64 milestone measurements. Changes that improve a selected title should preserve results in unrelated control games, without per-title rendering shortcuts.

| Document | Details |
| --- | --- |
| [Road to 1.0](docs/ROAD_TO_1_0.md) | Performance, fidelity, and enhancement-chip targets |
| [Roadmap](docs/ROADMAP.md) | Current and completed engineering milestones |
| [Validation strategy](docs/VALIDATION.md) | Regression and real-hardware testing methodology |
| [Production / laboratory builds](docs/RELEASE_BUILDS.md) | Download packaging and build separation |
| [Continuity](https://github.com/ironangelo/sodium64/blob/continuity/docs/CONTINUITY.md) | Ongoing engineering handoff and recent investigations |

Focused pull requests and technical findings are welcome. Include a reproducible test or evidence for behavior or performance claims.

## Credits and license

Sodium64 originated with [Hydr8gon](https://github.com/Hydr8gon) and the [upstream Sodium64 project](https://github.com/Hydr8gon/sodium64); this is an independently developed fork. Original copyright notices and the open-source license are retained. The software is distributed under the GNU GPL, version 3 or later; see [LICENSE](LICENSE).

Technical references used by the project include [Fullsnes](https://problemkaputt.de/fullsnes.htm), [Anomie's SNES documentation](https://www.romhacking.net/community/548), [6502 tutorials](http://6502.org/tutorials/), and [bsnes](https://github.com/bsnes-emu/bsnes) for DSP-1 reference behavior. The upstream author's [blog](https://hydr8gon.github.io) and [Discord server](https://discord.gg/JbNz7y4) remain separate from this fork.
