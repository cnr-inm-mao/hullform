# HullForm

HullForm generates parametric hull geometry for monohulls, catamarans and trimarans. Hulls are defined in YAML; HullForm builds closed OpenCASCADE solids and exports BRep, STEP, IGES and STL, with lines plans and 3D views. Hydrostatics are not part of HullForm.

## Installation and first build

In a Python 3.12 or newer virtual environment:

```sh
pip install hullform
hullform doctor
hullform examples --output hull-inputs
hullform build hull-inputs/monohull.yaml --output mono-build
hullform inspect mono-build --output mono-views
```

All dependencies, including the OpenCASCADE bindings (`cadquery-ocp`), are Python packages; no CAD application is required. Input lengths are metres and angles are degrees. The monohull example has 16 design coordinates, the catamaran 20 and the trimaran 37.

## Author, funding and license

Andrea Serani developed HullForm with support from the U.S. Office of Naval Research (ONR). HullForm is distributed under the BSD 3-Clause License.
