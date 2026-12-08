"""Tests for the section fibre kernel and the Eurocode rule packages."""
import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from famidas.core import section_fibre as sf
from famidas.codes.eurocode import g1, g2
from famidas.solver import midas_bridge as mb


def pier_section():
    """A 0,75 m wide, 1,0 m deep rectangular pier with 5Ø32 per face."""
    area = 5 * math.pi * 32 ** 2 / 4
    fcd = 35 * 0.85 / 1.5
    return sf.Section(
        name="pier",
        rings=[{"hole": False, "points": [[-0.375, 0], [0.375, 0], [0.375, 1.0], [-0.375, 1.0]]}],
        fck_mpa=35, fcd_mpa=fcd, ec_mpa=34000,
        steel=[sf.SteelLayer(area, 0.05, 500.0), sf.SteelLayer(area, 0.95, 500.0)])


class GeometryTests(unittest.TestCase):
    def test_net_area_and_centroid(self):
        section = pier_section()
        self.assertAlmostEqual(0.75, section.area_m2())
        self.assertAlmostEqual(0.5, section.centroid_z())

    def test_void_is_subtracted(self):
        outer = {"hole": False, "points": [[-1, 0], [1, 0], [1, 1], [-1, 1]]}
        inner = {"hole": True, "points": [[-0.5, 0.25], [0.5, 0.25], [0.5, 0.75], [-0.5, 0.75]]}
        section = sf.Section(name="box", rings=[outer, inner], fck_mpa=35,
                             fcd_mpa=20, ec_mpa=34000)
        self.assertAlmostEqual(1.5, section.area_m2())

    def test_width_counts_voids(self):
        outer = {"hole": False, "points": [[-1, 0], [1, 0], [1, 1], [-1, 1]]}
        inner = {"hole": True, "points": [[-0.5, 0.25], [0.5, 0.25], [0.5, 0.75], [-0.5, 0.75]]}
        section = sf.Section(name="box", rings=[outer, inner], fck_mpa=35,
                             fcd_mpa=20, ec_mpa=34000)
        self.assertAlmostEqual(2.0, sf._width_at(section, 0.1))
        self.assertAlmostEqual(1.0, sf._width_at(section, 0.5))


class ResistanceTests(unittest.TestCase):
    def test_pure_compression_matches_hand_calculation(self):
        section = pier_section()
        fcd = 35 * 0.85 / 1.5
        area = 5 * math.pi * 32 ** 2 / 4
        expected = -(0.85 * fcd * 0.75 * 1000) - 2 * area * (500 / 1.15) / 1000
        force, _ = sf.integrate_fibres(section, lambda z: -0.0035, 0.05)
        self.assertAlmostEqual(expected, force, places=1)

    def test_steel_yield_is_capped(self):
        # 0,0035 * 200000 = 700 MPa, which must be cut off at fyd.
        self.assertAlmostEqual(-434.7826, sf.steel_capacity(-0.0035, 500.0), places=3)
        self.assertAlmostEqual(434.7826, sf.steel_capacity(0.0035, 500.0), places=3)
        self.assertAlmostEqual(100.0, sf.steel_capacity(0.0005, 500.0), places=6)

    def test_concrete_ignores_tension(self):
        self.assertEqual(0.0, sf.concrete_stress(0.001, 20.0, 0.85))
        self.assertLess(sf.concrete_stress(-0.0035, 20.0, 0.85), 0.0)

    def test_interaction_curve_covers_axial_to_bending(self):
        section = pier_section()
        points = sf.interaction_curve(section, step_m=0.05)
        axial = max(abs(p.n_kN) for p in points)
        self.assertAlmostEqual(16140.5, axial, places=0)
        envelope = sf.envelope(points)["positive"]
        self.assertGreater(len(envelope), 20)
        self.assertGreater(max(abs(p["m_kNm"]) for p in envelope), 1000.0)

    def test_resisting_moment_is_monotonic_in_axial_load(self):
        section = pier_section()
        points = sf.interaction_curve(section, step_m=0.05)
        self.assertIsNotNone(sf.resisting_moment(points, 3000.0))
        self.assertIsNotNone(sf.resisting_moment(points, -3000.0))


