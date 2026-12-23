# Magic Tool

[繁體中文](README.md)　·　[Validation](docs/validation.en.md)

**For labs that make 2D-material devices: flake alignment, electrode design, etching, and AFM / Raman / PPMS / SQUID analysis, all tied to one sample record.**

Free and open source (MIT). Your data stays on your computer, and it works offline. Windows and macOS.

> **The interface is in Traditional Chinese only for now.** If you would use it in English, please [open an issue](https://github.com/Yeep112/MagicTool/issues) and say so. That is how we will decide whether to translate it.

![An optical image aligned to the chip design, with four leads routed automatically](docs/images/flake.png)

*From an optical image to an electrode layout ready for lithography. All images here use synthetic data.*

## One sample, start to finish

![The same synthetic sample: timeline, Raman, AFM thickness, electrodes, etch time, Tc, and back to the timeline](docs/images/story.gif)

*This is the built-in example (the "▶ 一顆樣品從頭到尾" button). Every step is computed on the spot.*

## What it replaces

| Before | With Magic Tool |
|---|---|
| Digitize the flake, copy coordinates, draw each lead by hand in KLayout | Click three markers, click the flake to trace it, let the leads route around neighbouring flakes, export GDS / DXF |
| Guess the etch time from memory | AFM heights build up an etch-rate history that suggests the next etch time |
| One program per instrument | PPMS, SQUID, Raman and AFM with the same controls |
| Six months later, nobody knows how a figure was made | Every export records all parameters, the software version and the SHA-256 of the input files |

## Try it in five minutes, without your own data

1. Install [Anaconda](https://www.anaconda.com/download) (check its licence terms if you are at a large institution). Skip this if you already have Anaconda, Miniconda or Miniforge.
2. [Download the zip](https://github.com/Yeep112/MagicTool/archive/refs/heads/main.zip), **unzip it** to a permanent folder and double-click `install.bat`.
   On a Mac, type `bash` and a space in Terminal, drag `install.command` in, and press Enter.
3. Open it and press **▶ 一顆樣品從頭到尾** (*one sample from start to finish*): seven steps on one synthetic sample, from Raman and AFM thickness to electrodes, etch time and Tc.

## What it does

- **Samples**: process timeline, cross-section and top-view schematics, one-click PowerPoint
- **Flake alignment**: marker alignment, flake tracing, contact arrays, automatic lead routing, GDS / DXF export
- **Etching**: rate history, multi-time fits, control charts, etch-time estimates
- **PPMS**: R–T and Tc, magnetoresistance and Hall, Hc2 with GL fit, BKT, SdH, weak localization
- **SQUID**: M–T, M–H, substrate subtraction, Curie–Weiss
- **AFM**: levelling, step height, roughness, 3D
- **Raman**: graphene G / 2D, TMDs, hBN, maps, strain and doping

It reads Quantum Design `.dat`; Raman text and Renishaw `.wdf`; Park TIFF, Bruker `.spm` and Gwyddion `.gwy` for AFM; DXF / GDS; and optical images.

![PPMS page](docs/images/ppms.png)

## Is it accurate?

On synthetic data with known answers and added noise, Tc is within 0.05%, Hall density within 0.01%, Raman peak positions within 0.1 cm⁻¹, and the etch rate of a 100 nm line within 1.5%. See [the full table](docs/validation.en.md), which you can regenerate.
A comparison with other software on real data has not been done yet.

## When to use something else

- Highly customized publication figures: Origin or matplotlib
- In-depth AFM processing, or files from makers other than Park and Bruker: Gwyddion
- Complex layouts and DRC: KLayout (it opens our GDS / DXF files directly)
- An institution-wide electronic lab notebook with access control: eLabFTW or similar

**Current limits:** Chinese interface only, maintained by one graduate student, no paper to cite yet.

License: [MIT](LICENSE)
