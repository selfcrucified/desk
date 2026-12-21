import json
import tempfile
import threading
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import Mock

from deskapp.core import Config, Item, auto_target, dispatch, scene_items
from deskapp.scenarios import Scene, build_plan, run_plan, plan_preview, validate_scenes
from deskapp.search import parse_query, scoped_catalog, search


def item(ident,kind="open",target="C:/test",**kw):
    return Item(ident,ident,kind,target,**kw)


def scene(steps=("a","b"), **kw):
    return Scene("scene-test","Office",steps,**kw)


class SceneTests(unittest.TestCase):
    def test_roundtrip_and_old_config_migration(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/"config.json"
            path.write_text(json.dumps({"schema":1,"items":[asdict(item("a")),asdict(item("b"))],"recent":["b"]}))
            c=Config.load(path)
            self.assertEqual(c.scenes,[])
            self.assertEqual(c.recent,["b"])
            c.scenes=[scene(pinned=True, aliases="work", delay_ms=1000)]
            c.save(path)
            self.assertEqual(Config.load(path),c)
            self.assertEqual(json.loads(path.read_text())["scenes"][0]["steps"],["a","b"])

    def test_validation(self):
        valid=asdict(scene())
        for overrides in ({"id":"bad"},{"name":""},{"steps":[]},{"steps":["a","a"]},
                          {"steps":["scene-other"]},{"steps":[str(x) for x in range(13)]},
                          {"delay_ms":True},{"delay_ms":-1},{"delay_ms":5001},{"aliases":42}):
            with self.subTest(overrides=overrides),self.assertRaises(ValueError):
                Scene.from_dict({**valid,**overrides})
        with self.assertRaises(ValueError): validate_scenes([valid,valid])
        with self.assertRaises(ValueError): validate_scenes([valid],{"scene-test"})

    def test_scene_search_and_pin_mapping(self):
        rec=scene(pinned=True,aliases="work")
        cards=scene_items([rec])
        self.assertEqual(cards[0].kind,"scene")
        self.assertTrue(cards[0].pinned)
        self.assertEqual(parse_query("режим:office"),("run","office"))
        self.assertEqual(scoped_catalog([*cards,item("a")],[],[],"run"),cards)
        self.assertEqual(search(cards,"work"),cards)
        with self.assertRaises(ValueError): dispatch(cards[0])

    def test_plan_resolves_auto_and_preserves_order(self):
        a=item("a","auto","FLOW")
        b=item("b","command","notepad.exe",args=("a & b",))
        resolved=Item("app-flow","FLOW","open","C:/FLOW.lnk")
        plan=build_plan(scene(("b","a")),[a,b],[resolved],auto_target)
        self.assertEqual([x.target for x in plan],[b,resolved])
        self.assertEqual([x.name for x in plan],["b","a"])
        preview=plan_preview(plan,500)
        self.assertIn("notepad.exe",preview);self.assertIn("a & b",preview)
        self.assertIn("C:/FLOW.lnk",preview)
        self.assertIn("0.5",preview)

    def test_missing_and_unresolved_references_block_whole_plan(self):
        with self.assertRaisesRegex(ValueError,"missing"):
            build_plan(scene(("a","missing")),[item("a")],[],auto_target)
        with self.assertRaisesRegex(ValueError,"a"):
            build_plan(scene(("a",)),[item("a","auto","FLOW")],[],auto_target)
        with self.assertRaises(ValueError):
            build_plan(scene(("a",)),[item("a","internal")],[],auto_target)

    def test_order_and_progress(self):
        a,b=item("a"),item("b")
        plan=build_plan(scene(),[a,b],[],auto_target)
        launch,progress=Mock(),Mock()
        result=run_plan(plan,launch,0,progress=progress)
        self.assertTrue(result.success)
        self.assertEqual([c.args[0] for c in launch.call_args_list],[a,b])
        self.assertEqual([c.args for c in progress.call_args_list],[(1,2,"a"),(2,2,"b")])

    def test_first_failure_stops_remaining_steps(self):
        items=[item("a"),item("b"),item("c")]
        plan=build_plan(scene(("a","b","c")),items,[],auto_target)
        launch=Mock(side_effect=[None,RuntimeError("failure")])
        result=run_plan(plan,launch,0)
        self.assertFalse(result.success)
        self.assertEqual((result.completed,result.total,result.failed_name,result.error),(1,3,"b","failure"))
        self.assertEqual(launch.call_count,2)

    def test_cancel_before_and_between_steps(self):
        plan=build_plan(scene(),[item("a"),item("b")],[],auto_target)
        launch=Mock();cancel=threading.Event();cancel.set()
        result=run_plan(plan,launch,0,cancel)
        self.assertTrue(result.cancelled);self.assertEqual(result.completed,0);launch.assert_not_called()
        cancel.clear()
        result=run_plan(plan,launch,5000,cancel,lambda *_:cancel.set())
        self.assertTrue(result.cancelled);self.assertEqual(result.completed,1);self.assertEqual(launch.call_count,1)

if __name__ == "__main__":
    unittest.main()
