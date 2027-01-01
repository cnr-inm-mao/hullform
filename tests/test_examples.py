"""Public inputs, design vectors and recorded example outputs."""

import json
import unittest
from importlib.resources import files
from pathlib import Path

from hullform import apply_assembly_vector, assembly_to_vector, loads_assembly

EXAMPLES = {"monohull": (1, 16), "catamaran": (2, 20), "trimaran": (3, 37)}
OUTPUTS = Path(__file__).resolve().parents[1] / "examples"


class ExampleTests(unittest.TestCase):
    def test_inputs(self):
        packaged = files("hullform").joinpath("examples")
        self.assertEqual(
            {p.name for p in packaged.iterdir() if p.name.endswith(".yaml")},
            {f"{name}.yaml" for name in EXAMPLES},
        )
        for name, (solids, dimension) in EXAMPLES.items():
            with self.subTest(topology=name):
                design = loads_assembly(packaged.joinpath(f"{name}.yaml").read_text())
                self.assertEqual(len(design.resolve()), solids)
                vector = assembly_to_vector(design)
                self.assertEqual(len(vector), dimension)
                rebuilt = apply_assembly_vector(design, vector)
                self.assertEqual(assembly_to_vector(rebuilt), vector)
                self.assertEqual(len(rebuilt.resolve()), solids)

    def test_saved_results(self):
        for name, (solids, _) in EXAMPLES.items():
            with self.subTest(topology=name):
                folder = OUTPUTS / name
                validation = json.loads((folder / "validation.json").read_bytes())
                self.assertTrue(validation["success"])
                self.assertEqual(validation["schema"], "hullform-build-1.0")
                self.assertEqual(validation["solid_count"], solids)
                self.assertGreater(validation["closed_volume_m3"], 0)
                self.assertLessEqual(validation["step_relative_volume_error"], 1e-7)
                self.assertEqual(validation["iges_reimport_face_count"], validation["face_count"])
                for artifact in ("hull.step", "hull.iges", "hull.stl", "lines_plan.svg"):
                    self.assertGreater((folder / artifact).stat().st_size, 0)


if __name__ == "__main__":
    unittest.main()
