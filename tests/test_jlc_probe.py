"""Export parsing only. Never used as evidence of an editor run."""
import unittest

from probes.jlc import reconcile


class ExportContract(unittest.TestCase):
    bom = "Designator\tQuantity\tFootprint\tSupplier Part\r\nX1,X2\t2\tP\tCx\r\n".encode("utf-16")
    header = "Designator\tFootprint\tSMD\tMid X\tMid Y\tLayer\tRotation\r\n"

    def placement(self, second="X2", package="P"):
        text = self.header + '"X1"\t"P"\t"Yes"\t0mm\t0mm\tT\t0\r\r\n'
        text += f"{second}\t{package}\tNo\t1mm\t1mm\tT\t0\r\r\n"
        return text.encode("utf-16")

    def test_expand_and_split(self):
        self.assertEqual(reconcile(self.bom, self.placement(), ["X1", "X2"]),
                         {"refs": ["X1", "X2"], "smd": ["X1"], "non_smd": ["X2"]})

    def test_reject_wrong_exports(self):
        for b, p in [(self.bom, self.placement("X1")), (self.bom, self.placement(package="Y")),
                     (self.bom, self.placement("X3")), (b"utf8", self.placement()),
                     (self.bom.replace(b"\t\x002\x00", b"\t\x003\x00"), self.placement())]:
            with self.assertRaises(ValueError):
                reconcile(b, p, ["X1", "X2"])

    def test_missing_placement(self):
        with self.assertRaises(ValueError):
            reconcile(self.bom, self.placement(), ["X1", "X2", "X3"])
