import unittest
from .math_verify import verify_math_expr as check


class TestMathVerify(unittest.TestCase):
    def test_ode_substitution_resonance(self):
        item={"kind":"ode_exp_poly","operator":[1,-2,1],"exp_rate":1,"candidate_poly":[0,0,1],"rhs_poly":[2]}
        self.assertEqual(check(item)["status"],"match")
        self.assertEqual(check({**item,"candidate_poly":[0,1]})["status"],"mismatch")

    def test_reversed_limits(self):
        self.assertEqual(check({"kind":"definite_polynomial_integral","integrand":[0,1],
                                "lower":2,"upper":0,"claimed_value":-2})["status"],"match")
        self.assertEqual(check({"kind":"definite_polynomial_integral","integrand":["1/3",2],
                                "lower":0,"upper":1,"claimed_value":"4/3"})["status"],"match")

    def test_vieta_multiplicity(self):
        item={"kind":"vieta_rational_roots","polynomial":[2,-4,2],"roots":[1,1]}
        self.assertEqual(check(item)["status"],"match")
        self.assertEqual(check({**item,"roots":[1]})["status"],"mismatch")

    def test_maclaurin_combination(self):
        item={"kind":"maclaurin","polynomial":[0,-1],"terms":[{"basis":"sin","scale":1}],
              "claimed_coefficients":[0,0,0,"-1/6",0,"1/120"]}
        self.assertEqual(check(item)["status"],"match")
        self.assertEqual(check(item)["through_degree"],5)
        self.assertEqual(check({**item,"claimed_coefficients":[0,0,0,"1/6"]})["status"],"mismatch")
        for kind,target in [("cos",[1,0,"-1/2"]),("exp",[1,1,"1/2"]),("atan",[0,1,0]),
                            ("log1p",[0,1,"-1/2"]),("one_over_one_minus_x",[1,1,1])]:
            self.assertEqual(check({"kind":"maclaurin","terms":[{"basis":kind}],
                                    "claimed_coefficients":target})["status"],"match")

    def test_invalid_or_unstructured_input_is_never_evaluated(self):
        self.assertEqual(check("x''+x=1")["status"],"unsupported")
        self.assertEqual(check({"kind":"arbitrary_python"})["status"],"unsupported")
        self.assertEqual(check({"kind":"ode_exp_poly","operator":[1],"rhs_poly":[1],
                                "candidate_poly":["open('x')"]})["status"],"invalid_input")
        self.assertEqual(check({"kind":"definite_polynomial_integral","integrand":[2],
                                "lower":0,"upper":"1/0","claimed_value":1})["status"],"invalid_input")


if __name__=="__main__":
    unittest.main()
