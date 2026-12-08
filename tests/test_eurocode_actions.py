"""The Eurocode action catalogue and the actions written into Civil NX.

Every test states the clause it checks and the value that clause produces.
The catalogue is the single place where the coefficients live, so these tests
also protect the combination engine and the MIDAS publisher from drifting
apart.
"""
import unittest

from famidas.codes.eurocode import actions
from famidas.solver import midas_actions


class CatalogueTests(unittest.TestCase):
    """EN 1990 Table A.2 and EN 1991-2 Tables 4.1, 6.1 and 6.3."""

    def test_wind_and_temperature_follow_table_a2(self):
        # Table A.2: wind 0,6 / 0,2 / 0 ; thermal 0,6 / 0,6 / 0,5.
        self.assertEqual((0.6, 0.2, 0.0), actions.factors("wind")[:3])
        self.assertEqual((0.6, 0.6, 0.5), actions.factors("temperature")[:3])

    def test_lm2_is_exclusive_and_has_no_frequent_factor(self):
        model = actions.action("traffic_lm2")
        self.assertTrue(model.exclusive)
        # EN 1990 Table A.2 gives ψ1 = 0 for the single axle of LM2.
        self.assertEqual(0.0, model.psi1)

    def test_lane_widths_follow_table_4_1(self):
        # 3,75 m for the first lane, 3,50 m for the second and third, and
        # 3,00 m for every lane beyond.
        self.assertEqual([3.75], actions.lane_widths(1))
        self.assertEqual([3.75, 3.5], actions.lane_widths(2))
        self.assertEqual([3.75, 3.5, 3.5], actions.lane_widths(3))
        self.assertEqual([3.75, 3.5, 3.5, 3.0], actions.lane_widths(4))

    def test_psi_factors_of_lm1_follow_table_6_3(self):
        # One loaded lane carries the full value; two or more lanes share the
        # frequent value of 0,75 and the quasi permanent value of 0.
        self.assertEqual((1.0, 1.0, 1.0), actions.psi_factors(1))
        self.assertEqual((1.0, 0.75, 0.0), actions.psi_factors(2))
        self.assertEqual((1.0, 0.75, 0.0), actions.psi_factors(4))

    def test_multiple_presence_follows_table_6_1(self):
        # The uniformly distributed system is scaled by 1,0 / 0,8 / 0,6 / 0,5.
        self.assertEqual(1.0, actions.multiple_presence(1))
        self.assertEqual(0.8, actions.multiple_presence(2))
        self.assertEqual(0.6, actions.multiple_presence(3))
        self.assertEqual(0.5, actions.multiple_presence(4))
        # The tandem system is never scaled.
        self.assertEqual(1.0, actions.multiple_presence(4, system=False))

    def test_lane_load_sums_the_three_bands(self):
        # q1k + q2k + q3k = 9 + 4 + 3 = 16 kN/m², scaled by αQ1 and by the
        # multiple presence factor of the lanes that are loaded together.
        self.assertAlmostEqual(16.0, actions.lm1_lane_load(1))
        self.assertAlmostEqual(16.0 * 0.8, actions.lm1_lane_load(2))

    def test_tandem_axes_follow_table_4_2(self):
        axes = actions.lm1_tandem_axes()
        self.assertEqual([150.0, 150.0, 200.0, 200.0], [a["load_kN"] for a in axes])
        self.assertAlmostEqual(2.0, axes[1]["position_m"])
        self.assertAlmostEqual(1.3, axes[3]["position_m"])

    def test_the_load_type_of_an_unknown_action_is_user_defined(self):
        self.assertEqual("USER", actions.load_type("not-an-action"))
        self.assertEqual("W", actions.load_type("wind"))
        self.assertEqual("STL", actions.load_type("settlement"))


