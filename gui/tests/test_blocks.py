"""Synthetic fixtures, no installed game or captured player data required."""
import gzip
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from nautsexport import BlockError, analyze_replay, finders, parse_block, parse_continuous
from nautsexport.highlights import _indexed_block, highlight_timeline, native_index, search_replay
from nautsexport.scoreboard import base_result, scoreboard


def fixture(version, players=False):
    # Empty sections except for a single type-11 kill, unaligned in the bitstream.
    values = []
    def put(value, bits):
        values.append((value, bits))
    put(27 if version == 317 else 32, 16)
    if version != 317:
        put(1234, 30 if version == 412 else 64)
        put(0, 48)
    put(0, 20 + 3 + 6)
    put(2 if players else 0, 16)
    if players:
        for life, slot, name in ((5, 0, b"One\0Vampire\0"), (7, 2, b"Two\0Hunter\0")):
            put(0, 18)
            if version != 317:
                put(0, (30 if version == 412 else 64) + 1)
            put(1 + ((life + 1) << 1) + (slot << 9), 14)  # persistent ID
            put(0, 1)
            put(1, 4)
            put(511 << 9, 51)
            put(int.from_bytes(name, "little"), 8 * len(name))
            put(0, 2 + 6)
            put(1 + (life << 1) + (slot << 9), 14)
            put(0, 2 + 47)  # absent position, angle, ten state tracks
            for count, hp in ((3, 1000), (7, 120)):
                put(1, 1)
                put(1, count)
                put(0, 9)
                put(hp, 13)
            put(0, 1 + 3 + 7 + 10 + 7 + 2 + (4 if version == 317 else 6))
    put(0, 6 + 3 + 5 + 6 + 10 + 10 + 4 + 8 + 4 + 8 + 4)
    put(1, 5)
    put(73, 9)  # 1.5 s
    put(11, 6)
    put(1, 3)
    put(0, 1)
    for life, slot in ((5, 0), (7, 2)):
        put(1, 1)
        put(life, 8)
        put(slot, 5)
    put(0, 5)
    put(4868 if version == 317 else 5771, 14)
    put(0, 10)
    data = pos = 0
    for v, n in values:
        data |= v << pos
        pos += n
    return data.to_bytes((pos + 7) // 8, "little")


def sample(version=423):
    b = parse_block(fixture(version), version)
    b.update(start=30, end=40, file="test.b")
    def life(name, cls, entity):
        return dict(name=name, cls=cls, id=entity, t0=0, t1=10.5, team=entity[2] // 2,
                    hp=[[0, 100]], maxhp=[[0, 1000]], anim=[], fx=[], ev=[], position=[],
                    btn=[[], [], [], []])
    source, target = [5, 1, 0], [7, 1, 2]
    a, v = life("One", "Vampire", source), life("Two", "Hunter", target)
    a["ev"] = [[1.49, 42, 0, 3, source, [6, 1, 2]], [1.71, 108, 0, 3, source, target]]
    v["ev"] = [[1.5, 108, 0, 1, target, target]]
    v["t1"] = 1.5
    b["recs"] = [a, v]
    return dict(replay="Replay_test", replay_id="123", version=version, blocks=[b])


class BinaryTests(unittest.TestCase):
    def test_winner_requires_both_base_samples(self):
        def base(team, hp):
            return dict(team=team, values=[[0, 12000], [7, hp]])
        self.assertEqual(base_result([base(0, 0), base(1, 200)])[0], 1)
        self.assertEqual(base_result([base(0, 200), base(1, 0)])[0], 0)
        for uncertain in ([base(1, 0)], [base(0, 0), base(1, 0)], [base(0, 200), base(1, 300)]):
            self.assertIsNone(base_result(uncertain)[0])

    def test_reconnect_respawn_and_last_counters(self):
        player = SimpleNamespace(name="Guest", class_name="Hunter", team=0, bot=False, local=False)
        def block(life, kills, damage):
            entry = [123, 0, 0]
            rec = dict(entry_id=entry, name="Guest", cls="Hunter", team=0, id=[life, 1, 0])
            counters = dict(id=entry, tracks=[[], [], [], [[0, kills]], [[0, 2]]],
                            fields=[[[0, damage]], [], [], []])
            return dict(recs=[rec], continuous=dict(entries=[counters]))
        data = dict(blocks=[block(1, 2, 500), block(2, 5, 800)])
        rep = SimpleNamespace(players=[player, player])
        (row,), complete = scoreboard(rep, data, [])
        self.assertTrue(complete)
        self.assertEqual((row["kills"], row["deaths"], row["kd"], row["damage"]), (5, 2, 2.5, 800))
        self.assertNotIn("healing", row)
        del data["blocks"][1]["continuous"]
        (row,), complete = scoreboard(rep, data, [])
        self.assertFalse(complete)
        self.assertTrue(row["feed_only"])

    @unittest.skipUnless(native_index(), "build exporter/replay_index.dll to test the native index")
    def test_exact_search_without_counters(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "1_30_40.b"
            for version in (317, 412, 423):
                with self.subTest(version=version):
                    data = fixture(version, players=True)
                    path.write_bytes(data)
                    rep = SimpleNamespace(folder=path.parent, version=version, replay_id="123",
                                          name="Replay_test", players=[])
                    result = search_replay(rep)
                    with patch("nautsexport.highlights.native_index", return_value=None):
                        self.assertEqual(result, search_replay(rep))
                    self.assertEqual(result[0]["ability"], "evil_eye")
                    self.assertEqual(result[0]["player_hp"], 120)
                    for bad in (data[:10], data[:-1], data + b"\0"):
                        with self.assertRaises(BlockError):
                            _indexed_block(bad, version, native_index())

    def test_highlights_compare_counter_across_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for t in (0, 10, 20, 30):
                main = folder / f"1_{t}_{t+10}.b"
                main.write_bytes(b"unreadable main block")
                if t != 30:
                    main.with_suffix(".c").write_bytes(b"companion")
            def sample_counter(value):
                return dict(entries=[dict(id=[5, 1, 0], tracks=[[], [], [], [[1.5, value]], []])])
            with patch("nautsexport.highlights.parse_continuous", side_effect=map(sample_counter, (1, 1, 3))):
                first, third, missing = highlight_timeline(folder)
            self.assertEqual(first["hints"][0]["time"], 1.5)
            self.assertEqual(third["hints"][0]["time"], 21.5)
            self.assertEqual(third["hints"][0]["change"], 2)
            self.assertIn("continuous_error", missing)

    def test_moment_cache_reuse_and_invalidation(self):
        from analysis.closecall import closecall
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            rep = SimpleNamespace(folder=folder, name="Replay_test", version=423, replay_id="123", players=[])
            args = SimpleNamespace(data_dir=folder, force=False, cmd="analyze", jobs=1)
            def run():
                return next(closecall._results([rep], args))[2]
            main = folder / "1_30_40.b"
            main.write_bytes(fixture(423, players=True))
            expected = run()
            self.assertEqual(expected[0][0]["killer"], "One")
            with patch.object(closecall, "search_replay", side_effect=AssertionError), \
                    patch.object(closecall, "record", side_effect=AssertionError):
                self.assertEqual(run(), expected)
            main.with_suffix(".c").write_bytes(b"\x20\0\0\0")
            main.write_bytes(fixture(423))
            self.assertEqual(run(), ([], 1))
            main.write_bytes(b"bad")
            self.assertIsInstance(run(), BlockError)

    def test_formats_and_id_widths(self):
        for version in (317, 412, 414, 423):
            with self.subTest(version=version):
                b = parse_block(fixture(version), version)
                self.assertEqual(b["events"][0]["source"], [5, 1, 0])
                self.assertEqual(b["events"][0]["target"], [7, 1, 2])
                self.assertEqual(b["events"][0]["time"], 1.5)
                self.assertEqual(b["events"][0]["key"], 4868 if version == 317 else 5771)

    def test_bad_blocks(self):
        data = fixture(423)
        for bad in (b"", b"\x01\0", data[:-1], data + b"\0"):
            with self.assertRaises(BlockError):
                parse_block(bad, 423)
        self.assertEqual(parse_continuous(b"\x20\0\0\0")["entries"], [])
        with self.assertRaises(BlockError):
            parse_continuous(b"\x20\0\x01\0")

    def test_recorded_skill_without_chat_or_animation(self):
        m, = analyze_replay(sample())
        self.assertEqual((m["killer"], m["victim"], m["ability"]), ("One", "Two", "evil_eye"))
        self.assertEqual(m["time"], 31.5)
        self.assertEqual(m["final_hit_damage"], 108)
        self.assertEqual(m["damage_number_time"], 31.71)
        self.assertEqual(m["overkill"], 8)
        self.assertTrue({"skillshot_kill", "ability_kill", "just_enough", "low_hp_player"} <= set(m["kinds"]))
        self.assertFalse(analyze_replay(sample(), "Two"))
        self.assertEqual(analyze_replay(sample(317))[0]["ability_mapping"], "inferred_317")

    def test_unknown_wrong_class_and_basic_attack(self):
        data = sample()
        event = data["blocks"][0]["events"][0]
        for icon, expected in ((0, None), (5648, None), (5769, "attack"), (5783, "rage")):
            event["key"] = icon
            m, = analyze_replay(data)
            self.assertEqual(m["ability"], expected)
            self.assertNotIn("skillshot_kill", m["kinds"])

    def test_clip_carries_killer_and_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "moments.json"
            p.write_text(json.dumps(analyze_replay(sample())), encoding="utf-8")
            clip, = finders.closecall_clips(p, tmp, kinds=["skillshot_kill"])
            self.assertEqual((clip.start, clip.player, clip.meta["ability_id"]), (25.5, "One", 5771))
            compressed = p.with_suffix(".json.gz")
            compressed.write_bytes(gzip.compress(p.read_bytes()))
            with patch("nautsexport.replays.read_replay", side_effect=AssertionError):
                self.assertEqual([clip], finders.closecall_clips(compressed, tmp, kinds=["skillshot_kill"]))
