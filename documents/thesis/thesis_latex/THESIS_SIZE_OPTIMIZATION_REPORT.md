# Thesis Size and Compilation Optimization Report

Project: `D:\Desktop\100%\thesis_latex\` (Overleaf upload folder)
Date: 14 December 2026

**Compilation was not run.** No TeX is installed on this machine, so no compile time was measured and no claim is made that the project compiles. Every estimate below is reasoning, not measurement.

## 1. Original size

| Item | Size |
|---|---|
| Whole folder before (disk usage) | 10.5 MB |
| `figures/` before (file bytes) | 10.36 MB, 50 files |
| Everything outside `figures/` | about 0.26 MB (chapters, class file, logo, bib) |

The project was never large. Overleaf's message concerns **compile time**, not file size, so the size reduction below is modest by design (only lossless changes were allowed for screenshots).

Largest files before:

| File | Size | Referenced by thesis? |
|---|---|---|
| `shot_home.png` (1400x3808) | 2,295 KB | No (replaced by new screenshots) |
| `roomfit-homepage.png` | 1,249 KB | Yes |
| `roomfit-home-shop-by-room.png` | 680 KB | Yes |
| `shot_invalid_upload.png` | 535 KB | Yes |
| `shot_valid_preview.png` | 532 KB | Yes |
| `shot_product.png` (1400x3172) | 346 KB | No |
| `shot_scanner_step.png` | 324 KB | Yes |
| `shot_room3d.png` | 285 KB | Yes |
| ten `fig_*.pdf` diagrams | 42-74 KB each, 0.5 MB total | Yes (now replaced by PNG) |

## 2. Screenshots and images

Method: lossless only. Metadata chunks (sRGB, etc.) were stripped and each PNG was re-saved with maximum zlib optimisation; where a smaller palette or greyscale encoding gave **identical pixels** it was used. Every output was compared pixel by pixel with its source. No resizing, no JPEG conversion, no change of dimensions. No upscaling.

* All 26 `roomfit-*` screenshots (1366 px wide) and the 9 older `shot_*` screenshots: dimensions unchanged, pixels identical. 24 files shrank by 1-3 % (about 2 KB each; total about 70 KB). `roomfit-homepage.png` (1.2 MB) and `roomfit-home-shop-by-room.png` (0.67 MB) contain photographs and cannot be reduced losslessly by more than 1-2 %.
* Resolution is appropriate: the screenshots are displayed at about 6.1-6.3 in wide, which gives 218-227 dpi, so no downscaling was necessary (and none was done, to protect text legibility).
* The two JPEG detection images (640 px) were left as they are.

## 3. Diagrams exported as PNG

All 10 final diagrams now exist as PNG in `figures/`, taken from the 300 dpi Matplotlib exports of the editable sources in `thesis_diagrams_regenerated/`. Alpha channel flattened onto white (the exports were already fully opaque), pixel-identical to the exports, lossless palette/greyscale encoding. Aspect ratio identical to the PDF versions (render comparison of every PDF against its PNG source diagram: identical size and content).

| File | Pixels | Encoding | Size |
|---|---|---|---|
| `fig_use_case.png` | 1881 x 2490 | 8-bit palette | 218 KB |
| `fig_class.png` (unified class diagram) | 2880 x 1686 | 8-bit palette | 264 KB |
| `fig_sequence.png` | 1881 x 1800 | 8-bit palette | 81 KB |
| `fig_activity.png` | 1881 x 2529 | 8-bit palette | 120 KB |
| `fig_package.png` | 1881 x 2490 | 8-bit palette | 67 KB |
| `fig_architecture.png` | 1881 x 2325 | 8-bit palette | 120 KB |
| `fig_erd.png` | 1881 x 1575 | 8-bit palette | 85 KB |
| `fig_dfd0.png` | 1881 x 1470 | 8-bit greyscale | 55 KB |
| `fig_dfd1.png` | 1881 x 2541 | 8-bit palette | 129 KB |
| `fig_dfd2.png` | 1881 x 1770 | 8-bit palette | 76 KB |

All are 300 dpi (6.27 in wide; the class diagram 9.6 in for its landscape page), white background, black text. Total 1.2 MB. The state transition diagram is absent.

## 4. LaTeX changes

* `sections/chapter2.tex` (1 diagram) and `sections/chapter3.tex` (9 diagrams): `\includegraphics{fig_*.pdf}` changed to `fig_*.png`. Width, height limits, `keepaspectratio`, captions, labels and references are unchanged. The unified class diagram stays in its landscape page.
* No package was removed (see section 7). `styles/comsats-fyp.cls`, `preamble.tex`, `main.tex` and the metadata are untouched.

## 5. Files removed (each verified unreferenced first)

13 files, 3.6 MB in total, all backed up outside the project (`...\scratchpad\figures_backup_pre_optimization\`):

* `shot_home.png`, `shot_product.png`, `shot_input_photo.jpg`: unreferenced old screenshots.
* Ten `fig_*.pdf`: no longer referenced. The vector originals and the editable Python sources are kept in `thesis_diagrams_regenerated/` (output and src folders), and the PDF copies were verified to render identically to those originals before removal.

No folders were created or removed. Editable diagram sources were not touched.

## 6. Result

| Item | Before | After |
|---|---|---|
| `figures/` file bytes | 10.36 MB (50 files) | 8.27 MB (47 files) |
| Whole folder (disk usage) | 10.5 MB | 8.5 MB |
| Image files included in the build | 47 (10 PDF, 37 PNG/JPG) | 47 (10 PNG diagrams, 35 PNG, 2 JPG) |
| Files in the upload not used by the thesis | 13 | 0 |

## 7. Compile time: what can and cannot be said

* **Likely helpful (not measured):** diagram files are now opaque 8-bit PNGs without an alpha channel and without interlacing. pdfTeX can copy such PNG data into the PDF without decoding it, whereas RGBA PNG would need the alpha channel split. The ten diagrams are the images most affected. The PDF diagrams were already cheap to include, so this change is mainly about meeting your PNG requirement and is **not** expected to give a large speed-up. Removing 13 unused files and 2 MB cuts upload and indexing time slightly.
* **Where the compile time really goes (analysis, not measurement):** 67 captioned `longtable` tables (longtable needs repeated passes), the table of contents and two lists, hyperref, 47 images, BibTeX with 25 entries, and the landscape page. Most of the packages are loaded by the university class file `comsats-fyp.cls`, which must not be edited (for example `listings`, `algorithm`/`algpseudocode`, `pdfpages`, `framed`, `environ`, `amsmath`). They cannot be removed without touching the class. No package in `preamble.tex` is unused (`pdflscape` is needed for the class diagram page).
* The thesis has no TikZ, so no diagram is regenerated during compilation.
* **Practical Overleaf measures (no code change):** in the Overleaf menu set the compiler to pdfLaTeX, and while editing use "Fast [draft]" mode (images are replaced by placeholders, which is what makes the biggest difference for image-heavy documents) and "Stop on first error". Do a normal compile only for final checks. Compile time per run is capped on the free plan, so if even the first run times out, compile in draft mode first so the auxiliary files exist, then compile normally.

## 8. Verification (static)

* 47 image inclusions, 47 existing files, no missing image; 67 tables in chapters (plus the abbreviations table), 47 figures, 114 captioned floats with unique labels, 0 undefined and 0 duplicate references; every first reference still names its caption.
* Environments and braces balanced in all chapters.
* All 10 diagrams exist as PNG, 8-bit, no alpha, not interlaced; no state diagram file or reference.
* Title in `metadata.tex` unchanged: "Augmented Reality Based E-Commerce Platform for Furniture".
* List of Figures and List of Tables remain automatic (`\listoffigures`, `\listoftables` in `frontmatter.tex`).
* **Not verified:** compilation, rendered appearance of the PNG diagrams in the PDF, and compile time.

## 9. Remaining opportunities

* `roomfit-homepage.png` (1.2 MB) and `roomfit-home-shop-by-room.png` (0.67 MB) hold photographs. A near-lossless JPEG (quality 95) would cut them to about 250 KB each. I did not do this because you asked for no JPEG screenshots.
* Fewer longtables, for example merging the 15 use case and 12 requirement specification tables, would reduce passes, but that restructures content and was not done.

## 10. Risks and quality notes

* The change is lossless for every screenshot and diagram, so there is no loss of quality. The only visual effect is the PDF-to-PNG switch for diagrams: vector text becomes 300 dpi raster text. It is sharp at 100 % print size, but zooming far into a PDF will show pixels.
* The diagram PNGs are palette PNGs. pdfTeX supports them; if Overleaf shows any image error, tell me and I will re-save them as RGB.
* **Pre-existing defect seen during checking:** in `fig_sequence.png` the last lifeline header "Recommendation Service" is slightly wider than its box (the word is clipped at the edges). It also existed in the PDF. Fixing it requires editing the diagram source outside `thesis_latex`, so I did not touch it. Say so if you want it fixed.
* The previous report's remaining issues (small screenshot text in print, Turnitin report, bibliography spot-check) still stand.
