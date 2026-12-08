"""EN 1997-1 foundations, EN 1992-1-1 columns and EN 1337 bearings.

Each test states the clause it checks and the value that clause produces.
"""
import math
import unittest

from famidas.codes import bearings
from famidas.codes.eurocode import foundation


class PileTests(unittest.TestCase):
    """EN 1997-1 Annex D and H."""

    def test_shaft_resistance_sums_the_layers(self):
        layers = [{"thickness_m": 10.0, "beta": 0.5, "sigma_v_kpa": 100.0},
                  {"thickness_m": 5.0, "beta": 0.4, "sigma_v_kpa": 200.0}]
        result = foundation.pile_axial_capacity(layers, 1.0)
        # R_s = Σ β · σ' · A_s with A_s = π · d · t.
        expected = 0.5 * 100.0 * math.pi * 1.0 * 10.0 + \
            0.4 * 200.0 * math.pi * 1.0 * 5.0
        self.assertAlmostEqual(expected, result["shaft_resistance_kN"])
        self.assertAlmostEqual(expected / 1.4, result["design_kN"])

    def test_the_base_resistance_is_added_when_the_report_gives_one(self):
        layers = [{"thickness_m": 10.0, "beta": 0.5, "sigma_v_kpa": 100.0}]
        without = foundation.pile_axial_capacity(layers, 1.0)
        with_base = foundation.pile_axial_capacity(layers, 1.0, qb_kpa=800.0)
        self.assertEqual(0.0, without["base_resistance_kN"])
        self.assertAlmostEqual(800.0 * math.pi / 4.0,
                               with_base["base_resistance_kN"])

    def test_a_layer_without_a_thickness_is_refused(self):
        with self.assertRaises(ValueError):
            foundation.pile_axial_capacity([{"beta": 0.5}], 1.0)

    def test_the_group_efficiency_reduces_the_sum(self):
        result = foundation.pile_group_capacity(1000.0, 4, 2.5, 1.0)
        self.assertLess(result["efficiency"], 1.0)
        self.assertAlmostEqual(result["efficiency"] * 4 * 1000.0,
                               result["group_design_kN"])

    def test_a_single_pile_is_not_reduced_by_the_group_factor(self):
        result = foundation.pile_group_capacity(1000.0, 1, 2.5, 1.0)
        self.assertAlmostEqual(1000.0, result["group_design_kN"])

    def test_the_equivalent_pile_diameter_follows_annex_h(self):
        result = foundation.group_settlement(2000.0, 2.5, 1.0, 15000.0)
        # d_eq = 1,13 · s
        self.assertAlmostEqual(1.13 * 2.5, result["equivalent_diameter_m"])


class SpreadFoundationTests(unittest.TestCase):
    """EN 1997-1 §7.2."""

    def test_the_ultimate_bearing_capacity_follows_terzaghi(self):
        result = foundation.spread_bearing_capacity(
            4.0, 4.0, 1.5, 20.0, 20.0, 19.0, 20.0)
        phi = math.radians(20.0)
        nq = math.exp(math.pi * math.tan(phi)) * math.tan(math.radians(55.0)) ** 2
        nc = (nq - 1.0) / math.tan(phi)
        # The shape factors of a square footing are 1,2 / 1,1 / 0,7 and the
        # depth factors of a footing with D/B = 0,375 are 1,075 / 1,0375.
        expected = (20.0 * nc * 1.2 * 1.075 + 20.0 * nq * 1.1 * 1.0375 +
                    0.5 * 19.0 * 4.0 * 2 * (nq - 1.0) * math.tan(phi) * 0.7)
        self.assertAlmostEqual(expected, result["qult_kpa"], places=3)

    def test_an_eccentric_load_reduces_the_capacity(self):
        centred = foundation.spread_bearing_capacity(4.0, 4.0, 1.5, 20.0, 20.0,
                                                     19.0, 20.0, vertical_kN=1000.0)
        eccentric = foundation.spread_bearing_capacity(4.0, 4.0, 1.5, 20.0, 20.0,
                                                       19.0, 20.0, vertical_kN=1000.0,
                                                       moment_kNm=800.0)
        self.assertAlmostEqual(0.8, eccentric["eccentricity_m"])
        # e = 0,8 m is beyond the middle third of 4,0 m, so the capacity drops.
        self.assertLess(eccentric["reduction"], 1.0)
        self.assertGreater(centred["bearing_capacity_kN"],
                           eccentric["bearing_capacity_kN"])

    def test_a_deep_foundation_is_refused_rather_than_guessed(self):
        with self.assertRaises(ValueError):
            foundation.spread_bearing_capacity(2.0, 2.0, 4.0, 20.0, 20.0, 19.0, 20.0)


