"""HullForm 1.0 is OCP-only: no FreeCAD backend and no hydrostatic modules."""
import importlib.util
import pkgutil
import subprocess
import sys
import unittest

import hullform

FORBIDDEN = ("freecad", "green", "hydrostatic", "iso_sections", "source_area", "source_wet_cap",
             "planar_tangency", "inclined", "wetted", "mixed_waterplane", "trimmed_bounds", "runtime")


class IsolationTests(unittest.TestCase):
    def test_package_has_no_freecad_or_hydrostatic_modules(self):
        names = [m.name for m in pkgutil.walk_packages(hullform.__path__, "hullform.")]
        self.assertEqual([n for n in names if any(k in n.lower() for k in FORBIDDEN)], [])

    @unittest.skipUnless(importlib.util.find_spec("OCP"), "OCP not installed")
    def test_imports_exclude_freecad_runtime(self):
        code = ("import sys, hullform.cli, hullform.backends.ocp.worker, hullform.backends.ocp.inspection\n"
                "print(any(m in sys.modules for m in ('FreeCAD', 'Part', 'OCC')))")
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
        self.assertEqual(out.stdout.strip(), "False")

    @unittest.skipUnless(importlib.util.find_spec("OCP"), "OCP not installed")
    def test_topology_helpers_on_box(self):
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCP.TopAbs import TopAbs_FACE, TopAbs_SHELL
        from OCP.TopoDS import TopoDS
        from hullform.backends.ocp import topology
        box = BRepPrimAPI_MakeBox(1000.0, 2000.0, 3000.0).Shape()
        self.assertTrue(topology.closed_solid(box))
        self.assertFalse(topology.closed_solid(topology.items(box, TopAbs_FACE, TopoDS.Face_s)[0]))
        self.assertFalse(topology.closed_solid(topology.items(box, TopAbs_SHELL, TopoDS.Shell_s)[0]))
        self.assertEqual(len(topology.items(box, TopAbs_FACE, TopoDS.Face_s)), 6)
        for got, want in zip(topology.bounds(box), (0, 1, 0, 2, 0, 3)):
            self.assertAlmostEqual(got, want, places=6)


if __name__ == "__main__":
    unittest.main()
