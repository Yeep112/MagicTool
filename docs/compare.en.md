# Which tool should you use?

[繁體中文](compare.md)　·　[Back](../README.en.md)

This page is meant to help you choose, so it says plainly where other tools are better.
Descriptions of other tools come from their public pages and abstracts, read on 2026-12-24. **We have not installed and tested all of them.** If something is wrong, please [tell us](https://github.com/Yeep112/MagicTool/issues).

## Start from the task

| Task | Suggestion | Why |
|---|---|---|
| One person looking after several samples, from flake to measurement | **Magic Tool** | Images, electrodes, etching, thickness, Raman and transport share one sample number |
| Many devices of the same shape, fully automatic | [FlakeForge](https://arxiv.org/abs/2611.29509) | It selects flakes, places devices and routes leads by itself. Magic Tool works one device at a time, and you can change every step |
| Scanning a chip for flakes and planning a stack | [vdW Stack Designer](https://github.com/afylab/flakeid-designer) | It has a scan program and a stack designer. Magic Tool does not control a microscope |
| Highly customized figures, unusual fits | OriginPro, matplotlib | Far more flexible plotting and fitting |
| In-depth AFM processing, many file formats | Gwyddion | Many more formats and methods. Save as `.gwy` to measure thickness here |
| Complex layouts, DRC | KLayout | It opens our GDS / DXF files directly |
| Denoising, unmixing or clustering many spectra | RamanSPy, or the instrument's own WiRE | Magic Tool covers common peak fits, layer number, strain and maps |
| Institution-wide notebook with access control | eLabFTW or similar | Magic Tool is for one person or a small group |

## From flake to layout

| | Magic Tool | FlakeForge | vdW Stack Designer |
|---|---|---|---|
| Input | One or more optical images plus the chip design | Images of a chip with markers, plus the device shape | Microscope scan results |
| Covers | Alignment, tracing, contacts, automatic routing, GDS / DXF | Flake selection, device placement, routing, layout file | Flake screening, stack planning, overlap and short checks, KLayout export |
| Scale | One device at a time, every step editable | Whole chips, can run unattended | One stack at a time |
| Etching, AFM, Raman, transport analysis | Yes | Outside its scope | Not mentioned on its page |
| Licence | MIT | Described as open source in the paper | MIT |

## Where Magic Tool is weaker today

- The interface is in Traditional Chinese only (figures can be in English).
- On **real data**, only file reading, the Curie–Weiss fit and 121 published graphene spectra have been checked, not a comparison with software such as Origin. Most of the [table](validation.en.md) uses synthetic data.
- It has few users and one maintainer, so unusual files and workflows are more likely to hit problems.
- It does not find flakes automatically and does not control instruments.