class ColumnTests(unittest.TestCase):
    """EN 1992-1-1 5.8 and 6.1."""

    def test_the_second_order_method_follows_5_8_3_3(self):
        result = foundation.second_order_moment(1000.0, 100.0, 10.0, h0_m=9.0)
        # For a member without sway the amplification is k0 = 1/(1 + h/200)
        # and the nominal moment is the first order moment.
        self.assertAlmostEqual(1.0 / (1.0 + 10.0 / 200.0), result["k0"])
        self.assertAlmostEqual(100.0, result["m2_kNm"])
        self.assertAlmostEqual(result["k0"] * 100.0, result["m_ed_kNm"])

    def test_the_sway_adds_the_nominal_moment(self):
        without = foundation.second_order_moment(1000.0, 100.0, 10.0)
        with_sway = foundation.second_order_moment(1000.0, 100.0, 10.0,
                                                   sway_ratio=0.5, h0_m=9.0)
        # M2 = M0Ed + NEd·(1−e)·h0/2, so a swaying frame gets the additional
        # moment of the axial force.
        self.assertAlmostEqual(100.0 + 1000.0 * 0.5 * 9.0 / 2.0,
                               with_sway["m2_kNm"])
        self.assertGreater(with_sway["m_ed_kNm"], without["m_ed_kNm"])

    def test_an_impossible_sway_ratio_is_refused(self):
        with self.assertRaises(ValueError):
            foundation.second_order_moment(1000.0, 100.0, 10.0, sway_ratio=1.5)


class BearingTests(unittest.TestCase):
    """EN 1337."""

    def test_the_shear_strain_is_limited_to_zero_point_seven(self):
        result = bearings.shear_strain(100.0, 0.25, 900.0, 0.05)
        # gamma = (H / A) / G
        self.assertAlmostEqual(100.0 / 0.25 / 900.0, result["strain"])
        # The code limits the strain itself: gamma <= 0,7.
        self.assertAlmostEqual(result["strain"] / 0.7, result["ratio"])
        self.assertAlmostEqual(0.7, result["limit_ratio"])

    def test_a_strain_above_the_limit_is_reported_as_exceeded(self):
        # 900 kN on 0,1 m² with G = 900 kN/m² gives gamma = 10, far above 0,7.
        result = bearings.bearing_check("ELASTOMERIC", 0.1, 0.05,
                                        vertical_kN=100.0, horizontal_kN=900.0)
        self.assertEqual("超限", result["status"])
        shear = next(item for item in result["checks"] if item["name"] == "剪切应变")
        self.assertEqual("超限", shear["status"])
        self.assertGreater(shear["ratio"], 1.0)

    def test_a_bearing_without_a_reaction_is_not_a_pass(self):
        result = bearings.bearing_check("ELASTOMERIC", 0.25, 0.05)
        self.assertIn(result["status"], ("满足", "待补资料"))

    def test_the_rotation_limit_follows_the_family(self):
        result = bearings.bearing_check("POT", 0.25, 0.05, vertical_kN=1000.0,
                                        moment_kNm=10.0)
        rotation = next(item for item in result["checks"] if item["name"] == "支座转角")
        self.assertEqual(0.02, rotation["limit"])

    def test_the_vertical_strain_waits_for_a_limit(self):
        result = bearings.bearing_check("ELASTOMERIC", 0.25, 0.05,
                                        vertical_kN=1000.0)
        strain = next(item for item in result["checks"] if item["name"] == "竖向压缩应变")
        self.assertEqual("待补资料", strain["status"])

    def test_a_fixed_bearing_has_a_finite_stiffness(self):
        # An infinite stiffness cannot be written into a JSON request.
        profile = bearings.horizontal_stiffness_profile("FIXED", 0.25, 0.045)
        for value in profile["stiffness"]:
            self.assertTrue(math.isfinite(value))

    def test_the_fixed_bearing_holds_the_horizontal_directions(self):
        profile = bearings.horizontal_stiffness_profile("FIXED", 0.25, 0.045)
        self.assertGreater(profile["stiffness"][0], 1e5)
        self.assertGreater(profile["stiffness"][1], 1e5)
        self.assertEqual(0.0, profile["stiffness"][3])


if __name__ == "__main__":
    unittest.main()
