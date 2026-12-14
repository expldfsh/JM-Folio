import unittest

from jmfolio.library.tags import NONE, TagOptions, split_tags, tag_key, tag_spans


class TagTests(unittest.TestCase):
    def test_a_field_splits_at_every_separator(self):
        self.assertEqual(list(split_tags("a, b；c|d").values()), ["a", "b", "c", "d"])
        self.assertEqual(list(split_tags("纯爱、姐姐，中文;全彩｜短篇/单行本／连载\n汉化").values()),
                         ["纯爱", "姐姐", "中文", "全彩", "短篇", "单行本", "连载", "汉化"])

    def test_spaces_inside_a_tag_stay_and_around_it_go(self):
        self.assertEqual(split_tags("  Full   Color ,  big  breasts "), {"full color": "Full Color", "big breasts": "big breasts"})

    def test_case_and_width_do_not_make_another_tag(self):
        self.assertEqual(tag_key("Full Color"), tag_key("ｆｕｌｌ　ｃｏｌｏｒ"))
        self.assertEqual(tag_key("ＮＴＲ"), "ntr")
        # The first spelling is the one shown.
        self.assertEqual(split_tags("Full Color、full color、FULL COLOR、ntr"), {"full color": "Full Color", "ntr": "ntr"})

    def test_nothing_gives_no_tags(self):
        for text in ("", None, "  ", "、，,;", "\n"):
            with self.subTest(text=text):
                self.assertEqual(split_tags(text), {})

    def test_spans_point_at_the_tags_in_the_text(self):
        text = " 纯爱 、 Full Color,纯爱；x"
        self.assertEqual([(text[start:end], key) for start, end, key in tag_spans(text)],
                         [("纯爱", "纯爱"), ("Full Color", "full color"), ("x", "x")])

    def test_other_values_are_read_as_text(self):
        self.assertEqual(split_tags(2024), {"2024": "2024"})


class TagOptionsTests(unittest.TestCase):
    def setUp(self):
        self.options = TagOptions({}, {}, {"a": ["A", 10], "b": ["B", 6], "c": ["C", 4]}, {})
        self.options.update()
        self.options.sort(False, str)

    def test_counts_change_in_place_until_the_next_explicit_sort(self):
        options = self.options
        options.included["c"] = "C"
        options.counts.clear()
        options.counts.update({"c": ["C", 4], "a": ["A", 2]})
        options.update()
        self.assertEqual(list(options.names), ["a", "b", "c"])
        self.assertEqual([options.count(k) for k in options.names], [2, 0, 4])
        options.sort(False, str)
        self.assertEqual(list(options.names), ["c", "a", "b"])
        options.sort(True, str)
        self.assertEqual(list(options.names), ["a", "b", "c"])

    def test_hidden_tags_keep_their_place_and_their_own_counts(self):
        options = self.options
        del options.counts["b"]
        options.hidden.update({"b": "B", "other": "Other"})
        options.hidden_counts["b"] = 6
        options.update()
        self.assertEqual(list(options.names), ["a", "b", "c", "other"])
        self.assertEqual(options.matching("", True, "无标签"), ["b", "other"])
        self.assertEqual(options.matching("ＯＴＨ", True, "无标签"), ["other"])
        self.assertEqual(options.count("b"), 6)
        self.assertEqual(options.count("other"), 0)
        options.hidden.clear()
        options.update()
        self.assertEqual(options.matching("", True, "无标签"), [])
        self.assertEqual(options.count("b"), 0)

    def test_search_only_narrows_the_options_and_special_row_is_searchable(self):
        options = self.options
        options.included.update({"out": "Out", NONE: ""})
        options.update()
        self.assertEqual(options.matching("标签", False, "无标签"), [NONE])
        self.assertEqual(options.matching("B", False, "无标签"), ["b"])
        self.assertEqual(options.included, {"out": "Out", NONE: ""})
        self.assertEqual(options.count("out"), 0)


if __name__ == "__main__":
    unittest.main()
