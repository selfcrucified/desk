import unittest
from decimal import Decimal
from deskapp.quicktools import evaluate, convert, format_number, query_tool, MAX_INPUT


class CalculatorTests(unittest.TestCase):
    def test_arithmetic_precedence_and_exact_decimal(self):
        cases={"2+3*4":"14","(2+3)*4":"20","2,5×4":"10","8÷2":"4","−2^2":"-4",
               "2^8":"256","-5+2":"-3","0.1+0.2":"0.3","12%5":"2","1.2e2+3":"123"}
        for expr,expected in cases.items():
            with self.subTest(expr=expr): self.assertEqual(evaluate(expr),Decimal(expected))

    def test_allowed_functions_and_constants(self):
        self.assertEqual(evaluate("sqrt(81)"),9)
        self.assertEqual(evaluate("abs(-5)"),5)
        self.assertEqual(evaluate("round(2.5)"),2)
        self.assertEqual(format_number(evaluate("pi")),"3.14159265359")
        self.assertEqual(format_number(evaluate("e")),"2.71828182846")
        self.assertEqual(format_number(evaluate("1/3")),"0.333333333333")

    def test_reject_arbitrary_python(self):
        for expr in ("__import__('os')", "open('a')", "(1).__class__", "[1][0]", "lambda:1", "True", "1j",
                     "[x for x in []]", "a=1", "1;2", "0xff", "1_000", "sqrt(x=2)", "1<<5", "1//2"):
            with self.subTest(expr=expr),self.assertRaises(ValueError): evaluate(expr)

    def test_bounds_and_arithmetic_errors(self):
        for expr in ("1/0", "sqrt(-1)", "2^101", "2^-101", "1e1001", "(1e800)*(1e800)", "1e-1001", "1+"*MAX_INPUT+"1"):
            with self.subTest(expr=expr),self.assertRaises(ValueError): evaluate(expr)
        self.assertEqual(format_number(evaluate("1e1000")),"1e+1000")

    def test_format_output_bounded(self):
        self.assertEqual(format_number(Decimal("0.0000001")),"1e-7")
        self.assertEqual(format_number(Decimal("-0")),"0")
        self.assertEqual(format_number(Decimal("1200.00")),"1200")


class ConverterTests(unittest.TestCase):
    def result(self,expr):
        n,unit=convert(expr)
        return format_number(n)+" "+unit

    def test_length_mass_volume(self):
        pairs={"2 cm -> mm":"20 mm","1 in to mm":"25.4 mm","1 mi to km":"1.609344 km",
               "1 lb to kg":"0.45359237 kg","2,5 л в мл":"2500 ml","1 gal_us to l":"3.785411784 l"}
        for expr,expected in pairs.items():
            with self.subTest(expr=expr):self.assertEqual(self.result(expr),expected)

    def test_pressure_speed_data(self):
        pairs={"25 psi to bar":"1.72368932329 bar","1 atm to Pa":"101325 Pa","3.6 км/ч в м/с":"1 m/s",
               "1 m/s to km/h":"3.6 km/h","1 mph to km/h":"1.609344 km/h","1 GiB to MiB":"1024 MiB",
               "1 GB to MB":"1000 MB","1 GB to GiB":"0.931322574615 GiB"}
        for expr,expected in pairs.items():
            with self.subTest(expr=expr):self.assertEqual(self.result(expr),expected)

    def test_temperature_and_absolute_zero(self):
        pairs={"0 C to F":"32 °F","32 F to C":"0 °C","-40 C to F":"-40 °F","0 K to C":"-273.15 °C",
               "-459.67 F to K":"0 K","100 C to K":"373.15 K"}
        for expr,expected in pairs.items():
            with self.subTest(expr=expr):self.assertEqual(self.result(expr),expected)
        for expr in ("-1 K to C","-274 C to F","-460 F to K"):
            with self.subTest(expr=expr),self.assertRaises(ValueError):convert(expr)

    def test_no_cross_dimension_or_unknown_units(self):
        for expr in ("1 m to kg","2 cats to dogs","5","1 m to", "1e1001 m to cm", "1 m to __import__('os')"):
            with self.subTest(expr=expr),self.assertRaises(ValueError):convert(expr)

    def test_tool_routing_and_copy_values(self):
        for query in ("FLOW","run:work","C:/notes","https://site.test","cmd:calc"):
            self.assertIsNone(query_tool(query))
        self.assertEqual(query_tool("=2+2").copy_text,"4")
        self.assertEqual(query_tool("СЧЁТ: 2+2").value,"4")
        self.assertEqual(query_tool("conv: 1 km to m").copy_text,"1000 m")
        self.assertTrue(query_tool("=1/0").error)
        self.assertFalse(query_tool("=1/0").copy_text)
        self.assertFalse(query_tool("conv:").error)
        self.assertFalse(query_tool("conv:").copy_text)

if __name__ == "__main__":
    unittest.main()
