"""Coverage for the clause surface that the workbench must be able to apply.

These functions implement the standards themselves: the Eurocode section
checks, the bearing serviceability limits, the AASHTO load factors and the
Chinese material strengths. The workbench reaches them through the rule
packages, but several clauses are only reachable by name, so without these
tests they could drift from the published value unnoticed.

Each test states the clause it checks and the value that clause produces.
"""
import math
import unittest

from famidas.codes import bearings
from famidas.codes.aashto import dynamic_load_allowance, multiple_presence
from famidas.codes.china import design_yield_strength
from famidas.codes.eurocode import g1, g2


class BearingServiceabilityTests(unittest.TestCase):
    """EN 1337 bearing limits; the values the workbench writes into MIDAS."""

    def test_shear_strain_follows_tau_over_g(self):
        # gamma = (H / A) / G, reported as a fraction of the failure strain.
        result = bearings.shear_strain(horizontal_force_kN=100.0, area_m2=0.25,
                                        shear_modulus_kN_m2=900.0, thickness_m=0.05)
        self.assertAlmostEqual(100.0 / 0.25 / 900.0, result["strain"])
        self.assertGreater(result["ratio"], 0.0)
        self.assertEqual(bearings.MAX_SHEAR_STRAIN, result["limit_ratio"])

    def test_shear_strain_uses_the_absolute_force(self):
        forward = bearings.shear_strain(-100.0, 0.25, 900.0, 0.05)
        backward = bearings.shear_strain(100.0, 0.25, 900.0, 0.05)
        self.assertEqual(forward["strain"], backward["strain"])

    def test_rotation_limit_by_bearing_family(self):
        self.assertEqual(0.02, bearings.rotation_limit("POT"))
        self.assertEqual(0.02, bearings.rotation_limit("球型支座"))
        self.assertEqual(0.01, bearings.rotation_limit("ELASTOMERIC"))
        self.assertEqual(0.01, bearings.rotation_limit("板式橡胶支座"))
        self.assertEqual(0.005, bearings.rotation_limit("FIXED"))

    def test_horizontal_displacement_limit_is_one_percent_for_sliding(self):
        # A sliding bearing may move 1 % of the span.
        self.assertAlmostEqual(0.30, bearings.horizontal_displacement_limit(30.0, "POT"))
        self.assertAlmostEqual(0.30, bearings.horizontal_displacement_limit(30.0, "球型支座"))
        self.assertEqual(0.0, bearings.horizontal_displacement_limit(30.0, "ELASTOMERIC"))

    def test_bearing_reactions_follow_the_eccentricity(self):
        result = bearings.bearing_reactions(vertical_kN=1000.0, horizontal_kN=100.0,
                                            moment_kNm=50.0, k_horizontal_kN_m=1000.0,
                                            k_vertical_kN_m=10000.0, area_m2=0.25)
        # The eccentricity is M / V; the rotation follows from it.
        self.assertAlmostEqual(0.05, result["eccentricity_m"])
        self.assertGreater(result["rotation_rad"], 0.0)
        # The shear deformation is H / K, the settlement is V / K.
        self.assertAlmostEqual(0.1, result["shear_deformation_m"])
        self.assertAlmostEqual(0.1, result["settlement_m"])

    def test_a_bearing_without_a_vertical_force_has_no_eccentricity(self):
        result = bearings.bearing_reactions(vertical_kN=0.0, horizontal_kN=0.0,
                                            moment_kNm=50.0, k_horizontal_kN_m=1000.0,
                                            k_vertical_kN_m=10000.0, area_m2=0.25)
        self.assertEqual(0.0, result["eccentricity_m"])


class EurocodeG1Tests(unittest.TestCase):
    """EN 1992-1-1:2004."""

    def test_stress_block_is_rectangular_below_c50(self):
        block = g1.stress_block(30.0)
        self.assertEqual(0.8, block["lambda"])
        self.assertEqual(1.0, block["eta"])

    def test_stress_block_slopes_above_c50(self):
        block = g1.stress_block(60.0)
        self.assertAlmostEqual(0.8 - 10.0 / 400.0, block["lambda"])
        self.assertAlmostEqual(1.0 - 10.0 / 200.0, block["eta"])

    def test_stress_block_rejects_a_non_positive_strength(self):
        with self.assertRaises(ValueError):
            g1.stress_block(0.0)


