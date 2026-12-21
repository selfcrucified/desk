import json
import tempfile
import unittest
from dataclasses import asdict, replace
from pathlib import Path
from unittest.mock import Mock, patch

from deskapp.core import Config, Item, auto_target, dispatch
from deskapp.parameters import parameter_names, resolve_parameters
from deskapp.scenarios import Scene, build_plan, resolve_plan_parameters, plan_preview, run_plan


def template(args=("{файл}",), **kwargs):
    return Item("x", "Editor", "command", "notepad.exe", args=args, prompt_args=True, **kwargs)


class ParameterTests(unittest.TestCase):
    def test_explicit_opt_in_and_old_configs(self):
        item = template()
        self.assertEqual(parameter_names(item), ("файл",))
        raw = asdict(item)
        del raw["prompt_args"]
        old = Item.from_dict(raw)
        self.assertFalse(old.prompt_args)
        self.assertEqual(parameter_names(old), ())
        self.assertEqual(resolve_parameters(old, {}), old)

    def test_parameter_validation(self):
        base = asdict(template())
        for extra in (
            {"target":"script.ps1"}, {"target":"script.cmd"}, {"kind":"open"},
            {"args":["literal"]}, {"args":["--file={файл}"]},
            {"args":[f"{{p{i}}}" for i in range(7)]}, {"prompt_args":"true"},
        ):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                Item.from_dict({**base, **extra})

    def test_exact_arguments_no_recursive_expansion(self):
        item = template(("--file", "{файл}", "{файл}", "{mode}", "--literal={mode}"))
        self.assertEqual(parameter_names(item),("файл","mode"))
        value = 'C:\\Some path\\a & b.txt'
        resolved = resolve_parameters(item, {"файл":value, "mode":"{файл}"})
        self.assertEqual(resolved.args, ("--file",value,value,"{файл}","--literal={mode}"))
        self.assertFalse(resolved.prompt_args)
        self.assertTrue(item.prompt_args)
        with patch("deskapp.core.subprocess.Popen") as popen, patch("deskapp.core.resolve_executable", return_value="notepad.exe"):
            dispatch(resolved)
            self.assertEqual(popen.call_args.args[0],["notepad.exe",*resolved.args])
            self.assertIs(popen.call_args.kwargs["shell"],False)

    def test_invalid_values_rejected(self):
        item = template()
        for values in ({}, {"файл":"x","extra":"y"}, {"файл":""}, {"файл":"  "},
                       {"файл":"abc\x00def"}, {"файл":"a\nb"}, {"файл":"a"*1025}, {"файл":3}):
            with self.subTest(values=str(values)[:80]),self.assertRaises(ValueError):
                resolve_parameters(item, values)

    def test_unresolved_never_dispatches(self):
        with patch("deskapp.core.subprocess.Popen") as run:
            with self.assertRaisesRegex(ValueError,"параметры"):
                dispatch(template())
            run.assert_not_called()

    def test_config_persists_template_not_value(self):
        item = template()
        c = Config(items=[item])
        resolved = resolve_parameters(item, {"файл":"PRIVATE VALUE"})
        self.assertEqual(resolved.args, ("PRIVATE VALUE",))
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / "config.json"
            c.save(p)
            self.assertNotIn("PRIVATE VALUE",p.read_text(encoding="utf-8"))
            self.assertEqual(Config.load(p).items, [item])

    def test_scene_prompt_cancel_before_any_launch(self):
        a,b = template(),replace(template(),id="y")
        plan = build_plan(Scene("scene-x","Test",("x","y")),[a,b],[],auto_target)
        collector = Mock(side_effect=[resolve_parameters(a,{"файл":"a.txt"}), None])
        self.assertIsNone(resolve_plan_parameters(plan,collector))
        self.assertEqual(collector.call_count,2)
        with self.assertRaises(ValueError):
            resolve_plan_parameters(plan, lambda item:item)

    def test_scene_prompt_all_before_exact_preview(self):
        a,b = template(),replace(template(),id="y",args=("{режим}",))
        plan = build_plan(Scene("scene-x","Test",("x","y")),[a,b],[],auto_target)
        result = resolve_plan_parameters(plan, lambda i:resolve_parameters(i,{parameter_names(i)[0]:"a & b"}))
        self.assertEqual([s.target.args for s in result],[("a & b",),("a & b",)])
        self.assertIn("['a & b']",plan_preview(result,500))
        dispatcher = Mock()
        self.assertTrue(run_plan(result, dispatcher, 0).success)
        self.assertEqual(dispatcher.call_count, 2)
        self.assertTrue(all(i.prompt_args for i in (a,b)))
