"""Tests for the Russian presentation helpers (port of who.js / who_profile.js text rules)."""
from __future__ import annotations

import unittest
from datetime import datetime

from app import present


class TimeTests(unittest.TestCase):
    def test_fmt_time_matches_local_dd_mm_hh_mm(self) -> None:
        ts = 1766000000
        expected = datetime.fromtimestamp(ts).strftime("%d.%m %H:%M")
        self.assertEqual(present.fmt_time(ts), expected)
        self.assertEqual(present.fmt_time(0), "")
        self.assertEqual(present.fmt_time(None), "")
        self.assertEqual(present.fmt_time("garbage"), "")

    def test_fmt_clock(self) -> None:
        ts = 1766000000.5
        self.assertEqual(present.fmt_clock(ts), datetime.fromtimestamp(ts).strftime("%H:%M:%S"))
        self.assertEqual(present.fmt_clock(0), "")

    def test_short(self) -> None:
        self.assertEqual(present.short("abc", 5), "abc")
        self.assertEqual(present.short("abcdef", 5), "abcd\u2026")
        self.assertEqual(present.short(None, 5), "")

    def test_plural_ru(self) -> None:
        one, few, many = "матч", "матча", "матчей"
        self.assertEqual([present.plural_ru(n, one, few, many) for n in (1, 2, 4, 5, 11, 12, 21, 22, 25, 111)], [one, few, few, many, many, many, one, few, many, many])


class PercentTests(unittest.TestCase):
    def test_rounding_matches_js_math_round(self) -> None:
        self.assertEqual(present.percent(1, 3), 33)
        self.assertEqual(present.percent(2, 3), 67)
        self.assertEqual(present.percent(1, 2), 50)
        self.assertEqual(present.percent(5, 5), 100)
        self.assertEqual(present.percent(0, 5), 0)
        self.assertEqual(present.percent(3, 0), 0)


class PhraseTests(unittest.TestCase):
    def test_result_phrase(self) -> None:
        self.assertEqual(present.result_phrase(1, "with"), "Победил с вами")
        self.assertEqual(present.result_phrase(0, "with"), "Проиграл с вами")
        self.assertEqual(present.result_phrase(1, "vs"), "Проиграл против вас")
        self.assertEqual(present.result_phrase(0, "vs"), "Победил против вас")
        self.assertEqual(present.result_phrase(-1, "with"), "")
        self.assertEqual(present.result_phrase(1, "other"), "")

    def test_result_tone(self) -> None:
        self.assertEqual(present.result_tone(1), "good")
        self.assertEqual(present.result_tone(0), "bad")
        self.assertEqual(present.result_tone(-1), "neutral")


class CountTextTests(unittest.TestCase):
    def test_together_and_against(self) -> None:
        entry = {"m": 4, "mw": 3, "e": 1, "ew": 0, "recent": False}
        self.assertEqual(present.count_text(entry), "4 вместе \u00b7 75% \u00b7 1 против")

    def test_recent_flag_is_appended(self) -> None:
        entry = {"m": 4, "mw": 3, "e": 1, "ew": 0, "recent": True}
        self.assertEqual(present.count_text(entry), "4 вместе \u00b7 75% \u00b7 1 против \u00b7 недавно")

    def test_against_only_has_percent(self) -> None:
        entry = {"m": 0, "mw": 0, "e": 3, "ew": 1, "recent": False}
        self.assertEqual(present.count_text(entry), "3 против \u00b7 33%")

    def test_against_percent_is_hidden_when_together_exists(self) -> None:
        entry = {"m": 2, "mw": 1, "e": 3, "ew": 1, "recent": False}
        self.assertEqual(present.count_text(entry), "2 вместе \u00b7 50% \u00b7 3 против")

    def test_local_only_recent(self) -> None:
        self.assertEqual(present.count_text({"m": 1, "mw": -1, "e": 0, "ew": 0, "recent": True}), "1 недавно")
        self.assertEqual(
            present.count_text({"m": 2, "mw": -1, "e": 1, "ew": 1, "recent": True}),
            "2 недавно \u00b7 1 против",
        )

    def test_nothing(self) -> None:
        self.assertEqual(present.count_text({}), "")