class EurocodeG2Tests(unittest.TestCase):
    """EN 1992-1-1:2023."""

    def test_tensile_strength_follows_the_cube_root_law(self):
        # fctm = 0,3 (fck / 10)^(2/3), reduced by gamma_c.
        fctm = 0.3 * (30.0 / 10.0) ** (2.0 / 3.0)
        self.assertAlmostEqual(fctm / 1.5, g2.tensile_strength(30.0))

    def test_aggregate_size_parameter_is_capped(self):
        # dgg grows with the minimum aggregate size and is limited to 40 mm.
        self.assertAlmostEqual(32.0, g2.aggregate_size_parameter(30.0, 16.0))
        self.assertAlmostEqual(40.0, g2.aggregate_size_parameter(30.0, 26.0))
        self.assertLessEqual(g2.aggregate_size_parameter(90.0, 40.0), 40.0)

    def test_aggregate_size_parameter_rejects_a_negative_aggregate(self):
        with self.assertRaises(ValueError):
            g2.aggregate_size_parameter(30.0, -1.0)

    def test_torsion_resistance_follows_the_closed_link_formulation(self):
        result = g2.torsion_resistance(t_m3=10.0, ak_m2=0.05, tk_m=0.4, fcd_mpa=20.0)
        # 2 * nu * f_cd * A_k * t_k, with MPa * m^2 * m converted to kN*m.
        self.assertAlmostEqual(2.0 * 0.6 * 20.0 * 0.05 * 0.4 * 1000.0, result["t_rd_kNm"])
        self.assertEqual(0.6, result["nu"])

    def test_punching_eccentricity_factor_defaults_to_the_approximate_value(self):
        beta, evidence = g2.punching_eccentricity_factor(moment_kNm=50.0, force_kN=100.0,
                                                         bh_m=1.0)
        self.assertEqual(1.15, beta)
        self.assertTrue(evidence.citations)

    def test_punching_eccentricity_factor_without_shear_keeps_the_minimum(self):
        beta, _ = g2.punching_eccentricity_factor(moment_kNm=0.0, force_kN=0.0, bh_m=1.0)
        self.assertEqual(1.15, beta)

    def test_refined_punching_eccentricity_grows_with_the_eccentricity(self):
        beta, _ = g2.punching_eccentricity_factor(moment_kNm=200.0, force_kN=100.0,
                                                  bh_m=1.0, refined=True)
        # beta = 1 + 1,1 * e0 / bh, with e0 = M / V = 2,0 m
        self.assertAlmostEqual(1.0 + 1.1 * 2.0 / 1.0, beta)


class AashtoTests(unittest.TestCase):
    """AASHTO LRFD."""

    def test_dynamic_load_allowance_is_dropped_beyond_45_m(self):
        self.assertEqual(aashto_impact(), dynamic_load_allowance(30.0))
        self.assertEqual(0.0, dynamic_load_allowance(45.1))

    def test_multiple_presence_follows_the_table(self):
        # AASHTO Table 3.6.1.1.2-1: one loaded lane may be amplified by 1,2.
        self.assertEqual(1.2, multiple_presence(1))
        self.assertEqual(1.0, multiple_presence(2))
        self.assertEqual(0.85, multiple_presence(3))
        self.assertEqual(0.65, multiple_presence(4))
        # An unknown lane count falls back to the conservative value.
        self.assertEqual(0.65, multiple_presence(99))

    def test_multiple_presence_decreases_with_more_loaded_lanes(self):
        values = [multiple_presence(lanes) for lanes in range(1, 5)]
        self.assertEqual(values, sorted(values, reverse=True))


class ChinaTests(unittest.TestCase):
    """JTG 3362-2018."""

    def test_design_yield_strength_divides_by_the_partial_factor(self):
        from famidas.codes.china import GAMMA_S

        self.assertAlmostEqual(435.0 / GAMMA_S, design_yield_strength(435.0))
        self.assertAlmostEqual(348.0, design_yield_strength(435.0))

    def test_design_yield_strength_rejects_a_non_positive_strength(self):
        with self.assertRaises(ValueError):
            design_yield_strength(0.0)


def aashto_impact():
    """The AASHTO impact factor the package uses for short spans."""
    from famidas.codes.aashto import IMPACT_FACTOR

    return IMPACT_FACTOR


if __name__ == "__main__":
    unittest.main()
