"""Input contract of HullForm 1.0: accepted designs, rejected options, design identity."""
import json
import tempfile
import unittest
from importlib.resources import files
from pathlib import Path

import yaml

from hullform.cli import main
from hullform.geometry.design_space import (
    apply_assembly_vector,
    assembly_design_space,
    assembly_to_vector,
)
from hullform.geometry.displacement_contract import design_digest, validate_assembly
from hullform.io.schema import validate_document
from hullform.io.yaml import dump_assembly, load_validated_assembly, loads_validated_assembly
from hullform.model._utils import to_primitive
from hullform.workflow.batch import run_batch

EXAMPLES = files("hullform").joinpath("examples")

# Identities of the three examples, unchanged from the qualified pre-1.0 builds.
IDENTITY = {
    "monohull": ("round_bilge_monohull_v1:nominal",
                 "3bac8e5bd8cb84c547a530486e660d27e076fc4ceaf7866bb90e798e690cf78e"),
    "catamaran": ("assembly_v1:7eb49d90c7fea048a2d7b2a0f31f5383bc0362b5d96b500282ed0e50cdd0d49b",
                  "7eb49d90c7fea048a2d7b2a0f31f5383bc0362b5d96b500282ed0e50cdd0d49b"),
    "trimaran": ("assembly_v1:29a3fe0b7ee05948fffc211910c00a128b5dc6bc8fdf8b3ca092f01e7c75b7da",
                 "29a3fe0b7ee05948fffc211910c00a128b5dc6bc8fdf8b3ca092f01e7c75b7da"),
}


def example(name):
    return load_validated_assembly(EXAMPLES.joinpath(name + ".yaml"))


def document(name):
    return yaml.safe_load(EXAMPLES.joinpath(name + ".yaml").read_text())


class ContractTests(unittest.TestCase):
    def test_example_identity(self):
        for name, (point, design) in IDENTITY.items():
            with self.subTest(name=name):
                model = example(name)
                hulls = [to_primitive(h) for h in model.resolve()]
                self.assertEqual(validate_assembly(dict(
                    configuration=model.configuration.value,
                    schema_version=model.schema_version, resolved_hulls=hulls)), point)
                self.assertEqual(design_digest(hulls), design)

    def test_canonical_output_is_valid_input(self):
        for name in IDENTITY:
            with self.subTest(name=name):
                text = dump_assembly(example(name))
                validate_document(yaml.safe_load(text))
                self.assertEqual(loads_validated_assembly(text).to_dict(), example(name).to_dict())

    def test_removed_options_are_rejected_by_validate(self):
        def hull0(doc):
            return doc["assembly"]["hulls"][0]
        edits = {
            "legacy family": lambda d: hull0(d)["geometry"]["terminal_design"].update(
                family="yacht_round_bilge_displacement_transom_v1"),
            "family v3": lambda d: hull0(d)["geometry"]["terminal_design"].update(
                family="round_bilge_multihull_v3"),
            "no terminal design": lambda d: hull0(d)["geometry"].pop("terminal_design"),
            "bulb": lambda d: hull0(d)["geometry"].update(bulb={"enabled": True}),
            "chine": lambda d: hull0(d)["geometry"]["section"].update(type="single_chine"),
            "pointed stern": lambda d: hull0(d)["geometry"]["stern"].update(type="pointed"),
            "raked transom": lambda d: hull0(d)["geometry"]["stern"].update(transom_rake_angle=5.0),
            "rotation": lambda d: hull0(d).setdefault("transform", {}).update(yaw=1.0),
            "inactive hull": lambda d: hull0(d).update(active=False),
            "custom configuration": lambda d: d["assembly"].update(configuration="custom"),
            "linked relation": lambda d: hull0(d).update(relation="linked"),
            "relation overrides": lambda d: hull0(d).update(
                relation={"kind": "independent", "overrides": {}}),
            "beam above bound": lambda d: hull0(d)["geometry"]["principal_dimensions"].update(beam=7.5),
        }
        with tempfile.TemporaryDirectory() as tmp:
            for label, edit in edits.items():
                with self.subTest(label=label):
                    doc = document("monohull")
                    edit(doc)
                    path = Path(tmp) / "case.yaml"
                    path.write_text(yaml.safe_dump(doc))
                    self.assertEqual(main(["validate", str(path)]), 2)

    def test_design_vectors(self):
        for name, dimension in (("monohull", 16), ("catamaran", 20), ("trimaran", 37)):
            with self.subTest(name=name):
                model = example(name)
                space = assembly_design_space(model)
                self.assertEqual(space["design_space_version"], "round_bilge_assembly_space_v2")
                self.assertEqual(space["dimension"], dimension)
                vector = assembly_to_vector(model)
                self.assertEqual(apply_assembly_vector(model, vector).to_dict(), model.to_dict())

    def test_monotone_transom_family_space(self):
        doc = document("catamaran")
        doc["assembly"]["hulls"][0]["geometry"]["terminal_design"]["family"] = "round_bilge_multihull_v4"
        model = loads_validated_assembly(yaml.safe_dump(doc))
        self.assertEqual(assembly_design_space(model)["design_space_version"],
                         "round_bilge_assembly_space_v4")
        self.assertEqual(main_validate(doc), 0)

    def test_batch_prepare(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "catamaran.yaml").write_text(EXAMPLES.joinpath("catamaran.yaml").read_text())
            nominal = list(assembly_to_vector(example("catamaran")))
            wide = list(nominal)
            wide[16] = 12.0  # centreline separation
            outside = list(nominal)
            outside[16] = 20.0
            (root / "plan.yaml").write_text(yaml.safe_dump({
                "batch_version": "hullform-batch-0.1", "template": "catamaran.yaml",
                "design_space_version": "round_bilge_assembly_space_v2",
                "samples": [nominal, wide, outside]}))
            report = run_batch(root / "plan.yaml", root / "out", prepare_only=True)
            self.assertEqual([r["status"] for r in report["cases"]], ["prepared", "prepared", "failed"])
            ids = [r["case_id"] for r in report["cases"]]
            self.assertEqual(len(set(ids)), 3)
            again = run_batch(root / "plan.yaml", root / "again", prepare_only=True)
            self.assertEqual([r["case_id"] for r in again["cases"]], ids)
            decoded = json.loads((root / "out" / ids[1] / "normalized_input.json").read_text())
            self.assertEqual(decoded["assembly"]["hulls"][0]["transform"]["y"], 6.0)


def main_validate(doc):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "case.yaml"
        path.write_text(yaml.safe_dump(doc))
        return main(["validate", str(path)])


if __name__ == "__main__":
    unittest.main()
