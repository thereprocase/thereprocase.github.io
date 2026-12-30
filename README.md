# thereprocase project index

**[Explore the projects](https://thereprocase.github.io/)**

The public project directory, grouped by what each project does. Every listed
repository has a landing page with its current status, source, and useful links.
The E13 spool wall rack has a dedicated hardware feature, original engineering
figures and local CAD downloads.

All sites use the supplied Gridline design system, with labeled render panes,
semantic color blocks, sticky project navigation and ruled project registers.
Layouts adapt from 280-pixel phones through 4K; links and actions have persistent
visual cues. See
[Gridline maintenance notes](GRIDLINE.md) for the shared assets and publishing flow.

| Category | Featured projects |
| --- | --- |
| Hardware & mechanisms | [Precision 5680 desk dock](https://thereprocase.github.io/5680-dock/), [Laptop wall mount](https://thereprocase.github.io/dell-5560-wall-mount/), [Spool wall rack / E13](https://thereprocase.github.io/spool-wall-rack/), [TPU paver feet](https://thereprocase.github.io/paver-feet/), [P1S squash-ball cradles](https://thereprocase.github.io/p1s-feet/), [Conformal pegboard anchor](https://thereprocase.github.io/peg/) |
| Agent collaboration | [Trio / nth](https://thereprocase.github.io/projects/trio/), [Lord of the Code](https://thereprocase.github.io/projects/lord-of-the-code/) |
| CAD tools | [Fillaprint](https://thereprocase.github.io/fillaprint/) |
| Developer tools | [Claude Code status line](https://thereprocase.github.io/claude-statusline/) |
| Flight simulator | [Airports and agent skills](https://thereprocase.github.io/flightsim/) |
| Home automation | [Bambu Bridge](https://thereprocase.github.io/bambu-bridge/) |

The index itself is linked in the footer.

## Development and publishing

- `npm ci`, then `npm run dev` for development.
- `npm run build`, then `node scripts/export-pages.mjs` to prepare `docs/`.
- GitHub Pages serves the committed `docs/` export on `main`.
- Project content and categories live in `lib/projects.ts`; landing pages share
  `app/projects/[slug]/page.tsx`.
- The export helper adds directory index aliases for the canonical URLs. This
  avoids a trailing-slash prerender redirect in the current Vinext beta while
  retaining its generated static output.
- Commit source and public output together. Keep `docs/.nojekyll`.

No server runtime, API keys, analytics, or visitor accounts are needed.

## Spool wall rack

`components/spool-rack-project.tsx` supplies the dedicated `/spool-wall-rack/`
page and its `/projects/spool-wall-rack/` directory alias. Original CAD renders,
scientific figures and geometry are copied from the pinned E13 source revision
by `scripts/sync-spool-rack.mjs <spool-wall-rack checkout>`; the script verifies
the working files against that published commit. The accompanying provenance
record lists source paths, dimensions, file sizes and SHA-256 hashes.
Run `python scripts/package-spool-stls.py` after syncing to create the verified,
reproducible STL fallback bundle and add its checksum to that record.

Review the page's numerical claims and print instructions before advancing the
source revision. Preserve original scientific scales and qualification limits.

## Flight simulator page

`public/flightsim/` is a standalone static page for the KMVL and KPBG scenery and the
MSFS agent skills. The published copy lives at `docs/flightsim/`. Update both copies
together. Versions, license lines and the skill table follow the three source repositories.

## P1S squash-ball foot

`public/p1s-feet/` is a standalone static prototype page with a locally vendored
Three.js viewer, parameterized deflection calculator, and CAD/source downloads.
The published copy lives at `docs/p1s-feet/`. Update both copies together; normal
builds preserve the public files. It does not require a React route or a change
to the project-registry export count. `README.md` within that directory records
the sizing assumptions, limitations and reproduction instructions. Advance the
CAD, calculation JSON, source bundle and displayed revision together.

The default foot viewer now loads versioned `p02/` assets. P01 remains at
`p01.html` with its original model files and separate viewer/calculator scripts.
`review/` contains the isolation study, full uncertainty sweep, plots and
reproducible analysis source. Its force-transmission results are model outputs,
not measured sound reductions; preserve the clearance and material qualifications.

## Fillaprint

`public/fillaprint/` contains the FDM font showcase, live type tester,
print-size calculator and downloads. `python scripts/sync-fillaprint.py <font-checkout>`
copies assets from the pinned public font commit, reads the release version and
label from the fonts' name table and `beadjoint/release.py`, rebuilds the release
ZIP by running the font repo's own `tools/package_release.py` against an export
of the pinned revision, and writes the provenance record. It also updates the
version markers and download links in `index.html`, so those strings are never
hand-typed. Every check (font/release version match, the release ZIP's hash,
the marker counts in `index.html`) runs against a scratch staging directory
before anything is written to `public/fillaprint/`, so a failed sync — a bad
revision, a version mismatch, a bad ZIP — leaves it untouched rather than
half-updated. The sync only adds or replaces files; it never deletes an
older release's `downloads/Fillaprint-*.zip`, since outside links point at
past release URLs directly and AGENTS.md says to preserve downloads.
`provenance.json`'s asset list only ever names the *current* release's ZIP
(the one this run built) - older archives stay on disk, unlisted there, until
a maintainer decides to remove one on purpose. Advance the source pin when
updating fonts or specimens, then build and export `docs/` with the rest of
the site.

Artwork is built with `python scripts/build-fillaprint.py` from the released fonts.
The launch page includes wordmarks, label applications, and licensed font downloads.

Both scripts' dependencies are pinned in `scripts/requirements-fillaprint.txt`
(the same `fonttools`/`pillow` versions as the font repo, plus `uharfbuzz` for
shaping). Install with the frozen, script-less form so a dependency's install
hooks never run:

    python -m pip install --only-binary=:all: -r scripts/requirements-fillaprint.txt

Section 11 walks contributors through the font repository's local glyph tuner.
Its screenshots live in `public/fillaprint/tuner/` with a source record of the
tuner revision, the demonstration edit and file hashes. The font sync does not
touch that directory; recapture the screenshots when the tuner interface changes,
then run `python scripts/webp-tuner-screenshots.py` to regenerate their WebP
siblings and `tuner/webp-provenance.json` (same quality and savings floor as the
showcase images; it never touches the PNGs or `tuner/provenance.json` itself).

## Kraken AMS remix

`public/kraken/` contains the v5 PCTG section (release pctg-print-2026-10-28) and the dated ASA print and assembly guide, actual accepted-CAD illustrations and final-plate toolpath previews. The project registry links to `/kraken/`; GitHub Release assets remain in `thereprocase/kraken-remix-ogAMS`. Keep the release tag, download hashes, settings and physical acceptance limits synchronized with the checked print package. Build and export `docs/` with the rest of the site.

## Kraken spool rings and nut

`public/kraken-rings/` is a static generator for Kraken spool centering rings (45–95 mm in 0.1 mm steps; pentagon rings for cardboard hubs, spring-finger rings for hard plastic hubs; normal 2.2 / 0.6 mm or skinny 0.4 / 0.4 mm flange sets), a thicker-flange spool nut and a custom spoked spool gear, remixed by Repro from humebeam's Kraken under CC BY-NC 4.0. It reuses the gridfinity generators' Manifold worker, settings link, ZIP helper and Three.js preview. `scripts/build-kraken-ring-assets.py` writes its geometry inputs from the kraken-remix-ogAMS checkout; `scripts/check-kraken-rings.mjs` checks the kernel and compares it with the Python generators. See its README. The published copy is `docs/kraken-rings/`; update both copies together.

## Gridfinity build tray

[Gridfinity build tray](https://thereprocase.github.io/gridfinity-build-tray/) is a
portable 4×4 carrier with magnetic bins, stacking, and slim or recessed receiver
lids. V5 CAD sources, STL/STEP downloads, assembly instructions and validation
evidence live in [`public/gridfinity-build-tray/`](public/gridfinity-build-tray/),
mirrored in `docs/gridfinity-build-tray/`. The carrier uses two bonded prints;
physical fit and joint strength remain untested. Keep both static copies and
the release provenance synchronized.

## P1S USB light riser

`public/p1s-riser/` contains the current R13 update 10 four-piece frame,
lift-in diffusers, actual CAD viewers, STEP/STL parts and assembly notes.
Run `python scripts/sync-p1s-riser-r13.py <greenfield-13-directory>` against
checked source geometry, then build and export `docs/`. The sync checks CAD
results, copies geometry unchanged, records hashes and strips local machine
paths from public viewer metadata. The current complete model is for an 8 mm
strip; 10/12 mm optical sections are checked but are not complete kits.

The earlier Draft 11 downloads remain at their existing URLs. Its entry pages,
viewers and old full-printer light simulation redirect to their current replacements.
Do not republish them as current geometry. Physical fitting and fresh slicing
are still pending for R13 update 10; no toolpath checks from Draft 11 carry over.

`scripts/check-p1s-riser-r13.py` checks current responsive layouts, all 14
viewers and the light toggle, legacy redirects, download hashes and local links in the exported site.

The reusable PC visor support prototype has its own six-view page at
`/p1s-riser/pc-support/`. Run `scripts/sync-p1s-support.py <support-u3-directory>`
after syncing the frame assets. If the support tab was not already staged in
the private review, rerun the main sync to include it. Three puzzle-keyed pieces fit all four quarters in
CAD; the package includes a small release-test coupon pair. The 0.06 mm bare
gap must be reconciled with coating thickness and the actual sliced layer
underside. Release, repeated use and printhead clearance remain untested.

The vase-printed diffuser prototype has its own five-view page at
`/p1s-riser/vase/`. Run `scripts/sync-p1s-vase.py <vase-u5-directory>` after
the private review is packaged. Four straights print tilted 30° about their
lower edge in two paired vases; four corners print upright in one vase. The
sync requires passing fit and G-code checks and strips local paths from viewer
metadata. Trimming, fit and print quality remain physically untested.

PC support prototype 3 retains a 2 mm design border around the full visor
footprint. The exported-mesh coverage check measures at least 1.5 mm with ±0.2 mm placement play at the
assembled perimeter on all four quarters and separately checks the narrow
puzzle seams. The top-down overlay shows the actual visor projection.

R13 update 10 narrows the lower foot from 17.3 to 14.8 mm and the straight
section from 38 to 34.2 mm. Outside dimensions are 390.4 × 358.4 mm; the glass
pocket stays 387 × 355 mm. The retaining rim is 1.7 mm thick and 1.5 mm high,
for 25 mm overall height. The 3.1 mm bridge, glass seat Z23.5 and visor
underside Z14.5 remain. The light channel moves 2.5 mm outward on straight
runs; the diffuser and PC support corner are updated to match. The exterior
flare starts at Z3.7, above an assumed 3.5 mm printer lip whose actual height
still needs measuring. The comparison viewer shows both actual CAD sections.
The support archive includes matching test coupons. Hot creep and release
still need physical checks.
