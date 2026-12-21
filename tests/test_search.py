import unittest
from deskapp.core import Item
from deskapp.search import (edit_distance, parse_query, scoped_catalog,
                            search_with_info, search, layout_variants)


def item(id, name, kind="open", target="C:/test", **kwargs):
    return Item(id, name, kind, target, **kwargs)


class SearchTests(unittest.TestCase):
    def test_scopes_and_unrecognised_colons(self):
        expected = [("app:flow", ("app", "flow")), ("ФАЙЛ: лекция", ("file", "лекция")),
                    ("cmd:", ("cmd", "")), ("web:notes", ("web", "notes")),
                    ("C:/docs", (None, "C:/docs")), ("https://site.test", (None, "https://site.test"))]
        for raw, parsed in expected:
            with self.subTest(raw=raw):
                self.assertEqual(parse_query(raw), parsed)

    def test_scope_isolation(self):
        a = item("a", "FLOW", "auto", "FLOW")
        b = item("b", "Task", "task", "Task")
        c = item("c", "NOTES", "url", "https://site.test")
        d = item("d", "Project", "open", "C:/docs")
        e = item("e", "Run", "open", "C:/run.exe")
        f = item("f", "App", "open", "C:/app.lnk")
        g = item("g", "Website", "open", "C:/web.url")
        h = item("h", "Lesson", "open", "C:/lesson.pdf")
        configs = [a,b,c,d,e]; apps = [f,g]; files = [h]
        self.assertEqual(scoped_catalog(configs, apps, files, "app"), [a,e,f])
        self.assertEqual(scoped_catalog(configs, apps, files, "file"), [d,h])
        self.assertEqual(scoped_catalog(configs, apps, files, "cmd"), [b])
        self.assertEqual(scoped_catalog(configs, apps, files, "web"), [c,g])

    def test_layout_both_directions(self):
        flow = item("f", "FLOW")
        lecture = item("l", "Лекция")
        result = search_with_info([flow,lecture], "адщц")
        self.assertEqual((result.items,result.mode,result.corrected), ([flow],"layout","flow"))
        result = search_with_info([flow,lecture], "ktrwbz")
        self.assertEqual((result.items,result.mode,result.corrected), ([lecture],"layout","лекция"))
        self.assertFalse(layout_variants("flow лекция"))

    def test_literal_priority_over_layout_and_fuzzy(self):
        original = item("a", "адщц")
        other = item("b", "FLOW")
        result = search_with_info([original,other], "адщц")
        self.assertEqual(result.items,[original]); self.assertEqual(result.mode,"literal")
        literal = item("c", "flwo")
        result = search_with_info([other,literal], "flwo")
        self.assertEqual(result.items,[literal]); self.assertEqual(result.mode,"literal")

    def test_typos_and_transposition(self):
        flow = item("a", "FLOW")
        lecture = item("b", "LECTURE")
        self.assertEqual(search_with_info([flow,lecture],"flwo").items,[flow])
        result = search_with_info([flow,lecture], "letcure")
        self.assertEqual(result.items,[lecture]); self.assertEqual(result.mode,"fuzzy")
        self.assertEqual(search([flow],"fl"),[flow])
        self.assertEqual(search([flow],"fw"),[])
        self.assertEqual(search([flow],"random"),[])

    def test_fuzzy_aliases_only_not_paths(self):
        record = item("x", "Cat", target="C:/lecture", aliases="лекция")
        self.assertEqual(search([record], "лецкия"), [record])
        self.assertEqual(search([record], "letcure"), [])

    def test_distance(self):
        for a,b,n,expected in [("flow","flwo",1,1),("notes","note",1,1),("lecture","letcure",2,1),
                                ("ab","cd",1,2),("","ab",1,2),("foo","foo",1,0)]:
            with self.subTest(a=a,b=b):
                self.assertEqual(edit_distance(a,b,n),expected)

    def test_dedup_empty_and_limit(self):
        a = item("a", "A"); b = item("b", "B", pinned=True)
        self.assertEqual(search([a,b,a], "", limit=1), [b])
        self.assertEqual(search([a,b,a], "", recent=["a"]), [a,b])


if __name__ == "__main__":
    unittest.main()
