# bloodports / polymarket sdk

**polymarket sdk** is an independent bloodports project. Neither Polymarket nor the Blood language project sponsors or endorses it.

[Marketing banner](artwork/marketing-2400x1200.png) · [Square launch artwork](artwork/launch-1080x1080.png) · [Social preview](artwork/github-social-1280x640.png) · [Avatar](avatar/github-dark.png)

## Two positions, one outcome

The open diagonal separates two positions in a binary market. Read together, they draw a lowercase p. The gap turns vertical where the two planes meet the stem. Both outlines use whole units on a 16 × 16 grid, so the gap stays open at 16 pixels. Neither form stands for a particular price, probability or side.

| Mark | Dark surface | Light surface | Black | White |
|---|---|---|---|---|
| Emblem | [Red](svg/emblem-dark.svg) | [Red](svg/emblem-light.svg) | [SVG](svg/emblem-black.svg) | [SVG](svg/emblem-white.svg) |
| Project logo | [SVG](svg/primary-dark.svg) | [SVG](svg/primary-light.svg) | [SVG](svg/primary-black.svg) | [SVG](svg/primary-white.svg) |
| Wordmark | [SVG](svg/wordmark-dark.svg) | [SVG](svg/wordmark-light.svg) | [SVG](svg/wordmark-black.svg) | [SVG](svg/wordmark-white.svg) |
| Parent lockup | [SVG](svg/ecosystem-dark.svg) | [SVG](svg/ecosystem-light.svg) | [SVG](svg/ecosystem-black.svg) | [SVG](svg/ecosystem-white.svg) |

Use the emblem for small spaces, the horizontal mark to introduce the SDK and the parent lockup alongside other bloodports packages. Leave four grid units of clear space around the emblem. Keep the two planes the same color. The drop and plug belong to bloodports alone. The parent artwork and slash are preserved as supplied in all four variants.

The [transparent PNGs](png/) use height in pixels for sizing. For the emblem, height and width are equal. The [solid versions](backgrounds/) include clear space. For profile crops use the [dark](avatar/github-dark.png) or [light](avatar/github-light.png) square. The [favicon SVG](web/favicon.svg), [multi-resolution ICO](web/favicon.ico) and [Apple touch icon](web/apple-touch-icon.png) are ready for a browser.

[16](png/emblem-dark/16.png) · [32](png/emblem-dark/32.png) · [64](png/emblem-dark/64.png) · [128](png/emblem-dark/128.png) · [256](png/emblem-dark/256.png) · [512](png/emblem-dark/512.png) · [1024](png/emblem-dark/1024.png)

## Campaign artwork

| Placement | PNG | Editable composition |
|---|---|---|
| Marketing | [2400 × 1200](artwork/marketing-2400x1200.png) | [SVG](artwork/marketing-2400x1200.svg) |
| GitHub social preview | [1280 × 640](artwork/github-social-1280x640.png) | [SVG](artwork/github-social-1280x640.svg) |
| Social header | [1500 × 500](artwork/social-1500x500.png) | [SVG](artwork/social-1500x500.svg) |
| Launch | [1080 × 1080](artwork/launch-1080x1080.png) | [SVG](artwork/launch-1080x1080.svg) |
| Text-free banner | [2400 × 1200](artwork/text-free-2400x1200.png) | [SVG](artwork/text-free-2400x1200.svg) |

The two [dark](artwork/sculpture-dark.png) and [light](artwork/sculpture-light.png) illustrations are 1254 × 1254 text-free raster originals. They were generated from the finished emblem. In each composition the photograph is embedded and the mark, copy, URL and cursor are separate vector groups. All lettering is outlined. No installed fonts or external image requests are needed.

## Benchmark artwork

[Frame to checked quote](campaign/polymarket-quotes.png) · [Decoding](campaign/polymarket-benchmarks.png) · [Market replay](campaign/polymarket-replay.png) · [Memory and startup](campaign/polymarket-memory-startup.png) · [Development builds](campaign/polymarket-builds.png)

These five cards show local Linux measurements for v0.1.3 on the same AMD EPYC host. The quote and replay charts compare the v0.1.2 and v0.1.3 cores on Blood 0.0.29. Each pair of bars in the quote chart uses a separate scale. The asterisk on the other cards identifies the community Go SDK. Keep the workload labels, units and sampling notes visible when sharing. [Rebuild the cards](../benchmarks/README.md#rebuild-the-cards) to export outlined SVGs and double-resolution PNGs.

## README

The [dark](readme/header-dark.svg) and [light](readme/header-light.svg) headers bring the planes together once. The cursor pulses three times. Static PNGs support readers who prefer reduced motion. Copy the following fragment into a root README with this directory under `assets/`.

```html
<picture>
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="assets/readme/header-dark.png">
  <source media="(prefers-reduced-motion: reduce)" srcset="assets/readme/header-light.png">
  <source media="(prefers-color-scheme: dark)" srcset="assets/readme/header-dark.svg">
  <img src="assets/readme/header-light.svg" width="920" alt="polymarket sdk — Native Polymarket SDK for Blood. bloodports.org">
</picture>
```

GitHub manages the repository avatar and social preview independently of the files in a checkout.

## Palette and type

| Element | Value |
|---|---|
| Mark, slash and cursor | Blood red `#DC1F3A` |
| Ink | Near-black `#090909` |
| Paper | Warm off-white `#E3E1DD` |
| Secondary text on dark | Neutral gray `#AAAAAA` |
| One-color printing | `#000000` or `#FFFFFF` |

The custom lowercase wordmark repeats the diagonal of the stem in the p, l, a and t. The sdk suffix uses IBM Plex Mono SemiBold. Supporting copy uses IBM Plex Mono Regular. The organization tagline is “Everything runs in Blood.”

IBM Plex Mono © 2017 IBM Corp. [SIL Open Font License 1.1](licenses/IBM-Plex-Mono-OFL.txt).

## Editable studio scene

Open [the liquid sculpture](studio/polymarket-sdk.blend) in Blender 5.2.6 LTS. The two volumes follow the flat emblem's vertices. The 85 mm camera, lights, materials, suspended beads and reflective floor are editable. Press F12 to render the separate 3072 × 3072 studio study in Cycles.

### Equilibrium

<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="studio/equilibrium-still.png">
    <img src="studio/equilibrium.webp" width="480" alt="Two crimson volumes float above a black mirror and draw a lowercase p.">
  </picture>
</p>

[Four-second loop](studio/equilibrium.webp) · [Still frame](studio/equilibrium-still.png)

Each liquid surface moves in depth while the outline follows the same flat grid. The counter and diagonal gap stay clear. The camera remains fixed. The loop contains 96 individually rendered frames at 24 fps. When embedding it in a page, offer the still frame for readers who prefer reduced motion.
