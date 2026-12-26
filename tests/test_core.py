import json
import unittest
from pathlib import Path
from unittest.mock import patch
from tempfile import TemporaryDirectory

from wishpcb.intent import compile_plan, NETS
from wishpcb.verify import check_patch, check_report
from wishpcb.model import propose


def case(n):
    return json.loads((Path(__file__).parents[1] / f"cases/0{n}.json").read_text())


class Core(unittest.TestCase):
    def test_arc_geometry(self):
        path = compile_plan(case(1))["outline"]
        self.assertEqual(path[:2],path[-2:])
        self.assertEqual(path[2::4],["ARC"]*3)
        self.assertEqual(path[3::4],[-60]*3)
        for i in (0,4,8):
            x,y = path[i:i+2]
            a,b = path[i+4:i+6]
            self.assertAlmostEqual(((x-a)**2+(y-b)**2)**0.5*0.0254,100)

    def test_other_assembly(self):
        self.assertNotEqual(compile_plan(case(1))["part"],compile_plan(case(3))["part"])

    def test_bad_input(self):
        for invalid in [dict(case(2), code="anything"), dict(case(2), net="BAT"),
                        dict(case(2), width_mil=True), dict(case(2), width_mil=float("nan")),
                        dict(case(1), module="motor"), dict(case(1), shape={"kind":"circle"})]:
            with self.assertRaises(ValueError):
                compile_plan(invalid)

    def test_unknown_result_blocks(self):
        report = {"sch":NETS, "pcb":NETS, "erc":[],
                  "pads":{ref+"."+pin:[0,0,net] for ref,pins in NETS.items() for pin,net in pins.items()},
                  "drc":{"state":"passed","totalCount":0,"failedItems":1,"violations":[]}}
        with self.assertRaisesRegex(ValueError, "不完整"):
            check_report(report,case(1)["shape"])

    def test_guard(self):
        with TemporaryDirectory() as tmp:
            a,b = Path(tmp)/"a",Path(tmp)/"b"
            for root in (a,b):
                root.mkdir()
                (root/"sch").mkdir()
                (root/"sch"/"p.esch2").write_text("unchanged")
            def pcb(root, width, other):
                rows = ['{"type":"DOCHEAD"}||{"uuid":"board"}|']
                for net,w in [("MID",width),("REF_LOW",other)]:
                    rows.append(json.dumps(dict(type="LINE",id=net))+"||"+
                                json.dumps(dict(netName=net,width=w))+"|")
                (root/"p.epcb2").write_text("\n".join(rows))
            pcb(a,10,10)
            pcb(b,16,10)
            self.assertTrue(check_patch(a,b,case(2),["MID"])["schematic_bytes_unchanged"])
            pcb(b,16,11)
            with self.assertRaisesRegex(ValueError,"范围外"):
                check_patch(a,b,case(2),["MID"])

    @patch.dict("os.environ",WISH_PROVIDER="compatible",WISH_MODEL="test-model",WISH_BASE_URL="http://localhost:1234/v1")
    @patch("wishpcb.providers.build_opener")
    def test_protocol_only(self, request):
        request.return_value.open.return_value.__enter__.return_value.read.return_value = json.dumps({
            "choices":[{"message":{"content":json.dumps(case(2))}}]}).encode()
        self.assertEqual(propose("MID 加宽到 16 mil")[0],case(2))
