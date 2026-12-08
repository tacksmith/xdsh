# Independent candidate check — 2026-09-27

Recommendation: a feasible **bounded summary-statistical reproduction**, with independent model fitting explicitly excluded. This candidate is suitable only if the comparison accepts reanalysing the author's public intermediate data. It must not be labelled full-paper reproduction or raw-count-to-result replication. No benchmark, installation, remote connection or analysis was executed during this investigation.

## Paper and frozen sources

Dos Santos SJ, Murariu AC, Silverman JD, Gloor GB. *Not every gene is special: Modelling scale controls the false discovery rate when analysing high-throughput sequencing data*. PLOS Computational Biology 22(9):e1014728, published 8 September 2026. DOI: [10.1371/journal.pcbi.1014728](https://doi.org/10.1371/journal.pcbi.1014728). The publisher provides open-access full text and figure/table targets. [Publisher](https://journals.plos.org/ploscompbiol/article?id=10.1371/journal.pcbi.1014728)

Author repository: [amurariu/usri](https://github.com/amurariu/usri). Public GitHub API inspection on this date resolved `main` to commit `cd6bea20edc6436062af6a0e9995ec9b62a34a18`; use this revision for every competitor. The README explains that large per-iteration model outputs are omitted but summary objects are included. [README](https://github.com/amurariu/usri/blob/cd6bea20edc6436062af6a0e9995ec9b62a34a18/README.md), [tree/size metadata](https://api.github.com/repos/amurariu/usri/git/trees/cd6bea20edc6436062af6a0e9995ec9b62a34a18?recursive=1)

## Verified data availability and size

The primary bounded input is [all_minDifferenceSig.Rda](https://raw.githubusercontent.com/amurariu/usri/cd6bea20edc6436062af6a0e9995ec9b62a34a18/data/all_minDifferenceSig.Rda), **293,437 bytes**. An unauthenticated HTTPS GET streamed the complete file and returned exactly this byte count, matching GitHub's metadata. This is an author-produced intermediate summary dataset, not raw RNA sequencing data. No controlled-access download is needed for this scope.

Additional inputs for a separate, broader BRCA cached-result scope are available in the same pinned `data/` directory: `brca.a2.u.Rda` 10,989,746 bytes; `brca.a3.u.Rda` 3,835,517 bytes; `TCGA-BRCA_geneLookupAll.txt` 2,083,337 bytes; and two NCG cancer-gene lookups totaling 58,699 bytes. Sizes were checked through GitHub metadata; their binary contents were not downloaded. The raw BRCA count matrix is **38,425,851 bytes**, with conditions **1,456 bytes**, but downloading small inputs does not establish inexpensive fitting. [Pinned data directory](https://github.com/amurariu/usri/tree/cd6bea20edc6436062af6a0e9995ec9b62a34a18/data)

## Concrete common task

Give all three agents the same paper, pinned commit, small intermediate input, deliverables and time budget:

1. Reproduce Figure 4A's PD1 immunotherapy density panels and Figure 4B's minimum-difference versus gamma summary plot from the public intermediate input.
2. Recompute the Table 2 regression coefficients/intercepts and standard deviations using the author's per-iteration alignment and filtering rules. Export machine-readable CSVs, not only pictures.
3. Compare numeric results against the published targets, explain the biological interpretation and document every code adaptation. Export a runnable script, environment manifest and a short limitations report.

Author implementation: [0_fig_density_plots.R](https://github.com/amurariu/usri/blob/cd6bea20edc6436062af6a0e9995ec9b62a34a18/code/0_fig_density_plots.R). It downloads the single intermediate input, excludes `sccyto`, removes problematic infinite values, groups by tool/dataset/gamma and fits linear regressions. CPU-only operations are visible in the script; no GPU or neural-network dependency appears. The author comments describe 200 directional minimum-difference values per tool/gamma/dataset (two per permutation). Preserve this structure when recomputing Table 2.

Numerical checks include immunotherapy scale-naive mean minimum differences approximately 0.34 (ALDEx2) and 0.36 (ALDEx3), and reported average regression slopes approximately 2.34 and 1.59. Use published rounding rather than exact float equality. Figure 4B aggregates TCGA datasets; do not silently average different populations. [Figure 4 and Table 2](https://journals.plos.org/ploscompbiol/article?id=10.1371/journal.pcbi.1014728#pcbi-1014728-g004)

## Versions, seeds, constraints

The paper reports R 4.5.1, ggplot2 3.5.2 and manual Inkscape edits. The small scope needs R plus `stringr`, `dplyr`, `RColorBrewer`, `ggplot2`, `patchwork`; no ALDEx installation is required when reanalysing cached summaries. Freeze package versions identically before launching the comparison. The manuscript's model-fit versions/seeds are relevant only if expanding the scope; do not claim they were independently reproduced here. [Methods](https://journals.plos.org/ploscompbiol/article?id=10.1371/journal.pcbi.1014728#sec005)

The script hardcodes the author's repository directory, uses mutable `main` download URLs, and comments out PNG export commands. Adapt these mechanically to isolated local paths and pinned URLs, then explicitly save plots. Manual publication figure editing prevents pixel-perfect output from being a sensible acceptance criterion. The supplementary final plotting section also contains `element_text(..., size = )`; restrict to Figure 4/Table 2 or document the repair if executing that section. [Author figure script](https://github.com/amurariu/usri/blob/cd6bea20edc6436062af6a0e9995ec9b62a34a18/code/0_fig_density_plots.R)

Planning estimate: **1–3 hours agent elapsed time**, mostly environment setup, code adaptation, verification and reporting. This is an estimate, not measured runtime. The actual summary computation should be modest, but no installation or run has verified platform compatibility.

The larger raw-count alternative is not yet qualified: the BRCA analysis script describes 224 samples, 60,483 initial genes, 21,813 filtered genes and 128 Monte Carlo instances. Its PTEN CLR section uses `set.seed(2025)`, but memory/time for independent full fitting remain unverified. The complete paper runs 100 permutations across 11 datasets and multiple methods, and is outside this proposed time budget. [BRCA analysis script](https://github.com/amurariu/usri/blob/cd6bea20edc6436062af6a0e9995ec9b62a34a18/code/0_fig_DAunpermuted.R)

If the user's meaning of reproduction requires refitting biological models from primary counts, choose another candidate; this note establishes a small and honest 2026 alternative, not that stronger requirement.
