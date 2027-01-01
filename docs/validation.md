# HullForm 1.0 validation summary

This page records how HullForm 1.0 was checked before release. The checks are
those described in Chapter 7 of the manual; Chapter 10 summarizes the results.

## Geometry qualification

A 96-design Latin-hypercube experiment (32 monohulls, 32 catamarans and 32
trimarans) was built for each
geometry family, 192 builds in total, and checked against eight criteria:

| Check | Requirement | Result |
|---|---|---|
| G1 artifact identity | the build succeeded and every output file matches the digest recorded by the worker | 192/192 |
| G2 BRep validity | `BRepCheck_Analyzer` valid, one closed solid per hull, no free edges, positive volume | 192/192 |
| G3 parameter mapping | length, beam, depth, centre and keel height within 1e-6 m of the input (largest deviation found: 2e-10 m) | 192/192 |
| G4 components | assembly hulls are disjoint and their distance equals the construction clearance | 192/192 |
| G5 STEP | re-import valid, same solid count, every solid closed, relative volume difference <= 1e-7 | 192/192 |
| G6 IGES | re-import valid, same face count, bounding box within 1e-6 m | 192/192 |
| G7 STL | binary layout, finite coordinates, watertight with consistent orientation, bounding box within the 2 mm deflection | 192/192 |
| G8 reference identity | BRep byte-identical to the qualified reference build | 192/192 |

The three bundled examples and six additional batch designs give the same BRep
bytes as the qualified reference builds.

The whole qualification was repeated on 23 December 2026 on the
release-candidate code, which solves the hull sides in parallel, with the same
results.

## Reproducibility

The same input built with the same package, kernel and platform gives a
byte-identical `hull.brep`, and the same `design_sha256`, `point` and
`source_sha256`, whatever the number of fairing processes. STEP files carry a
write timestamp, so their bytes change between runs.

## Platforms

| Platform | Python | Status |
|---|---|---|
| Linux x86_64 (Ubuntu 22.04) | 3.12, 3.13, 3.14 | verified: tests pass, BRep identical across the three versions |
| Linux x86_64 | 3.10, 3.11 | not supported: BRep differs at rounding level (relative volume about 1e-16) |
| Windows x86_64 (Windows Server 2022) | 3.13 | verified on six designs |
| macOS 15, Apple silicon (arm64) | 3.13 | verified on six designs |
| macOS 15, Intel (x86_64) | 3.13 | verified on six designs |

The pinned CAD kernel is `cadquery-ocp==7.9.3.1.1`, which has wheels for Linux,
macOS and Windows. A platform is listed as verified only after the tests and the
three examples have been run on it. Python 3.12 and 3.14 were not run on Windows
and macOS.

On 1 January 2027 a clean installation on Windows and on both macOS
architectures passed the tests, built the three examples and three designs of
the monotone-transom family, and passed checks G1 to G7 with the tolerances
above. The same builds were then compared with the Linux reference:

| Quantity | Criterion | Largest difference found |
|---|---|---|
| `point`, `design_sha256`, solid and face counts | equal | equal |
| poles of the control nets | 1e-6 m | 4.2e-14 m |
| bounding box of every solid | 1e-6 m | 9e-16 m |
| volume of every solid | 1e-7 (relative) | 1.8e-15 |

The differences are at rounding level. `hull.brep`, `hull.stl` and
`source_sha256` are therefore not byte-identical between operating systems;
compare builds from different platforms through these quantities, not through
file digests.

## Known limitations

See the user guide (`docs/user-guide.md`, "Known limitations") and Chapter 7
of the manual. In short: the STL is not certified 2-manifold, sampled lines and
display meshes are for presentation, and global fairness (G2) is not certified.
