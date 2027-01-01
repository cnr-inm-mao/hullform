"""CLI surface of the OCP-only HullForm 1.0."""
import importlib.util
import json
import tempfile
import unittest
from importlib.resources import files
from pathlib import Path

from hullform.cli import main, parser
from hullform.model.errors import UnsupportedFeatureError
from hullform.workflow.build import build

EXAMPLE = files("hullform").joinpath("examples", "monohull.yaml")
HAS_OCP = importlib.util.find_spec("OCP") is not None


class CliTests(unittest.TestCase):
    def test_commands(self):
        commands = parser()._subparsers._group_actions[0].choices
        self.assertEqual(set(commands), {"examples", "validate", "show", "resolve", "schema",
                                         "doctor", "build", "batch", "inspect"})

    def test_removed_options_are_rejected(self):
        for option in ("--backend", "--skip-hydrostatics", "--freecad-cmd",
                       "--hydrostatics-backend", "--wetted-area-policy", "--overwrite"):
            with self.subTest(option=option), self.assertRaises(SystemExit):
                parser().parse_args(["build", str(EXAMPLE), "--output", "x", option, "ocp"])

    def test_schema_has_no_profile_switch(self):
        with self.assertRaises(SystemExit):
            parser().parse_args(["schema", "--all-profiles"])

    def test_out_of_envelope_design_rejected_before_output(self):
        text = EXAMPLE.read_text().replace("transom_width_ratio: 0.725", "transom_width_ratio: 0.95")
        self.assertIn("0.95", text)
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "wide.yaml"
            source.write_text(text)
            output = Path(tmp) / "out"
            with self.assertRaises(UnsupportedFeatureError):
                build(source, output)
            self.assertFalse(output.exists())
            self.assertEqual(main(["validate", str(source)]), 2)

    @unittest.skipUnless(HAS_OCP, "OCP not installed")
    def test_doctor(self):
        self.assertEqual(main(["doctor", "--json"]), 0)

    @unittest.skipUnless(HAS_OCP, "OCP not installed")
    def test_build_monohull_example(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "build"
            self.assertEqual(main(["build", str(EXAMPLE), "--output", str(output), "--quiet"]), 0)
            result = json.loads((output / "ocp_result.json").read_text())
            self.assertEqual(set(result["files"]), {"hull.brep", "hull.step", "hull.iges",
                                                    "hull.stl", "construction.json", "validation.json"})
            self.assertNotIn("legacy_modules", result)
            validation = json.loads((output / "validation.json").read_text())
            self.assertEqual(validation["solid_count"], 1)
            self.assertLessEqual(validation["step_relative_volume_error"], 1e-7)
            manifest = json.loads((output / "geometry_manifest.json").read_text())
            self.assertTrue(manifest["success"])
            self.assertEqual(manifest["units"], {"input_length": "m", "CAD_length": "mm"})
            # Never overwrite an existing build.
            self.assertNotEqual(main(["build", str(EXAMPLE), "--output", str(output), "--quiet"]), 0)


if __name__ == "__main__":
    unittest.main()