class EntryViewTests(unittest.TestCase):
    def last(self, **kw):
        base = {"side": "with", "win": 1, "hero": "Haze", "k": 5, "d": 2, "a": 7, "time": 1766000000, "mode": "Ranked"}
        base.update(kw)
        return base

    def test_full_row_with_last_match(self) -> None:
        entry = {"id": "42", "n": "Friend", "m": 4, "mw": 3, "e": 1, "ew": 0, "recent": True, "last": self.last()}
        live = {"id": "42", "n": "LiveName", "side": "TeamEnemy"}
        view = present.entry_view(entry, live, "TeamFriendly")
        self.assertEqual(view["name"], "LiveName")
        self.assertEqual(view["full_name"], "LiveName")
        self.assertEqual(view["side"], "vs")
        self.assertEqual(view["hero"], "Haze")
        self.assertEqual(view["hero_line"], "Haze \u00b7 5/2/7")
        self.assertEqual(view["phrase"], "Победил с вами")
        self.assertEqual(view["tone"], "good")
        self.assertEqual(view["counts"], "4 вместе \u00b7 75% \u00b7 1 против \u00b7 недавно")
        self.assertEqual(view["when"], "Ranked \u00b7 " + present.fmt_time(1766000000))
        self.assertTrue(view["recent"])
        self.assertTrue(view["has_last"])
        self.assertEqual(view["total"], 5)
        self.assertTrue(view["expandable"])
        self.assertEqual(view["link_text"], "Все 5 матчей \u25be")

    def test_side_same_as_local_is_with(self) -> None:
        view = present.entry_view({"id": "42", "n": "F", "m": 1, "mw": 0, "e": 0, "last": self.last(win=0)}, {"side": "TeamEnemy"}, "TeamEnemy")
        self.assertEqual(view["side"], "with")
        self.assertEqual(view["phrase"], "Проиграл с вами")
        self.assertEqual(view["tone"], "bad")

    def test_side_opposite_is_vs(self) -> None:
        view = present.entry_view({"id": "42", "n": "F", "m": 0, "e": 2, "ew": 1, "last": self.last(side="vs", win=1)}, {"side": "TeamEnemy"}, "TeamFriendly")
        self.assertEqual(view["side"], "vs")
        self.assertEqual(view["phrase"], "Проиграл против вас")
        self.assertEqual(view["counts"], "2 против \u00b7 50%")

    def test_unknown_side_and_missing_last(self) -> None:
        entry = {"id": "42", "n": "OldFriend", "m": 2, "mw": 1, "e": 0, "last": None}
        view = present.entry_view(entry, None, "TeamFriendly")
        self.assertEqual(view["side"], "")
        self.assertEqual(view["name"], "OldFriend")
        self.assertEqual(view["hero_line"], "\u2014")
        self.assertEqual(view["phrase"], "Уже играли раньше")
        self.assertEqual(view["tone"], "neutral")
        self.assertEqual(view["counts"], "2 вместе \u00b7 50%")
        self.assertEqual(view["when"], "")
        self.assertFalse(view["has_last"])

    def test_single_shared_match_has_no_expander(self) -> None:
        entry = {"id": "42", "n": "Solo", "m": 0, "mw": 0, "e": 1, "ew": 1, "last": self.last(side="vs", win=0)}
        view = present.entry_view(entry, None, "TeamFriendly")
        self.assertEqual(view["total"], 1)
        self.assertFalse(view["expandable"])
        self.assertEqual(view["link_text"], "1 общий матч")

    def test_recent_only_entry(self) -> None:
        entry = {"id": "42", "n": "Recent", "m": 1, "mw": -1, "e": 0, "ew": 0, "recent": True, "last": None}
        view = present.entry_view(entry, {"side": "TeamFriendly"}, "TeamFriendly")
        self.assertEqual(view["phrase"], "Встречались недавно")
        self.assertEqual(view["tone"], "neutral")
        self.assertEqual(view["counts"], "")

    def test_recent_with_against_counts(self) -> None:
        entry = {"id": "42", "n": "X", "m": 2, "mw": -1, "e": 1, "ew": 1, "recent": True, "last": None}
        view = present.entry_view(entry, None, "TeamFriendly")
        self.assertEqual(view["phrase"], "Встречались недавно")
        self.assertEqual(view["counts"], "2 недавно \u00b7 1 против")

    def test_no_history_means_empty_texts(self) -> None:
        entry = {"id": "42", "n": "Nobody", "m": 0, "e": 0, "last": None}
        view = present.entry_view(entry, None, "TeamFriendly")
        self.assertEqual(view["phrase"], "")
        self.assertEqual(view["counts"], "")
        self.assertEqual(view["name"], "Nobody")

    def test_missing_kda_or_hero(self) -> None:
        entry = {"id": "42", "n": "F", "m": 1, "mw": 1, "last": self.last(hero="", k=-1, d=-1, a=-1)}
        view = present.entry_view(entry, None, "TeamFriendly")
        self.assertEqual(view["hero_line"], "\u2014")
        self.assertEqual(view["phrase"], "Победил с вами")
        entry2 = {"id": "42", "n": "F", "m": 1, "mw": 1, "last": self.last(hero="")}
        self.assertEqual(present.entry_view(entry2, None, "TeamFriendly")["hero_line"], "5/2/7")

    def test_long_name_is_shortened_but_full_name_kept(self) -> None:
        entry = {"id": "42", "n": "A" * 40, "m": 1, "mw": 1}
        view = present.entry_view(entry, None, "TeamFriendly")
        self.assertEqual(len(view["name"]), 24)
        self.assertTrue(view["name"].endswith("\u2026"))
        self.assertEqual(view["full_name"], "A" * 40)

    def test_visible_views_combines_snapshot_and_entries(self) -> None:
        snap = {"local_side": "TeamFriendly", "players": [{"id": "1", "n": "Live", "side": "TeamEnemy"}, {"id": "2", "n": "Other", "side": "TeamFriendly"}]}
        entries = [{"id": "1", "n": "Old", "m": 1, "mw": 1, "e": 0}, {"id": "2", "n": "Other", "m": 0, "e": 1, "ew": 0}]
        views = present.visible_views(snap, entries)
        self.assertEqual([v["id"] for v in views], ["1", "2"])
        self.assertEqual(views[0]["name"], "Live")
        self.assertEqual(views[0]["side"], "vs")
        self.assertEqual(views[1]["side"], "with")

    def test_all_player_views_includes_zero_game_players_sorted_and_hides_party(self) -> None:
        snap = {
            "me": "1",
            "local_side": "TeamFriendly",
            "players": [
                {"id": "1", "n": "Me", "side": "TeamFriendly"},
                {"id": "2", "n": "Party", "side": "TeamFriendly", "party": True},
                {"id": "3", "n": "AllyNew", "side": "TeamFriendly"},
                {"id": "4", "n": "AllyOld", "side": "TeamFriendly"},
                {"id": "5", "n": "EnemyNew", "side": "TeamEnemy"},
                {"id": "6", "n": "EnemyRival", "side": "TeamEnemy"},
                {"id": "7", "n": "Unknown", "side": ""},
            ],
        }
        entries = [
            {"id": "4", "n": "AllyOld", "m": 2, "mw": 1, "e": 1, "ew": 0},
            {"id": "6", "n": "EnemyRival", "m": 0, "mw": 0, "e": 5, "ew": 2},
            {"id": "2", "n": "Party", "m": 9, "e": 0},
        ]
        views = present.all_player_views(snap, entries)
        self.assertEqual([v["id"] for v in views], ["6", "4", "3", "5", "7"])
        self.assertEqual([v["total"] for v in views], [5, 3, 0, 0, 0])
        self.assertEqual(views[0]["side"], "vs")
        self.assertEqual(views[1]["side"], "with")
        zero = views[2]
        self.assertEqual(zero["name"], "AllyNew")
        self.assertEqual(zero["phrase"], "Общих матчей нет")
        self.assertEqual(zero["tone"], "neutral")
        self.assertEqual(zero["counts"], "")
        self.assertEqual(zero["hero_line"], "\u2014")
        self.assertFalse(zero["expandable"])
        self.assertEqual(views[3]["side"], "vs")
        self.assertEqual(views[4]["side"], "")
        self.assertNotIn("2", [v["id"] for v in views])

    def test_all_player_views_tiebreak_by_name_and_keep_entry_without_live_player(self) -> None:
        snap = {
            "me": "1",
            "local_side": "TeamFriendly",
            "players": [
                {"id": "2", "n": "beta", "side": "TeamFriendly"},
                {"id": "3", "n": "Alpha", "side": "TeamFriendly"},
            ],
        }
        entries = [
            {"id": "2", "n": "beta", "m": 1, "mw": 1, "e": 0},
            {"id": "3", "n": "Alpha", "m": 0, "e": 1, "ew": 0},
            {"id": "9", "n": "Gone", "m": 4, "mw": 0, "e": 0},
        ]
        views = present.all_player_views(snap, entries)
        self.assertEqual([v["id"] for v in views], ["9", "3", "2"])
        self.assertEqual(views[2]["side"], "with")