class MidPublicationTests(unittest.TestCase):
    """The records of the STLD, MVCD, MVLDeu and LCOM tables."""

    def test_a_static_case_carries_the_type_of_its_action(self):
        record = midas_actions.static_load_case("W1", "wind")
        self.assertEqual("W", record["TYPE"])
        self.assertEqual("W1", record["NAME"])

    def test_an_unknown_action_is_written_as_a_user_defined_load(self):
        # A load that names no known action keeps the neutral type, which is
        # the only safe fallback: a wrong type would change how Civil treats
        # the self weight or the creep of the case.
        self.assertEqual("USER", midas_actions.static_load_case("X", "not-an-action")["TYPE"])

    def test_the_moving_load_code_is_the_eurocode(self):
        self.assertEqual({"CODE": "EUROCODE"}, midas_actions.moving_load_code())

    def test_the_moving_load_case_carries_psi_and_presence(self):
        record = midas_actions.moving_load_case("LM1", "traffic_lm1",
                                                 lane_names=["LANE_1", "LANE_2"],
                                                 lanes=2)
        # Load model 1 is the tandem and the uniformly distributed system.
        self.assertEqual(1, record["TYPE_LOADMODEL"])
        self.assertEqual("Load Model 1", record["VHLNAME1"])
        self.assertEqual(["LANE_1", "LANE_2"], record["SLN_LIST"])
        # The ψ1 factors of EN 1991-2 Table 6.3 and the presence factors of
        # Table 6.1 are written into the case itself.
        self.assertEqual(1.0, record["SCALE_FACTOR1"])
        self.assertEqual(0.75, record["SCALE_FACTOR2"])
        self.assertEqual(0.75, record["SCALE_FACTOR3"])
        self.assertEqual(1.0, record["MULTI_FACTOR1"])
        self.assertEqual(0.8, record["MULTI_FACTOR2"])
        self.assertEqual(0.6, record["MULTI_FACTOR3"])

    def test_a_leading_moving_load_case_ignores_the_psi_factor(self):
        record = midas_actions.moving_load_case("LM1", "traffic_lm1", leading=True)
        self.assertTrue(record["OPT_LEADING"])

    def test_lm2_is_written_as_a_sub_load_case(self):
        record = midas_actions.moving_load_case("LM2", "traffic_lm2",
                                                 lane_names=["LANE_1"])
        self.assertEqual(2, record["TYPE_LOADMODEL"])
        self.assertEqual("Load Model 2", record["SUB_LOAD_LIST"][0]["NAME"])

    def test_an_action_without_a_model_is_refused(self):
        with self.assertRaises(ValueError):
            midas_actions.moving_load_case("X", "wind")

    def test_a_lane_carries_its_width_and_its_elements(self):
        record = midas_actions.lane("LANE_1", 3.75,
                                    elements=[{"element": 7, "eccentricity_m": -2.0}])
        self.assertEqual(3.75, record["COMMON"]["WIDTH"])
        self.assertEqual("LANE", record["COMMON"]["LOAD_DIST"])
        self.assertEqual(7, record["LANE_ITEMS"][0]["ELEM"])
        self.assertEqual(-2.0, record["LANE_ITEMS"][0]["ECC"])

    def test_the_combination_tables_carry_the_same_terms(self):
        combos = [{"name": "EC0001", "family": "ULS", "equation": "6.10",
                   "terms": [{"case": "SW", "analysis": "ST", "factor": 1.35},
                             {"case": "LM1", "analysis": "MV", "factor": 1.35}]},
                  {"name": "EC0002", "family": "SLS-CHAR", "equation": "6.14b",
                   "terms": [{"case": "SW", "analysis": "ST", "factor": 1.0}]}]
        general, concrete = midas_actions.combination_tables(combos)
        self.assertEqual(general["1"]["vCOMB"], concrete["1"]["vCOMB"])
        self.assertEqual("STRENGTH", general["1"]["ACTIVE"])
        self.assertEqual("SERVICE", general["2"]["ACTIVE"])
        # The serviceability type follows the family of the combination.
        self.assertEqual(0, general["1"]["iSERV_TYPE"])
        self.assertEqual(1, general["2"]["iSERV_TYPE"])
        self.assertEqual("CONC", concrete["1"]["KIND"])
        self.assertEqual("GEN", general["1"]["KIND"])

    def test_the_moving_tables_are_empty_without_a_moving_case(self):
        tables, names, notes = midas_actions.moving_tables(
            [{"name": "SW", "kind": "permanent"}])
        self.assertEqual([], names)
        self.assertEqual({}, tables["MVLDeu"])


if __name__ == "__main__":
    unittest.main()
