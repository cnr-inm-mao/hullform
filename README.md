<p align="center">
  <img src="https://raw.githubusercontent.com/cnr-inm-mao/hullform/v1.0.0/assets/hullform-logo.png" alt="HullForm logo" width="434">
</p>

# HullForm

[![CI](https://github.com/cnr-inm-mao/hullform/actions/workflows/ci.yml/badge.svg)](https://github.com/cnr-inm-mao/hullform/actions/workflows/ci.yml)
[![PyPI version](https://img.shields.io/pypi/v/hullform)](https://pypi.org/project/hullform/)
![Python 3.12–3.14](https://img.shields.io/badge/python-3.12%E2%80%933.14-blue)
[![License: BSD-3-Clause](https://img.shields.io/badge/license-BSD--3--Clause-blue)](https://github.com/cnr-inm-mao/hullform/blob/v1.0.0/LICENSE)
[![Manual](https://img.shields.io/badge/manual-PDF-2a8c82)](https://raw.githubusercontent.com/cnr-inm-mao/hullform/v1.0.0/docs/HullForm_Manual.pdf)

**Parametric hull geometry for monohulls, catamarans and trimarans.**

HullForm turns a short, bounded vector of design coordinates, written as YAML,
into closed OpenCASCADE solids. It exports BRep, STEP, IGES and STL, checks
every solid and every exchange file, and draws lines plans and 3D views. The
same input contract covers a monohull, a catamaran and a compact trimaran.

<p align="center">
  <img src="https://raw.githubusercontent.com/cnr-inm-mao/hullform/v1.0.0/assets/hullform-configurations.png" alt="The three example assemblies: monohull, catamaran and compact trimaran" width="100%">
</p>

## Installation

Install HullForm with Python 3.12 or newer. All dependencies, including the
OpenCASCADE bindings (`cadquery-ocp`), come from pip; no CAD application is
needed.

```bash
pip install hullform
hullform doctor
```

`hullform doctor` checks the pinned OCP version and builds a test solid. From a
source checkout, use `python -m pip install .`.

## Quick start

Write the three example inputs, then validate, build and inspect the monohull:

```bash
hullform examples --output hull-inputs
hullform validate hull-inputs/monohull.yaml
hullform build hull-inputs/monohull.yaml --output monohull-build
hullform inspect monohull-build --output monohull-views
```

Open `monohull-views/index.html` for the hull and its stations, buttocks and
waterlines, and `monohull-build/hull.step` in any CAD viewer. Design batches
run with `hullform batch plan.yaml --output batch-dir`. Chapter 2 of the
[manual](https://raw.githubusercontent.com/cnr-inm-mao/hullform/v1.0.0/docs/HullForm_Manual.pdf) walks through the first build.

## What HullForm produces

A build directory contains:

- `hull.brep`, the canonical geometry (mm), one closed solid per hull;
- `hull.step`, `hull.iges` and `hull.stl` for exchange, each re-read and
  checked against the native solid;
- `validation.json` with solid and face counts, enclosed volume and the export
  checks;
- `construction.json` with seam continuity, transom fit and assembly
  clearances;
- `geometry_manifest.json`, `ocp_request.json` and `ocp_result.json` with the
  normalized input and the SHA-256 identity of the input, the code and every
  output.

A build that fails keeps its directory with `build_diagnostic.json`, naming the
first failing check.

## Supported input

| Representation | Formats | Route |
|---|---|---|
| Hull assembly | `.yaml` (`hullform-0.1`, metres and degrees) | `hullform build`: input checks, spline surfaces, OpenCASCADE solids |
| Design vector | Python sequence applied to a template assembly | `apply_assembly_vector`, then the same build |
| Design plan | `.yaml` with one template and up to 256 design vectors | `hullform batch`, one build per vector |

An input outside the supported envelope is rejected before the CAD kernel
starts, with the field and the reason; `hullform validate` runs the same checks
without building. HullForm does not read or repair existing CAD geometry.

## Supported configurations

| | Monohull | Catamaran | Compact trimaran |
|---|---|---|---|
| Hull form | ![Monohull](https://raw.githubusercontent.com/cnr-inm-mao/hullform/v1.0.0/examples/monohull/hull.png) | ![Catamaran](https://raw.githubusercontent.com/cnr-inm-mao/hullform/v1.0.0/examples/catamaran/hull.png) | ![Compact trimaran](https://raw.githubusercontent.com/cnr-inm-mao/hullform/v1.0.0/examples/trimaran/hull.png) |
| Arrangement | One 25 m hull | Two 18 × 2 m demihulls, 10 m between centrelines | One 23.25 m centre hull and two 9.30 m amas |
| Design coordinates | 16 | 20 | 37 |
| Editable input | [YAML](https://github.com/cnr-inm-mao/hullform/blob/v1.0.0/src/hullform/examples/monohull.yaml) | [YAML](https://github.com/cnr-inm-mao/hullform/blob/v1.0.0/src/hullform/examples/catamaran.yaml) | [YAML](https://github.com/cnr-inm-mao/hullform/blob/v1.0.0/src/hullform/examples/trimaran.yaml) |
| Stations, buttocks and waterlines | [Lines plan](https://raw.githubusercontent.com/cnr-inm-mao/hullform/v1.0.0/examples/monohull/lines.png) | [Lines plan](https://raw.githubusercontent.com/cnr-inm-mao/hullform/v1.0.0/examples/catamaran/lines.png) | [Lines plan](https://raw.githubusercontent.com/cnr-inm-mao/hullform/v1.0.0/examples/trimaran/lines.png) |
| CAD (STEP, IGES, STL) and validation | [Monohull files](https://github.com/cnr-inm-mao/hullform/tree/v1.0.0/examples/monohull) | [Catamaran files](https://github.com/cnr-inm-mao/hullform/tree/v1.0.0/examples/catamaran) | [Trimaran files](https://github.com/cnr-inm-mao/hullform/tree/v1.0.0/examples/trimaran) |

Sections are round-bilge with a conventional bow, a rounded forefoot and a
planar transom. Catamaran demihulls and trimaran amas accept different inboard
and outboard section parameters; the opposite hull is mirrored across the
centreplane. Placement is a pure translation. See the
[user guide](https://github.com/cnr-inm-mao/hullform/blob/v1.0.0/docs/user-guide.md) for the input contract and the bounds.

## How the shape follows the parameters

[![Length sweep of the monohull: 3D view, body plan, profile and half-breadth plan](https://raw.githubusercontent.com/cnr-inm-mao/hullform/v1.0.0/assets/hullform-shape-parameters.gif)](https://github.com/cnr-inm-mao/hullform/blob/v1.0.0/assets/hullform-shape-parameters.mp4)

The animation sweeps each of the 16 monohull shape parameters between its
design-space bounds while the others stay at the nominal design, then varies
the catamaran and trimaran placement. Every monohull frame is a full HullForm
build (641 closed solids). The preview shows the length sweep;
[download the full 86 s video](https://github.com/cnr-inm-mao/hullform/blob/v1.0.0/assets/hullform-shape-parameters.mp4).

## Python API

The design vector of a template can be edited and built from Python:

```python
from pathlib import Path
from hullform import apply_assembly_vector, assembly_to_vector, dump_assembly, load_assembly
from hullform.workflow import build

template = load_assembly("hull-inputs/monohull.yaml")
x = list(assembly_to_vector(template))      # the 16 design coordinates
x[0] = 28.0                                 # length, m
Path("long.yaml").write_text(dump_assembly(apply_assembly_vector(template, x)))
result = build("long.yaml", "long-build")
print(result.success, result.output_directory)
```

`latin_hypercube` and `full_factorial` generate design plans over the same
coordinates.

## Documentation

- [MAO Research Group](https://cnr-inm-mao.github.io/)
- [Theory, implementation and user manual (PDF)](https://raw.githubusercontent.com/cnr-inm-mao/hullform/v1.0.0/docs/HullForm_Manual.pdf)
- [User guide: inputs, commands, outputs, identity, known limitations](https://github.com/cnr-inm-mao/hullform/blob/v1.0.0/docs/user-guide.md)
- [Validation summary](https://github.com/cnr-inm-mao/hullform/blob/v1.0.0/docs/validation.md)
- [Release history](https://github.com/cnr-inm-mao/hullform/blob/v1.0.0/CHANGELOG.md)

Documentation comprises this README, the Markdown guides under `docs/` and the
PDF manual. The renderings and analytical plots are generated from the package
by `scripts/figures/make_figures.py`.

## Scientific scope and limitations

HullForm builds and checks geometry. It does not compute hydrostatics,
equilibrium, stability, resistance or seakeeping; use the exported solids in a
separate tool, such as HullStat. Seam continuity is checked at sampled points
(G0 and G1); no G2 or global fairness measure is claimed. Bulbs, chines, other
bow and stern types and rotated placements are not built in this release.

Version 1.0.0 is verified on Linux x86_64 (Ubuntu 22.04, Python 3.12 to 3.14),
macOS 15 (Apple silicon and Intel) and Windows Server 2022 (x64), the last two
with Python 3.13. The 192-design qualification was run on Linux only; macOS and
Windows are verified on six designs (see the
[validation summary](https://github.com/cnr-inm-mao/hullform/blob/v1.0.0/docs/validation.md)).

## Funding

Development of HullForm was supported by the U.S. Office of Naval Research
(ONR), under Grant No. N00014-26-1-2164, as part of the BEAM project
(*Bayesian Exploration and Optimization for Hull-form Architecture and
Producibility Modeling*).

The views and conclusions expressed in this software and its documentation are
those of the authors and do not necessarily reflect the views of the Office of
Naval Research.

## Citation

Cite the software as described in [CITATION.cff](https://github.com/cnr-inm-mao/hullform/blob/v1.0.0/CITATION.cff) and record the
installed HullForm version. [Software releases](https://github.com/cnr-inm-mao/hullform/releases)

## Contributing

Bug reports, documentation corrections and reproducible geometry tests are
welcome. See [CONTRIBUTING.md](https://github.com/cnr-inm-mao/hullform/blob/v1.0.0/CONTRIBUTING.md) before proposing changes to the
geometry families, the design bounds or the acceptance checks.

## License

HullForm is distributed under the [BSD-3-Clause license](https://github.com/cnr-inm-mao/hullform/blob/v1.0.0/LICENSE). HullForm
uses OpenCASCADE Technology through the cadquery-ocp bindings; third-party
notices are listed in [NOTICE](https://github.com/cnr-inm-mao/hullform/blob/v1.0.0/NOTICE).
