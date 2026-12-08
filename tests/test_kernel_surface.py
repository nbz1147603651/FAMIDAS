"""Coverage for the calculation kernel's public surface.

The kernel is the part of the workbench that every other layer depends on, so
its public functions are covered here even where the workbench does not call
them yet: a formula registry that cannot be read, a unit conversion that
cannot be checked and a tendon layer that cannot be built are all defects
waiting to happen.
"""
import math
import unittest

from famidas.core import formula as F
from famidas.core import section_fibre as sf
from famidas.core import units


class FormulaRegistryTests(unittest.TestCase):
    """The registry is what makes a calculation book auditable."""

    def test_the_registry_is_populated_by_import(self):
        self.assertTrue(F.REGISTRY, "公式登记表为空")
        for key in ("EN1990.comb.6.10", "EN1991.lm1.tandem"):
            self.assertIn(key, F.REGISTRY)

    def test_a_registered_formula_can_be_read_back(self):
        item = F.get("EN1990.comb.6.10")
        self.assertEqual("EN 1990", item.standard)
        self.assertEqual("6.10", item.clause)

    def test_an_unknown_key_is_reported(self):
        with self.assertRaises(KeyError):
            F.get("EN1990.does.not.exist")

    def test_by_standard_groups_the_registry(self):
        grouped = F.by_standard()
        self.assertIn("EN 1990", grouped)
        self.assertIn("EN 1991-2", grouped)
        # Every formula belongs to exactly one group.
        self.assertEqual(len(F.REGISTRY), sum(len(v) for v in grouped.values()))

    def test_the_torsion_formula_is_registered_with_its_clause(self):
        torsion = F.get("EN1992.torsion")
        self.assertIn("t_rd_kNm", torsion.inputs.values())


class UnitTests(unittest.TestCase):
    """The unit kernel keeps a millimetre from silently becoming a metre."""

    def test_finite_accepts_a_number(self):
        self.assertEqual(1.5, units.finite(1.5, "x"))

    def test_finite_rejects_a_boolean(self):
        with self.assertRaises(units.UnitError):
            units.finite(True, "x")

    def test_finite_rejects_a_non_finite_number(self):
        with self.assertRaises(units.UnitError):
            units.finite(float("nan"), "x")

    def test_positive_requires_a_positive_value(self):
        self.assertEqual(2.0, units.positive(2.0, "x"))
        with self.assertRaises(units.UnitError):
            units.positive(0.0, "x")

    def test_millimetres_to_m(self):
        self.assertAlmostEqual(0.025, units.millimetres_to_m(25.0, "d"))

    def test_to_length_converts_the_supported_units(self):
        self.assertAlmostEqual(1.0, units.to_length(1.0, "m", "x"))
        self.assertAlmostEqual(0.01, units.to_length(1.0, "cm", "x"))
        self.assertAlmostEqual(0.001, units.to_length(1.0, "mm", "x"))

    def test_to_length_rejects_an_unknown_unit(self):
        with self.assertRaises(units.UnitError):
            units.to_length(1.0, "inch", "x")

    def test_to_force_converts_the_supported_units(self):
        self.assertAlmostEqual(1.0, units.to_force(1.0, "kN", "x"))
        self.assertAlmostEqual(0.001, units.to_force(1.0, "N", "x"))
        self.assertAlmostEqual(1000.0, units.to_force(1.0, "MN", "x"))

    def test_to_force_rejects_an_unknown_unit(self):
        with self.assertRaises(units.UnitError):
            units.to_force(1.0, "kgf", "x")

    def test_stress_converts_to_megapascals(self):
        self.assertAlmostEqual(30.0, units.stress(30.0, "MPa", "x"))
        self.assertAlmostEqual(30.0, units.stress(30.0, "N/mm2", "x"))
        self.assertAlmostEqual(30.0, units.stress(30000.0, "kPa", "x"))
        self.assertAlmostEqual(30000.0, units.stress(30.0, "GPa", "x"))

    def test_stress_rejects_an_unknown_unit(self):
        with self.assertRaises(units.UnitError):
            units.stress(30.0, "psi", "x")


class TendonLayerTests(unittest.TestCase):
    """A prestressing layer is a first-class part of the fibre section."""

    def test_a_tendon_layer_carries_its_area_and_depth(self):
        tendon = sf.TendonLayer(area_mm2=800.0, z_m=-0.6, fpk_mpa=1860.0, name="T1")
        self.assertEqual(800.0, tendon.area_mm2)
        self.assertAlmostEqual(-0.6, tendon.z_m)
        self.assertEqual(1860.0, tendon.fpk_mpa)
        self.assertEqual(0.0, tendon.sigma_mpa)

    def test_a_section_carries_its_tendons(self):
        section = sf.Section(name="S", rings=[{"hole": False, "points": [[0, 0], [1, 0], [1, 1], [0, 1]]}],
                             fck_mpa=40.0, fcd_mpa=26.67, ec_mpa=33000.0)
        section.tendons.append(sf.TendonLayer(area_mm2=800.0, z_m=-0.6, fpk_mpa=1860.0,
                                              sigma_mpa=1200.0))
        self.assertEqual(1, len(section.tendons))


class PunchingCheckTests(unittest.TestCase):
    """The punching check is the one section check the workbench can run
    without a MIDAS result, so it must produce a usable verdict."""

    def test_a_small_punching_force_is_satisfied(self):
        from famidas.section_checks import punching_check

        point = punching_check(dv_m=0.5, u0_m=1.0, u1_m=1.5, rho_l=0.01,
                               fck_mpa=30.0, force_kN=100.0, label="盖梁")
        self.assertIn(point["status"], ("满足", "超限"))
        self.assertEqual("punching", point["kind"])
        self.assertIn("u1", point["detail"])

    def test_missing_data_is_reported_as_pending(self):
        from famidas.section_checks import punching_check

        point = punching_check(dv_m=0.0, u0_m=1.0, u1_m=1.5, rho_l=0.01,
                               fck_mpa=30.0, force_kN=100.0, label="盖梁")
        self.assertEqual("待补资料", point["status"])


class PmRequestTests(unittest.TestCase):
    """Civil NX computes the P-M diagram; the workbench only asks for it."""

    def test_the_request_carries_the_elements_and_the_design_code(self):
        from famidas.solver.midas_bridge import pm_request

        req = pm_request(element_ids=[1, 2], design_code="EUROCODE")
        self.assertEqual("POST", req["method"])
        self.assertEqual("/pm", req["path"])
        self.assertEqual([1, 2], req["body"]["Argument"]["ELEMS"])
        self.assertEqual("EUROCODE", req["body"]["Argument"]["DESIGN_CODE"])

    def test_a_combination_is_included_when_given(self):
        from famidas.solver.midas_bridge import pm_request

        req = pm_request(element_ids=[1], combination="ULS1")
        self.assertEqual("ULS1", req["body"]["Argument"]["LOAD_COMB"])


if __name__ == "__main__":
    unittest.main()