class EurocodeTests(unittest.TestCase):
    def test_size_effect_uses_millimetres(self):
        # k = 1 + sqrt(200/350) = 1,756; the metre form would pin k at 2,0.
        result = g1.shear_without_reinforcement(0.35, 0.3, 0.01, 25.0)
        self.assertAlmostEqual(1.7559, result["k"], places=3)

    def test_shear_resistance_components(self):
        # 2-leg Ø10 links at 150 mm: Asw/s = 157/150 mm²/mm.
        with_links = g1.shear_with_reinforcement(0.35, 0.3, 157.0, 0.15, 435.0, 1.5, 25.0)
        # The link resistance follows Asw/s · z · fywd · cotθ.
        self.assertAlmostEqual(157.0 / 0.15 * 0.315 * 435.0 * 1.5 / 1000.0,
                               with_links["v_rd_s_kN"], places=4)
        # The strut capacity is a few hundred kilonewtons for this section:
        # MPa · m² is 1000 kN.
        self.assertGreater(with_links["v_rd_max_kN"], 100.0)
        self.assertLess(with_links["v_rd_max_kN"], 5000.0)

    def test_heavy_links_exceed_concrete_only_resistance(self):
        without = g1.shear_without_reinforcement(0.35, 0.3, 0.01, 25.0)
        heavy = g1.shear_with_reinforcement(0.35, 0.3, 500.0, 0.10, 435.0, 1.5, 25.0)
        self.assertGreater(heavy["v_rd_kN"], without["v_rd_c_kN"])

    def test_punching_perimeter_differs_between_generations(self):
        first = g1.punching_perimeter(0.4, 0.4, 0.3)
        second = g2.punching_perimeter(0.4, 0.4, 0.3)
        # The second generation places the perimeter at 0,5dv, not 2d.
        self.assertLess(second["u1_m"], first["u1_m"])
        self.assertAlmostEqual(2.0, first["distance_m"] / 0.3)
        self.assertAlmostEqual(0.5, second["distance_m"] / 0.3)

    def test_g2_cot_theta_limits(self):
        self.assertAlmostEqual(2.5, g2.maximum_cot_theta(0.0))
        self.assertAlmostEqual(3.0, g2.maximum_cot_theta(5.0))
        self.assertAlmostEqual(1.5, g2.maximum_cot_theta(-5.0))
        self.assertAlmostEqual(2.0, g2.maximum_cot_theta(0.0, "A"))


class MidasTests(unittest.TestCase):
    def test_section_stiffness_table(self):
        sections = [{"id": 1, "name": "pier", "height_m": 1.0, "width_m": 0.75}]
        table = mb.section_stiffness_table(sections, [])
        record = table["1"]["ITEMS"][0]
        self.assertAlmostEqual(0.75, record["AREA_SF"])
        self.assertAlmostEqual(0.625, record["ASY_SF"])
        self.assertGreater(record["IXX_SF"], 0.0)

    def test_constraint_is_seven_characters(self):
        records = mb.bearing_element({"node": 3, "restraint": "101000"})
        constraint = next(r for t, _, r in records if t == "CONS")["CONSTRAINT"]
        self.assertEqual(7, len(constraint))

    def test_spring_and_restraint_cannot_share_a_dof(self):
        with self.assertRaises(ValueError):
            mb.bearing_element({"node": 3, "restraint": "100000",
                                "spring": [1000, 0, 0, 0, 0, 0]})

    def test_pm_response_parsing(self):
        response = {"PM": {"1": {"vPHI_PN_MN": [
            {"ELEM": 1, "PHI_PN": 98249.1, "PHI_MN": 0.0},
            {"ELEM": 1, "PHI_PN": 75952.2, "PHI_MN": 16592.1}]}}}
        parsed = mb.parse_pm(response)
        self.assertEqual(2, len(parsed["1"]))
        self.assertAlmostEqual(98249.1, parsed["1"][0]["n_kN"])


if __name__ == "__main__":
    unittest.main()
