# HullForm 1.0 user guide

HullForm is a parametric geometry generator. It turns a YAML hull definition
into closed OpenCASCADE solids and standard CAD exchange files. It does not
compute hydrostatics, equilibrium or stability (see the HullStat project).

## Inputs

A design is one YAML file with an `assembly` (`schema_version: hullform-0.1`):

- `configuration`: `monohull`, `catamaran` or `trimaran`.
- `hulls`: one entry per hull, with `id`, `slot`, `role`, `side`,
  `relation` (`independent`, or `mirrored` with a `source`), a `transform`
  (translation x, y, z in m; no rotation) and a
  `geometry` block: `principal_dimensions` (length, beam, depth,
  `design_draft`, origins), `longitudinal_shape`, `section`, `bow`, `stern`,
  `bulb`, `discretization` and `terminal_design`.
- Every hull needs `geometry.terminal_design` (profile
  `displacement_terminal_v1`) naming one of four geometry families:

  | Family | Monohull | Multihull | Design space |
  |---|---|---|---|
  | reference | `round_bilge_monohull_v1` | `round_bilge_multihull_v2` | `round_bilge_assembly_space_v2` |
  | monotone transom | `round_bilge_monohull_v2` | `round_bilge_multihull_v4` | `round_bilge_assembly_space_v4` |

  The bundled examples use the reference family. Both families were
  qualified on the same 96-design experiment.
- Some fields have a single value in this release and are kept so that files
  stay complete and explicit: no bulb (`bulb.enabled: false`, zero sizes),
  discretization 19 stations and 30 section points, round sections without
  chine, tumblehome 0, deck half-breadth and roundness 1, cosine station
  distribution, transom draft and rake 0, baseline and longitudinal origin 0.
  The schema lists each as a constant; any other value is rejected.

`design_draft` is a geometric datum (design waterline). It is recorded with the
design but HullForm does not use it for any calculation.

Coordinates: right-handed, x forward, y to port, z up
(`hullform-rh-x-forward-y-port-z-up-v1`), origin at assembly midships,
centreplane and baseline. Inputs are in metres and degrees; CAD files are in
millimetres.

`hullform schema` prints the JSON Schema; `hullform validate`, `show` and
`resolve` check, normalise and resolve a file without building it.
`validate` applies the same checks as `build` short of the CAD kernel (schema,
model and the design envelope of the family), so a file it accepts is one that
`build` will attempt.

## Commands

| Command | Purpose |
|---|---|
| `hullform examples --output DIR` | write the three example YAML files |
| `hullform validate FILE` | schema, model and design-envelope checks (the checks `build` runs before CAD) |
| `hullform build FILE --output DIR` | build the solids and all exports |
| `hullform inspect BUILD --output DIR` | lines plan, 3D views and HTML viewer from a saved build |
| `hullform batch PLAN --output DIR [--prepare-only]` | build up to 256 designs from a versioned design space |
| `hullform doctor` | check the OCP runtime |

Output directories are never overwritten. Every build writes
`build_diagnostic.json` (success, or the first failing check, with the worker
exit status); a failed build keeps its directory with that file, the worker
logs and any partial files.

### Build speed and parallel surface fairing

Each build solves the master surface of every distinct hull side (port and
starboard of each different hull) on the host before the OCP worker builds
the solid. These solves are independent, so a build runs them in parallel
processes: up to four, never more than the CPU count. The surfaces, and hence
the BRep and STL files, are bitwise identical to a serial solve.

Set `HULLFORM_FAIRING_WORKERS=1` to keep every solve in the calling process,
for example when many builds already run side by side; any positive integer
sets the cap. The CAD kernel part of a build (solid, checks, exports) stays
single-threaded.

## Build outputs and checks

| File | Content |
|---|---|
| `hull.brep` | canonical OCCT geometry (mm), one solid per hull |
| `hull.step`, `hull.iges` | exchange geometry (mm) |
| `hull.stl` | binary triangulation, 2 mm linear and 0.15 rad angular deflection |
| `construction.json` | construction diagnostics per hull and side |
| `validation.json` | geometry and export checks |
| `geometry_manifest.json` | input, provenance, runtime and file digests |
| `ocp_request.json`, `ocp_result.json` | worker request and result |
| `build_diagnostic.json` | build outcome: success, or the first failing check and the worker exit status |
| `ocp_progress.json`, `worker.*.log` | worker progress and logs |

The build runs in an isolated worker process and fails unless:

- the assembly passes `BRepCheck_Analyzer`, has one closed solid per hull and
  positive volume;
- the STEP file re-imports with the same solid count and a relative volume
  difference of at most 1e-7;
- the IGES file re-imports as a valid shape with the same face count;
- the STL file is a consistent binary file with at least one triangle;
- every artifact digest matches the worker result.

## Inspection

`hullform inspect` re-reads a successful build (verifying every digest),
samples stations, buttocks and waterlines on the BRep and writes
`lines_plan.svg`, `complete_hull.svg`, `index.html` and
`inspection_data.json`. The display mesh and sampled sections are for
presentation; they are not fairness or accuracy certificates.

## Identity and provenance

- `surface_geometry.design_sha256` and `point` in `ocp_request.json` identify
  the design data. They are digests of data only, independent of the code
  version.
- `surface_geometry.code_sha256` (schema version 2) lists the digests of the
  geometry-construction modules by package path.
- `ocp_request.json` `code_sha256` is the full package inventory. It checks
  that host and worker run the same code and changes with any code change.
- `surface_geometry.source_sha256` is the digest of the serialized control
  nets and solve diagnostics; it is reproducible on the same platform.
- A monotone-transom design records `geometry_family_provenance`: its
  reference-family projection (`reference_validation_point`,
  `reference_projection_sha256`) and the transom fit method
  `monotone_increment_nnls_v1`.
- Batch case identifiers depend on the design-space descriptor (including the
  template) and the sample vector.

## Known limitations

- Only the four families above, round-bilge sections with a dry, unraked
  planar transom, and translation-only placements are supported.
- STL files are watertight and consistently oriented, but strict
  2-manifoldness is not certified: BRepMesh can emit one degenerate triangle
  per hull, and float32 coordinates can merge sub-0.1 mm stem triangles. The
  STL volume differs from the BRep volume by up to about 1e-3 (relative) at
  the 2 mm deflection.
- STEP files carry a write timestamp, so their bytes differ between runs; the
  BRep is the reproducible artifact.
- The pinned OCP distribution is `cadquery-ocp==7.9.3.1.1`. Wheels exist for
  Linux, macOS and Windows; see `docs/validation.md` for which platforms were verified.
