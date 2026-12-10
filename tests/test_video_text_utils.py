"""video 文本纯函数 characterization 测试。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

VIDEO = Path(__file__).resolve().parents[1] / "code" / "video"
if str(VIDEO) not in sys.path:
    sys.path.insert(0, str(VIDEO))

from text_utils import char_grams, clean_speech, take_sentence  # noqa: E402


class CleanSpeechTests(unittest.TestCase):
    def test_keeps_normal_lines_and_drops_stage_directions(self):
        text = "你回来啦。\n（轻轻抱住你）\n我很想你。\n**提示词**不要念"
        self.assertEqual(clean_speech(text), "你回来啦。\n我很想你。")

    def test_empty_and_punctuation_only(self):
        self.assertEqual(clean_speech(""), "")
        self.assertEqual(clean_speech("\n（ ）\n……"), "")

    def test_meta_words_are_dropped(self):
        self.assertEqual(clean_speech("系统提示：不要这样\n嗯，我在。"), "嗯，我在。")


class TakeSentenceTests(unittest.TestCase):
    def test_short_buffer_returns_nothing(self):
        self.assertEqual(take_sentence("嗯。"), ("", "嗯。"))
        self.assertEqual(take_sentence("嗯。", first=True), ("", "嗯。"))

    def test_splits_at_sentence_end(self):
        sentence, rest = take_sentence("今天有点累，我先睡了。明天见。")
        self.assertEqual(sentence, "今天有点累，我先睡了。")
        self.assertEqual(rest, "明天见。")

    def test_first_mode_allows_comma(self):
        sentence, rest = take_sentence("没有不舒服，就是有点困。", first=True)
        self.assertEqual(sentence, "没有不舒服，")
        self.assertEqual(rest, "就是有点困。")

    def test_hard_cut_48_chars(self):
        text = "字" * 60
        sentence, rest = take_sentence(text)
        self.assertEqual(len(sentence), 48)
        self.assertEqual(len(rest), 12)

    def test_incomplete_returns_empty(self):
        self.assertEqual(take_sentence("今天有点累，我先"), ("", "今天有点累，我先"))


class CharGramsTests(unittest.TestCase):
    def test_removes_punctuation_and_stop_grams(self):
        grams = char_grams("今天，我们吃饭。")
        self.assertNotIn("今天", grams)
        self.assertIn("吃饭", grams)

    def test_empty(self):
        self.assertEqual(char_grams(""), set())


if __name__ == "__main__":
    unittest.main()