class ProfileViewTests(unittest.TestCase):
    def test_profile_counts(self) -> None:
        self.assertEqual(present.profile_counts({"m": 4, "mw": 3, "e": 1, "ew": 0, "local": 2}), "4 вместе \u00b7 75% \u00b7 1 против \u00b7 2 недавно")
        self.assertEqual(present.profile_counts({"m": 0, "mw": 0, "e": 3, "ew": 1, "local": 0}), "3 против \u00b7 33%")
        self.assertEqual(present.profile_counts({"m": 0, "e": 0, "local": 1}), "1 недавно")
        self.assertEqual(present.profile_counts({}), "")

    def test_profile_row(self) -> None:
        item = {"mid": "136057027", "hero": "Seven", "k": 3, "d": 1, "a": 5, "side": "vs", "win": 0, "yk": 4, "yd": 4, "ya": 5, "time": 1766000000, "mode": "Ranked"}
        row = present.profile_row(item)
        self.assertEqual(row["mid"], "136057027")
        self.assertEqual(row["url"], "https://deadlock-api.com/matches/136057027")
        self.assertEqual(row["left"], "Seven 3/1/5")
        self.assertEqual(row["side_text"], "против")
        self.assertEqual(row["result_text"], "Поражение")
        self.assertEqual(row["result_tone"], "bad")
        self.assertEqual(row["detail"], f"#136057027 \u00b7 Ranked \u00b7 {present.fmt_time(1766000000)} \u00b7 Вы 4/4/5")

    def test_profile_row_with_unknown_fields(self) -> None:
        row = present.profile_row({"mid": "5", "win": -1, "side": "with", "k": -1})
        self.assertEqual(row["left"], "Матч")
        self.assertEqual(row["side_text"], "вместе")
        self.assertEqual(row["result_text"], "")
        self.assertEqual(row["result_tone"], "neutral")
        self.assertEqual(row["detail"], "#5")


if __name__ == "__main__":
    unittest.main()
