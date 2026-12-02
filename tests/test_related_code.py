"""B6: related-code pack in every hunt task (fake git, temp repos)."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from radarhound import config as config_mod
from radarhound import related as related_mod
from radarhound.gitutil import GitError


def _cfg(**overrides):
    cfg = config_mod.default_config()
    if "related_code" not in overrides:
        cfg.related_code = True
    for key, value in overrides.items():
        setattr(cfg, key, value)
    return cfg


def _make_git(args):
    raise AssertionError("unexpected git call: %r" % (args,))


def _fake_git_factory(files, diffs, greps, fail_grep=False):
    def _git(args):
        if not args:
            raise GitError("empty args")
        if args[0] == "diff":
            path = args[-1]
            if path in diffs:
                return diffs[path]
            return ""
        if args[0] == "show":
            spec = args[1] if len(args) > 1 else ""
            path = spec.split(":", 1)[1] if ":" in spec else spec
            if path in files:
                return "\n".join(files[path])
            raise GitError("git show %s failed (exit 128): absent" % spec,
                           stderr="absent")
        if args[0] == "grep":
            if fail_grep:
                raise GitError("git grep failed (exit 2): boom",
                               stderr="boom")
            if "-P" in args or "-e" in args:
                if "-P" in args:
                    import re as _re2
                    _pidx = list(args).index("-P")
                    _pat = args[_pidx + 1] if _pidx + 1 < len(args) else ""
                    _pre = "(?<![A-Za-z0-9_])(?:"
                    _suf = ")(?![A-Za-z0-9_])"
                    if _pat.startswith(_pre) and _pat.endswith(_suf):
                        _mid = _pat[len(_pre):-len(_suf)] if _suf else _pat[len(_pre):]
                        _parts = _mid.split("|") if _mid else []
                        names = [_re2.sub(r"\\(.)", r"\1", _p)
                                 for _p in _parts]
                    else:
                        names = []
                else:
                    names = [args[idx + 1] for idx, token in enumerate(args)
                             if token == "-e" and idx + 1 < len(args)]
                if "-h" in args and "-o" in args:
                    import re as _re2
                    out = []
                    for name in names:
                        if name in greps:
                            for line in str(greps[name]).splitlines():
                                if not line:
                                    continue
                                parts = line.split(":", 2)
                                text = parts[2] if len(parts) >= 3 else line
                                pat = _re2.compile(
                                    r"(?<![A-Za-z0-9_])" +
                                    _re2.escape(name) +
                                    r"(?![A-Za-z0-9_])")
                                for _m in pat.finditer(text):
                                    out.append(name)
                    if out:
                        return "\n".join(out) + "\n"
                    raise GitError("git grep batched failed (exit 1): ",
                                   stderr="")
                seen = set()
                out_lines = []
                literals = [tok[len(":(literal)"):]
                            for tok in args
                            if isinstance(tok, str) and
                            tok.startswith(":(literal)")]
                for name in names:
                    if name in greps:
                        for line in str(greps[name]).splitlines():
                            if line and line not in seen:
                                if literals:
                                    p = line.split(":", 1)[0]
                                    if p not in literals:
                                        continue
                                seen.add(line)
                                out_lines.append(line)
                if out_lines:
                    return "\n".join(out_lines) + "\n"
                raise GitError("git grep batched failed (exit 1): ",
                               stderr="")
            symbol = args[4] if len(args) > 4 else ""
            if symbol in greps:
                return greps[symbol]
            raise GitError("git grep %s failed (exit 1): " % symbol,
                           stderr="")
        raise GitError("unknown git call: %r" % (args,))
    return _git


def _p_names(call):
    import re as _re3
    idx = list(call).index("-P")
    pat = call[idx + 1]
    pre = "(?<![A-Za-z0-9_])(?:"
    suf = ")(?![A-Za-z0-9_])"
    assert pat.startswith(pre), pat
    assert pat.endswith(suf), pat
    mid = pat[len(pre):-len(suf)] if suf else pat[len(pre):]
    parts = mid.split("|") if mid else []
    return ([_re3.sub(r"\\(.)", r"\1", part) for part in parts],
            pat)


def _kt_function(total=40, name="doWork"):
    lines = []
    lines.append("fun %s(): Int {" % name)
    for idx in range(2, total):
        lines.append("    val x%d = %d" % (idx, idx))
    lines.append("}")
    assert len(lines) == total
    return lines


HEAD = "H" * 40
BASE = "R" * 40


class EnclosingTest(unittest.TestCase):
    def test_kotlin_40_line_fun_covered(self):
        lines = _kt_function(40, "doWork")
        files = {"A.kt": lines}
        diff = "@@ -5,3 +10,3 @@\n+new1\n+new2\n+new3\n"
        git = _fake_git_factory(files, {"A.kt": diff}, {})
        pack = related_mod.build_pack(None, HEAD, BASE, ["A.kt"],
                                      _cfg(), git=git)
        r1 = [item for item in pack.items if item.rule == "R1"]
        self.assertTrue(r1)
        covered = any(item.start <= 1 and item.end >= 40 for item in r1)
        self.assertTrue(covered, pack.text)

    def test_long_function_head_15_plus_window(self):
        lines = _kt_function(300, "bigFun")
        files = {"B.kt": lines}
        diff = "@@ -1,1 +150,2 @@\n+change1\n+change2\n"
        git = _fake_git_factory(files, {"B.kt": diff}, {})
        pack = related_mod.build_pack(None, HEAD, BASE, ["B.kt"],
                                      _cfg(), git=git)
        text = pack.text
        self.assertIn("1: fun bigFun", text)
        self.assertIn("15: ", text)
        self.assertIn("150: ", text)
        # Middle of the function is cut away.
        self.assertNotIn("100: ", text)
        r1 = [item for item in pack.items if item.rule == "R1"]
        self.assertTrue(any(item.start == 1 and item.end == 15
                            for item in r1), pack.text)
        self.assertTrue(any(item.start == 138 and item.end == 163
                            for item in r1), pack.text)

    def test_expression_bodied_fun(self):
        lines = ["fun answer(): Int = 42",
                 "fun other() {",
                 "    println(1)",
                 "}"]
        files = {"C.kt": lines}
        diff = "@@ -1,1 +1,1 @@\n+changed\n"
        git = _fake_git_factory(files, {"C.kt": diff}, {})
        pack = related_mod.build_pack(None, HEAD, BASE, ["C.kt"],
                                      _cfg(), git=git)
        r1 = [item for item in pack.items if item.rule == "R1"]
        self.assertTrue(r1)
        # Expression body ends before the next fun (indent rule).
        self.assertTrue(any(item.start == 1 and item.end == 1
                            for item in r1), pack.text)
        diff3 = "@@ -1,1 +3,1 @@\n+changed\n"
        git3 = _fake_git_factory(files, {"C.kt": diff3}, {})
        pack3 = related_mod.build_pack(None, HEAD, BASE, ["C.kt"],
                                       _cfg(), git=git3)
        r1b = [item for item in pack3.items if item.rule == "R1"]
        self.assertTrue(any(item.start == 2 and item.end == 4
                            for item in r1b), pack3.text)

    def test_braces_inside_string_do_not_end(self):
        lines = ["fun tricky() {",
                 '    val s = "{"',
                 "    val t = 1",
                 "    changedLine()",
                 "}"]
        files = {"D.kt": lines}
        diff = "@@ -1,1 +4,1 @@\n+changed\n"
        git = _fake_git_factory(files, {"D.kt": diff}, {})
        pack = related_mod.build_pack(None, HEAD, BASE, ["D.kt"],
                                      _cfg(), git=git)
        r1 = [item for item in pack.items if item.rule == "R1"]
        self.assertTrue(any(item.start == 1 and item.end == 5
                            for item in r1), pack.text)

    def test_unknown_extension_window(self):
        lines = ["line %d" % idx for idx in range(1, 101)]
        files = {"E.zzz": lines}
        diff = "@@ -1,1 +50,1 @@\n+changed\n"
        git = _fake_git_factory(files, {"E.zzz": diff}, {})
        pack = related_mod.build_pack(None, HEAD, BASE, ["E.zzz"],
                                      _cfg(), git=git)
        r1 = [item for item in pack.items if item.rule == "R1"]
        self.assertTrue(r1)
        item = r1[0]
        self.assertEqual((item.start, item.end), (20, 80))


class DefUseTest(unittest.TestCase):
    def test_assignment_outside_r1_cut_is_included(self):
        lines = ["fun work() {"]
        for idx in range(2, 201):
            if idx == 50:
                lines.append("    val record = if (x) { 1 } else { 2 }")
            else:
                lines.append("    val v%d = %d" % (idx, idx))
        lines.append("}")
        self.assertEqual(len(lines), 201)
        files = {"F.kt": lines}
        diff = "@@ -1,1 +150,1 @@\n+use(record)\n"
        git = _fake_git_factory(files, {"F.kt": diff}, {})
        pack = related_mod.build_pack(None, HEAD, BASE, ["F.kt"],
                                      _cfg(), git=git)
        r2 = [item for item in pack.items if item.rule == "R2"]
        self.assertTrue(any(item.symbol == "record" and
                            item.start == 50 for item in r2),
                        pack.text)
        self.assertIn("50: ", pack.text)


class CalleeTest(unittest.TestCase):
    def test_callee_body_in_pack(self):
        caller = ["fun caller() {",
                  "    computeTotals(1)",
                  "}"]
        callee = ["fun computeTotals(x: Int): Int {",
                  "    return x * 2",
                  "}"]
        files = {"Caller.kt": caller, "Totals.kt": callee}
        diff = "@@ -1,1 +2,1 @@\n+    computeTotals(1)\n"
        greps = {"computeTotals": "Totals.kt:1:fun computeTotals(x: Int): Int {\n"}
        git = _fake_git_factory(files, {"Caller.kt": diff}, greps)
        pack = related_mod.build_pack(None, HEAD, BASE, ["Caller.kt"],
                                      _cfg(), git=git)
        r3 = [item for item in pack.items if item.rule == "R3"]
        self.assertTrue(any(item.symbol == "computeTotals" and
                            item.path == "Totals.kt" for item in r3),
                        pack.text)
        self.assertIn("Totals.kt", pack.text)


class CallerTest(unittest.TestCase):
    def test_two_callers_found(self):
        fn = ["fun target() {",
              "    doIt()",
              "}"]
        c1 = ["line1", "line2", "line3", "line4", "line5", "line6",
              "line7", "call target() here", "line9", "line10",
              "line11", "line12", "line13", "line14"]
        c2 = ["a", "b", "c", "d", "e", "f", "g", "h",
              "use target() now", "j", "k", "l", "m", "n", "o"]
        files = {"T.kt": fn, "C1.kt": c1, "C2.kt": c2}
        diff = "@@ -1,1 +2,1 @@\n+    doIt()\n"
        greps = {"target": (
            "T.kt:1:fun target() {\n"
            "C1.kt:8:call target() here\n"
            "C2.kt:9:use target() now\n")}
        git = _fake_git_factory(files, {"T.kt": diff}, greps)
        pack = related_mod.build_pack(None, HEAD, BASE, ["T.kt"],
                                      _cfg(), git=git)
        r4 = [item for item in pack.items if item.rule == "R4"]
        paths = sorted(item.path for item in r4)
        self.assertIn("C1.kt", paths)
        self.assertIn("C2.kt", paths)
        # +-6 lines around each call site.
        c1_item = [item for item in r4 if item.path == "C1.kt"][0]
        self.assertEqual((c1_item.start, c1_item.end), (2, 14))


class FieldTest(unittest.TestCase):
    def test_field_other_site_in_pack(self):
        changed = ["fun update(copy: Holder) {",
                   "    copy(lockOwner = x)",
                   "}"]
        other = ["line1", "line2", "line3", "line4", "line5", "line6",
                 "line7", "if (row.lockOwner != me) {", "line9",
                 "line10", "line11", "line12", "line13", "line14"]
        files = {"U.kt": changed, "V.kt": other}
        diff = "@@ -1,1 +2,1 @@\n+    copy(lockOwner = x)\n"
        greps = {"lockOwner": (
            "U.kt:2:    copy(lockOwner = x)\n"
            "V.kt:8:if (row.lockOwner != me) {\n")}
        git = _fake_git_factory(files, {"U.kt": diff}, greps)
        pack = related_mod.build_pack(None, HEAD, BASE, ["U.kt"],
                                      _cfg(), git=git)
        r5 = [item for item in pack.items if item.rule == "R5"]
        self.assertTrue(any(item.path == "V.kt" and
                            item.symbol == "lockOwner" for item in r5),
                        pack.text)


class RankingBudgetTest(unittest.TestCase):
    def test_generic_symbol_skipped(self):
        caller = ["fun caller() {",
                  "    genericCall(1)",
                  "    specificCall(2)",
                  "}"]
        bodies = ["fun genericCall(x: Int) {",
                  "    x",
                  "}",
                  "fun specificCall(x: Int) {",
                  "    x",
                  "}"]
        files = {"G.kt": caller, "H.kt": bodies}
        diff = "@@ -1,1 +2,2 @@\n+    genericCall(1)\n+    specificCall(2)\n"
        many = "".join("H.kt:%d:genericCall\n" % idx for idx in range(1, 101))
        greps = {"genericCall": many,
                 "specificCall": "H.kt:4:fun specificCall(x: Int) {\n"}
        git = _fake_git_factory(files, {"G.kt": diff}, greps)
        pack = related_mod.build_pack(None, HEAD, BASE, ["G.kt"],
                                      _cfg(), git=git)
        symbols = pack.stats.get("symbols") or []
        self.assertNotIn("R3:genericCall", symbols)
        self.assertIn("R3:specificCall", symbols)

    def test_small_budget_drops_low_priority_first(self):
        caller = ["fun caller() {",
                  "    computeTotals(1)",
                  "}"]
        callee = ["fun computeTotals(x: Int): Int {",
                  "    return x * 2",
                  "}"]
        files = {"Caller.kt": caller, "Totals.kt": callee}
        diff = "@@ -1,1 +2,1 @@\n+    computeTotals(1)\n"
        greps = {"computeTotals": "Totals.kt:1:fun computeTotals(x: Int): Int {\n"}
        git = _fake_git_factory(files, {"Caller.kt": diff}, greps)
        full = related_mod.build_pack(None, HEAD, BASE, ["Caller.kt"],
                                      _cfg(), git=git)
        self.assertGreater(len(full.items), 1)
        small = related_mod.build_pack(None, HEAD, BASE, ["Caller.kt"],
                                       _cfg(related_max_chars=120), git=git)
        self.assertGreater(small.stats.get("dropped", 0), 0)
        rules = [item.rule for item in small.items]
        self.assertIn("R1", rules)
        self.assertLessEqual(small.stats.get("chars", 0), 30000)
        self.assertLess(len(small.items), len(full.items))

    def test_deterministic_output(self):
        caller = ["fun caller() {",
                  "    computeTotals(1)",
                  "}"]
        callee = ["fun computeTotals(x: Int): Int {",
                  "    return x * 2",
                  "}"]
        files = {"Caller.kt": caller, "Totals.kt": callee}
        diff = "@@ -1,1 +2,1 @@\n+    computeTotals(1)\n"
        greps = {"computeTotals": "Totals.kt:1:fun computeTotals(x: Int): Int {\n"}
        first = related_mod.build_pack(
            None, HEAD, BASE, ["Caller.kt"], _cfg(),
            git=_fake_git_factory(files, {"Caller.kt": diff}, greps))
        second = related_mod.build_pack(
            None, HEAD, BASE, ["Caller.kt"], _cfg(),
            git=_fake_git_factory(files, {"Caller.kt": diff}, greps))
        self.assertEqual(first.text, second.text)
        self.assertEqual(
            [(item.rule, item.path, item.start, item.end, item.symbol)
             for item in first.items],
            [(item.rule, item.path, item.start, item.end, item.symbol)
             for item in second.items])


class MultiLineSignatureTest(unittest.TestCase):
    def _merge_file(self):
        lines = ["private suspend fun merge(",
                 "    a: String,",
                 "    b: Int,",
                 "): Boolean {"]
        for idx in range(5, 35):
            lines.append("    val v%d = %d" % (idx, idx))
        lines.append("}")
        self.assertEqual(len(lines), 35)
        return lines

    def test_r1_covers_whole_multiline_function(self):
        lines = self._merge_file()
        files = {"M.kt": lines}
        diff = "@@ -1,1 +10,1 @@\n+changed\n"
        git = _fake_git_factory(files, {"M.kt": diff}, {})
        pack = related_mod.build_pack(None, HEAD, BASE, ["M.kt"],
                                      _cfg(), git=git)
        r1 = [item for item in pack.items if item.rule == "R1"]
        self.assertTrue(any(item.start == 1 and item.end == 35
                            for item in r1), pack.text)

    def test_r3_callee_body_is_whole_function(self):
        caller = ["fun caller() {",
                  "    merge(1, 2)",
                  "}"]
        callee = self._merge_file()
        files = {"Caller.kt": caller, "M.kt": callee}
        diff = "@@ -1,1 +2,1 @@\n+    merge(1, 2)\n"
        greps = {"merge": "M.kt:1:private suspend fun merge(\n"}
        git = _fake_git_factory(files, {"Caller.kt": diff}, greps)
        pack = related_mod.build_pack(None, HEAD, BASE, ["Caller.kt"],
                                      _cfg(), git=git)
        r3 = [item for item in pack.items
              if item.rule == "R3" and item.symbol == "merge"]
        self.assertTrue(any(item.path == "M.kt" and item.start == 1
                            and item.end == 35 for item in r3),
                        pack.text)


class MultiLineExpressionTest(unittest.TestCase):
    def test_multiline_expression_ends_before_next_fun(self):
        lines = ["fun f(",
                 "    a: Int,",
                 "): Int =",
                 "    a + 1",
                 "fun next() {",
                 "}"]
        files = {"F.kt": lines}
        diff = "@@ -1,1 +4,1 @@\n+changed\n"
        git = _fake_git_factory(files, {"F.kt": diff}, {})
        pack = related_mod.build_pack(None, HEAD, BASE, ["F.kt"],
                                      _cfg(), git=git)
        r1 = [item for item in pack.items if item.rule == "R1"]
        self.assertTrue(any(item.start == 1 and item.end == 4
                            for item in r1), pack.text)


class NestedFunTest(unittest.TestCase):
    def test_change_in_outer_ignores_local_one_liner(self):
        lines = ["fun outer() {"]
        for idx in range(2, 20):
            lines.append("    val a%d = %d" % (idx, idx))
        lines.append("    fun inner(s: String) = s.trim()")
        for idx in range(21, 60):
            lines.append("    val b%d = %d" % (idx, idx))
        lines.append("}")
        self.assertEqual(len(lines), 60)
        files = {"N.kt": lines}
        diff = "@@ -1,1 +40,1 @@\n+changed\n"
        git = _fake_git_factory(files, {"N.kt": diff}, {})
        pack = related_mod.build_pack(None, HEAD, BASE, ["N.kt"],
                                      _cfg(), git=git)
        r1 = [item for item in pack.items if item.rule == "R1"]
        self.assertTrue(any(item.start == 1 and item.end == 60
                            and item.symbol == "outer" for item in r1),
                        pack.text)


class LongWalkTest(unittest.TestCase):
    def test_function_800_lines_up_and_r2(self):
        lines = ["fun bigLong() {"]
        for idx in range(2, 1000):
            if idx == 701:
                lines.append("    val record = load()")
            elif idx == 801:
                lines.append("    use(record)")
            else:
                lines.append("    val v%d = %d" % (idx, idx))
        lines.append("}")
        self.assertEqual(len(lines), 1000)
        files = {"W.kt": lines}
        diff = "@@ -1,1 +801,1 @@\n+    use(record)\n"
        git = _fake_git_factory(files, {"W.kt": diff}, {})
        pack = related_mod.build_pack(None, HEAD, BASE, ["W.kt"],
                                      _cfg(), git=git)
        r1 = [item for item in pack.items if item.rule == "R1"]
        self.assertTrue(any(item.symbol == "bigLong" for item in r1),
                        pack.text)
        self.assertTrue(any(item.start == 1 and item.end == 15
                            for item in r1), pack.text)
        self.assertTrue(any(item.start == 789 and item.end == 813
                            for item in r1), pack.text)
        r2 = [item for item in pack.items
              if item.rule == "R2" and item.symbol == "record"]
        self.assertTrue(any(item.start == 701 for item in r2),
                        pack.text)


def _starvation_fixture():
    main = ["fun mainWork() {"]
    for idx in range(1, 21):
        main.append("    callee%02d(1)" % idx)
    main.append("    copy(myField = 1)")
    main.append("}")
    other = []
    for idx in range(1, 21):
        other.append("fun callee%02d(x: Int) {" % idx)
        other.append("    x")
        other.append("}")
    call_a = (["line%d" % i for i in range(1, 8)]
              + ["call mainWork() here"]
              + ["line%d" % i for i in range(9, 15)])
    call_b = (["a%d" % i for i in range(1, 9)]
              + ["use mainWork() now"]
              + ["b%d" % i for i in range(10, 16)])
    f1 = (["l%d" % i for i in range(1, 8)]
          + ["if (row.myField != me) {"]
          + ["l%d" % i for i in range(9, 15)])
    f2 = (["m%d" % i for i in range(1, 8)]
          + ["other.myField = 2"]
          + ["m%d" % i for i in range(9, 15)])
    f3 = (["n%d" % i for i in range(1, 5)]
          + ["x = row.myField"]
          + ["n%d" % i for i in range(6, 12)])
    files = {"Main.kt": main, "Other.kt": other,
             "CallerA.kt": call_a, "CallerB.kt": call_b,
             "F1.kt": f1, "F2.kt": f2, "F3.kt": f3}
    added = "".join("+    callee%02d(1)\n" % i for i in range(1, 21))
    added += "+    copy(myField = 1)\n"
    diff = "@@ -1,1 +2,21 @@\n%s" % added
    greps = {}
    for idx in range(1, 21):
        name = "callee%02d" % idx
        greps[name] = "Other.kt:%d:fun %s(x: Int) {\n" % (
            (idx - 1) * 3 + 1, name)
    greps["mainWork"] = ("Main.kt:1:fun mainWork() {\n"
                         "CallerA.kt:8:call mainWork() here\n"
                         "CallerB.kt:9:use mainWork() now\n")
    greps["myField"] = ("Main.kt:22:    copy(myField = 1)\n"
                        "F1.kt:8:if (row.myField != me) {\n"
                        "F2.kt:8:other.myField = 2\n"
                        "F3.kt:5:x = row.myField\n")
    return files, {"Main.kt": diff}, greps


class StarvationTest(unittest.TestCase):
    def test_r3_r4_r5_all_present_round_robin(self):
        files, diffs, greps = _starvation_fixture()
        git = _fake_git_factory(files, diffs, greps)
        pack = related_mod.build_pack(None, HEAD, BASE, ["Main.kt"],
                                      _cfg(), git=git)
        rules = set(item.rule for item in pack.items)
        self.assertIn("R3", rules, pack.text)
        self.assertIn("R4", rules, pack.text)
        self.assertIn("R5", rules, pack.text)
        symbols = pack.stats.get("symbols") or []
        self.assertGreaterEqual(len(symbols), 3)
        self.assertTrue(symbols[0].startswith("R3:"), symbols)
        self.assertTrue(symbols[1].startswith("R4:"), symbols)
        self.assertTrue(symbols[2].startswith("R5:"), symbols)


class GenericFieldTest(unittest.TestCase):
    def _own_file(self):
        lines = ["fun holder() {"]
        for idx in range(2, 40):
            if idx == 10:
                lines.append("    copy(genField = 1)")
            else:
                lines.append("    val v%d = %d" % (idx, idx))
        lines.append("}")
        self.assertEqual(len(lines), 40)
        return lines

    def _second_file(self):
        lines = ["fun second() {"]
        for idx in range(2, 40):
            if idx == 14:
                lines.append("    x = row.genField")
            elif idx == 32:
                lines.append("    copy(genField = 2)")
            else:
                lines.append("    val w%d = %d" % (idx, idx))
        lines.append("}")
        self.assertEqual(len(lines), 40)
        return lines

    def test_over_hits_keeps_local(self):
        own = self._own_file()
        second = self._second_file()
        big = ["    other.genField" for _ in range(100)]
        files = {"Own.kt": own, "Second.kt": second,
                 "Big.kt": big}
        diff = "@@ -1,1 +10,1 @@\n+    copy(genField = 1)\n"
        other_hits = "".join(
            "Big.kt:%d:    other.genField\n" % (i + 1)
            for i in range(100))
        greps = {"genField": (
            "Own.kt:10:    copy(genField = 1)\n"
            "Second.kt:14:    x = row.genField\n"
            "Second.kt:32:    copy(genField = 2)\n" + other_hits)}
        git = _fake_git_factory(files, {"Own.kt": diff}, greps)
        pack = related_mod.build_pack(
            None, HEAD, BASE, ["Own.kt", "Second.kt"],
            _cfg(), git=git)
        r5 = [item for item in pack.items
              if item.rule == "R5" and item.symbol == "genField"]
        self.assertEqual(len(r5), 2, pack.text)
        self.assertTrue(any(s <= 14 <= e for s, e in
                            [(i.start, i.end) for i in r5]),
                        pack.text)
        self.assertTrue(any(s <= 32 <= e for s, e in
                            [(i.start, i.end) for i in r5]),
                        pack.text)

    def test_over_hits_no_local_skipped(self):
        own = self._own_file()
        second = self._second_file()
        big = ["    other.genField" for _ in range(100)]
        files = {"Own.kt": own, "Second.kt": second,
                 "Big.kt": big}
        diff = "@@ -1,1 +10,1 @@\n+    copy(genField = 1)\n"
        other_hits = "".join(
            "Big.kt:%d:    other.genField\n" % (i + 1)
            for i in range(100))
        greps = {"genField": (
            "Own.kt:10:    copy(genField = 1)\n" + other_hits)}
        git = _fake_git_factory(files, {"Own.kt": diff}, greps)
        pack = related_mod.build_pack(
            None, HEAD, BASE, ["Own.kt", "Second.kt"],
            _cfg(), git=git)
        r5 = [item for item in pack.items
              if item.rule == "R5" and item.symbol == "genField"]
        self.assertEqual(r5, [])

    def test_small_field_no_local_keeps_other(self):
        own = ["fun holder() {",
               "    copy(tinyField = 9)",
               "}"]
        o1 = (["p%d" % i for i in range(1, 8)]
              + ["y = row.tinyField"]
              + ["p%d" % i for i in range(9, 15)])
        o2 = (["q%d" % i for i in range(1, 8)]
              + ["z = row.tinyField"]
              + ["q%d" % i for i in range(9, 15)])
        o3 = (["r%d" % i for i in range(1, 8)]
              + ["w = row.tinyField"]
              + ["r%d" % i for i in range(9, 15)])
        files = {"Own.kt": own, "O1.kt": o1,
                 "O2.kt": o2, "O3.kt": o3}
        diff = "@@ -1,1 +2,1 @@\n+    copy(tinyField = 9)\n"
        greps = {"tinyField": (
            "Own.kt:2:    copy(tinyField = 9)\n"
            "O1.kt:8:y = row.tinyField\n"
            "O2.kt:8:z = row.tinyField\n"
            "O3.kt:8:w = row.tinyField\n")}
        git = _fake_git_factory(files, {"Own.kt": diff}, greps)
        pack = related_mod.build_pack(None, HEAD, BASE, ["Own.kt"],
                                      _cfg(), git=git)
        r5 = [item for item in pack.items
              if item.rule == "R5" and item.symbol == "tinyField"]
        self.assertEqual(len(r5), 3, pack.text)


class PrefixFix1Test(unittest.TestCase):
    def test_prefix_has_tools_and_related(self):
        from radarhound.passes import hunt as hunt_mod
        prefix = hunt_mod.load_prefix()
        self.assertIn("use your tools", prefix)
        self.assertIn("A related-code section", prefix)


class DeterminismFix1Test(unittest.TestCase):
    def test_starvation_plus_r1_r2_deterministic(self):
        files, diffs, greps = _starvation_fixture()
        det_main = ["fun mainWork() {",
                    "    val detRec = load()"]
        for idx in range(1, 21):
            det_main.append("    callee%02d(1)" % idx)
        det_main.append("    use(detRec)")
        det_main.append("    copy(myField = 1)")
        det_main.append("}")
        files = dict(files)
        files["Main.kt"] = det_main
        added = "".join("+    callee%02d(1)\n" % i
                        for i in range(1, 21))
        added += "+    use(detRec)\n+    copy(myField = 1)\n"
        diffs = {"Main.kt": "@@ -1,1 +3,22 @@\n%s" % added}
        first = related_mod.build_pack(
            None, HEAD, BASE, ["Main.kt"], _cfg(),
            git=_fake_git_factory(files, diffs, greps))
        second = related_mod.build_pack(
            None, HEAD, BASE, ["Main.kt"], _cfg(),
            git=_fake_git_factory(files, diffs, greps))
        self.assertEqual(first.text, second.text)
        self.assertEqual(
            [(item.rule, item.path, item.start, item.end, item.symbol)
             for item in first.items],
            [(item.rule, item.path, item.start, item.end, item.symbol)
             for item in second.items])
        self.assertEqual(first.stats, second.stats)


class GitFailureTest(unittest.TestCase):
    def test_grep_failure_gives_r1_only(self):
        lines = _kt_function(40, "doWork")
        files = {"A.kt": lines}
        diff = "@@ -5,3 +10,3 @@\n+new1\n+new2\n+new3\n"
        git = _fake_git_factory(files, {"A.kt": diff}, {},
                                fail_grep=True)
        pack = related_mod.build_pack(None, HEAD, BASE, ["A.kt"],
                                      _cfg(), git=git)
        self.assertTrue(pack.items)
        self.assertTrue(all(item.rule == "R1" for item in pack.items),
                        [(item.rule, item.symbol) for item in pack.items])
        self.assertTrue(pack.stats.get("errors"))

    def test_empty_head_gives_no_head(self):
        pack = related_mod.build_pack(None, "", BASE, ["A.kt"],
                                      _cfg(), git=_make_git)
        self.assertEqual(pack.text, "")
        self.assertEqual(pack.items, [])
        self.assertEqual(pack.stats, {"errors": ["no head"],
                                      "grep_calls": 0})

    def test_missing_file_skipped_without_error(self):
        files = {}
        diffs = {"Gone.kt": "@@ -1,1 +1,1 @@\n+changed\n"}
        git = _fake_git_factory(files, diffs, {})
        pack = related_mod.build_pack(None, HEAD, BASE, ["Gone.kt"],
                                      _cfg(), git=git)
        self.assertEqual(pack.text, "")
        self.assertEqual(pack.stats.get("errors"), [])


def _git(repo, *args):
    proc = subprocess.run(
        ["git", *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if proc.returncode != 0:
        raise AssertionError("git %s failed: %s" % (" ".join(args),
                                                    proc.stderr))
    return proc.stdout


def _make_repo_with_code():
    repo = Path(tempfile.mkdtemp(prefix="rh-test-b6-")).resolve()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "RH Test")
    _git(repo, "config", "user.email", "rh-test@example.com")
    (repo / "base.txt").write_text("base\n", encoding="utf-8")
    _git(repo, "add", "base.txt")
    _git(repo, "commit", "-m", "base")
    base = _git(repo, "rev-parse", "HEAD").strip()
    code = "\n".join([
        "fun doWork(): Int {",
        "    val a = 1",
        "    val b = 2",
        "    return a + b",
        "}",
        ""])
    (repo / "Work.kt").write_text(code, encoding="utf-8")
    _git(repo, "add", "Work.kt")
    _git(repo, "commit", "-m", "add work")
    head = _git(repo, "rev-parse", "HEAD").strip()
    return repo, base, head


class HuntTaskTest(unittest.TestCase):
    def test_code_chunk_task_has_related_after_diff(self):
        from radarhound.passes import hunt as hunt_mod
        from radarhound.scope import ChangedFile
        scope_files = [ChangedFile(path="a.py", added=2, deleted=0,
                                   status="M")]
        diff = "@@ -1,0 +1,2 @@\n+line1\n+line2\n"
        related = "### a.py\n1-2 (R1 foo)\n1: line1\n"
        task = hunt_mod.build_task(["a.py"], diff, scope_files,
                                   related_text=related)
        self.assertIn("## Related code", task)
        self.assertLess(task.index("line2"), task.index("## Related code"))
        self.assertLess(task.index("## Related code"),
                        task.index("## Output contract"))
        self.assertIn("Code the changed lines depend on", task)

    def test_doc_chunk_has_no_related(self):
        from radarhound.passes import hunt as hunt_mod
        from radarhound.scope import ChangedFile
        scope_files = [ChangedFile(path="docs/x.md", added=2, deleted=0,
                                   status="M")]
        task = hunt_mod.build_task(["docs/x.md"], "diff", scope_files,
                                   is_doc=True, related_text="")
        self.assertNotIn("## Related code", task)

    def test_related_code_false_absent(self):
        from radarhound.passes import hunt as hunt_mod
        from radarhound.scope import ChangedFile
        scope_files = [ChangedFile(path="a.py", added=1, deleted=0,
                                   status="M")]
        task = hunt_mod.build_task(["a.py"], "diff", scope_files,
                                   related_text="")
        self.assertNotIn("## Related code", task)

    def test_run_hunt_root_none_absent(self):
        from radarhound import budget as budget_mod
        from radarhound.chunking import Chunk
        from radarhound.engines.fake import FakeEngine
        from radarhound.passes import hunt as hunt_mod
        from radarhound.scope import ChangedFile, Scope
        engine = FakeEngine(responses={"*": '{"done": true}'})
        scope = Scope(base_sha="b" * 40, head_sha="h" * 40,
                      range_from="b" * 40,
                      files=[ChangedFile(path="a.py", added=1,
                                         deleted=0, status="M")])
        cfg = _cfg()
        chunks = [Chunk(files=["a.py"], diff_lines=1)]
        budget = budget_mod.Budget(40, 30)
        tmp = Path(tempfile.mkdtemp(prefix="rh-test-b6-hunt-")).resolve()
        self.addCleanup(shutil.rmtree, str(tmp), True)
        findings, records = hunt_mod.run_hunt(
            chunks, {"a.py": "diff"}, scope, engine, "fake", cfg,
            tmp, budget, tmp / "calls.jsonl", "r1", root=None)
        self.assertEqual(chunks[0].related, {})
        self.assertTrue(engine.calls)
        self.assertNotIn("## Related code", engine.calls[0]["task"])

    def test_run_hunt_code_chunk_gets_pack(self):
        from radarhound import budget as budget_mod
        from radarhound.chunking import Chunk
        from radarhound.engines.fake import FakeEngine
        from radarhound.passes import hunt as hunt_mod
        from radarhound.scope import Scope, ChangedFile
        repo, base, head = _make_repo_with_code()
        self.addCleanup(shutil.rmtree, str(repo), True)
        diff_text = _git(repo, "diff", "%s..%s" % (base, head),
                         "--", "Work.kt")
        scope = Scope(base_sha=base, head_sha=head, range_from=base,
                      files=[ChangedFile(path="Work.kt", added=5,
                                         deleted=0, status="M")])
        cfg = _cfg(related_code=True)
        chunks = [Chunk(files=["Work.kt"], diff_lines=5)]
        engine = FakeEngine(responses={"*": '{"done": true}'})
        budget = budget_mod.Budget(40, 30)
        calls_file = repo / ".radarhound-calls.jsonl"
        hunt_mod.run_hunt(chunks, {"Work.kt": diff_text}, scope,
                          engine, "fake", cfg, repo, budget,
                          calls_file, "r1", root=repo)
        self.assertGreater(chunks[0].related.get("items", 0), 0)
        self.assertTrue(engine.calls)
        self.assertIn("## Related code", engine.calls[0]["task"])

    def test_run_hunt_related_code_false_leaves_empty(self):
        from radarhound import budget as budget_mod
        from radarhound.chunking import Chunk
        from radarhound.engines.fake import FakeEngine
        from radarhound.passes import hunt as hunt_mod
        from radarhound.scope import Scope, ChangedFile
        repo, base, head = _make_repo_with_code()
        self.addCleanup(shutil.rmtree, str(repo), True)
        diff_text = _git(repo, "diff", "%s..%s" % (base, head),
                         "--", "Work.kt")
        scope = Scope(base_sha=base, head_sha=head, range_from=base,
                      files=[ChangedFile(path="Work.kt", added=5,
                                         deleted=0, status="M")])
        cfg = _cfg(related_code=False)
        chunks = [Chunk(files=["Work.kt"], diff_lines=5)]
        engine = FakeEngine(responses={"*": '{"done": true}'})
        budget = budget_mod.Budget(40, 30)
        calls_file = repo / ".radarhound-calls2.jsonl"
        hunt_mod.run_hunt(chunks, {"Work.kt": diff_text}, scope,
                          engine, "fake", cfg, repo, budget,
                          calls_file, "r1", root=repo)
        self.assertEqual(chunks[0].related, {})
        self.assertNotIn("## Related code", engine.calls[0]["task"])

    def test_run_hunt_doc_chunk_gets_no_pack(self):
        from radarhound import budget as budget_mod
        from radarhound import doctype as doctype_mod
        from radarhound.chunking import Chunk
        from radarhound.engines.fake import FakeEngine
        from radarhound.passes import hunt as hunt_mod
        from radarhound.scope import Scope, ChangedFile
        repo, base, head = _make_repo_with_code()
        self.addCleanup(shutil.rmtree, str(repo), True)
        (repo / "docs").mkdir(exist_ok=True)
        (repo / "docs" / "x.md").write_text("# doc\n", encoding="utf-8")
        scope = Scope(base_sha=base, head_sha=head, range_from=base,
                      files=[ChangedFile(path="docs/x.md", added=1,
                                         deleted=0, status="M")])
        cfg = _cfg()
        chunks = [Chunk(files=["docs/x.md"], diff_lines=1)]
        engine = FakeEngine(responses={"*": '{"done": true}'})
        budget = budget_mod.Budget(40, 30)
        verdicts = {"docs/x.md": doctype_mod.Verdict(
            kind="decision", score=3, signals=["req"], by="model",
            why="decision")}
        hunt_mod.run_hunt(chunks, {"docs/x.md": "diff"}, scope,
                          engine, "fake", cfg, repo, budget,
                          repo / "calls-doc.jsonl", "r1",
                          doc_verdicts=verdicts, root=repo)
        self.assertEqual(chunks[0].related, {})
        self.assertNotIn("## Related code", engine.calls[0]["task"])

    def test_prefix_updated(self):
        from radarhound.passes import hunt as hunt_mod
        prefix = hunt_mod.load_prefix()
        self.assertIn("A related-code section lists what search found",
                      prefix)
        self.assertNotIn("should open the callers and definitions",
                         prefix)
        self.assertIn("prefer lines from the related-code section",
                      prefix)


class ReviewJsonTest(unittest.TestCase):
    def test_chunk_entries_carry_related(self):
        from radarhound import output as output_mod
        from radarhound.chunking import Chunk
        from radarhound.router import Decision
        from radarhound.scope import ChangedFile, Scope
        scope = Scope(base_sha="b" * 40, head_sha="h" * 40,
                      range_from="b" * 40,
                      files=[ChangedFile(path="a.py", added=5,
                                         deleted=0, status="M"),
                             ChangedFile(path="docs/x.md", added=5,
                                         deleted=0, status="M")])
        decision = Decision(review=True, depth="deep", reason="review")
        code_chunk = Chunk(files=["a.py"], diff_lines=5)
        code_chunk.related = {"items": 2, "chars": 100, "files": 1,
                              "dropped": 0, "by_rule": {"R1": 2},
                              "symbols": [], "errors": []}
        doc_chunk = Chunk(files=["docs/x.md"], diff_lines=5)
        doc_chunk.related = {}
        payload = output_mod.build_payload(
            "r1", scope, decision, [code_chunk, doc_chunk], [], [], [],
            [], [], None, {"hunt": "m", "verify": "o"}, 1.0)
        self.assertGreater(payload["chunks"][0]["related"]["items"], 0)
        self.assertEqual(payload["chunks"][1]["related"], {})
        text = output_mod.render_markdown(payload, [code_chunk, doc_chunk],
                                          scope)
        self.assertIn("related:", text)

    def test_hunt_records_carry_task_chars(self):
        from radarhound import budget as budget_mod
        from radarhound.chunking import Chunk
        from radarhound.engines.fake import FakeEngine
        from radarhound.passes import hunt as hunt_mod
        from radarhound.scope import ChangedFile, Scope
        engine = FakeEngine(responses={"*": '{"done": true}'})
        scope = Scope(base_sha="b" * 40, head_sha="h" * 40,
                      range_from="b" * 40,
                      files=[ChangedFile(path="a.py", added=1,
                                         deleted=0, status="M")])
        cfg = _cfg()
        chunks = [Chunk(files=["a.py"], diff_lines=1)]
        budget = budget_mod.Budget(40, 30)
        tmp = Path(tempfile.mkdtemp(prefix="rh-test-b6-rec-")).resolve()
        self.addCleanup(shutil.rmtree, str(tmp), True)
        _findings, records = hunt_mod.run_hunt(
            chunks, {"a.py": "diff"}, scope, engine, "fake", cfg,
            tmp, budget, tmp / "calls.jsonl", "r1", root=None)
        self.assertEqual(records[0]["pass"], "hunt")
        self.assertEqual(records[0]["task_chars"],
                         len(engine.calls[0]["task"]))


class EvalMeasureTest(unittest.TestCase):
    def test_outside_diff_cite_pct(self):
        from radarhound import eval as eval_mod
        kept = [{"evidence": ["Other.kt:12 reads x", "Changed.kt:40",
                              "the caller never checks"]}]
        refuted = [{"finding": {"evidence": ["a\\b\\Other2.kt#L5"]},
                    "reason": "no"}]
        value = eval_mod.outside_diff_cite_pct(kept, refuted, ["Changed.kt"])
        self.assertEqual(value, 66.7)

    def test_outside_zero_cites(self):
        from radarhound import eval as eval_mod
        self.assertEqual(eval_mod.outside_diff_cite_pct([], [], ["a.py"]),
                         0.0)

    def test_hunt_sums(self):
        from radarhound import eval as eval_mod
        calls = [{"pass": "hunt", "task_chars": 100, "seconds": 30.0},
                 {"pass": "hunt", "task_chars": 200, "seconds": 90.0},
                 {"pass": "verify", "task_chars": 999, "seconds": 999.0},
                 {"engine": "x"}]
        self.assertEqual(eval_mod.hunt_task_chars(calls), 300)
        self.assertEqual(eval_mod.hunt_minutes(calls), 2.0)


class ConfigB6Test(unittest.TestCase):
    def test_defaults(self):
        cfg = config_mod.default_config()
        self.assertFalse(cfg.related_code)
        self.assertEqual(cfg.related_max_chars, 60000)
        self.assertEqual(cfg.related_fun_cap, 160)
        self.assertEqual(cfg.related_fun_full, 60)
        self.assertEqual(cfg.related_fun_ctx, 12)
        self.assertEqual(cfg.related_window, 30)
        self.assertEqual(cfg.related_symbols, 14)
        self.assertEqual(cfg.related_hits_per_symbol, 6)
        self.assertEqual(cfg.related_max_hits, 60)

    def test_template_has_keys_with_comments(self):
        import tomllib
        text = config_mod.DEFAULT_TOML
        data = tomllib.loads(text)
        for key in ("related_code", "related_max_chars", "related_fun_cap",
                    "related_fun_full", "related_fun_ctx",
                    "related_window", "related_symbols",
                    "related_hits_per_symbol", "related_max_hits"):
            self.assertIn(key, data, key)
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("["):
                continue
            name = stripped.split("=")[0].strip()
            if name in ("related_code", "related_max_chars",
                        "related_fun_cap", "related_fun_full",
                        "related_fun_ctx", "related_window",
                        "related_symbols", "related_hits_per_symbol",
                        "related_max_hits"):
                self.assertIn("#", stripped, name)


def _long_pad(idx):
    return "    val pad%03d = %05dXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX" % (
        idx, idx)


def _shares_files():
    files = {}
    diffs = {}
    for tag in ("A", "B", "C"):
        lines = ["fun bigWork%s() {" % tag]
        for idx in range(2, 200):
            if idx == 30:
                lines.append("    val rec%s = load()" % tag)
            else:
                lines.append(_long_pad(idx))
        lines.append("}")
        assert len(lines) == 200
        files["Share%s.kt" % tag] = lines
        rec = "rec%s" % tag
        diff = ("@@ -1,1 +50,1 @@\n+    use(%s)\n"
                "@@ -1,1 +150,2 @@\n+    myCallee()\n"
                "+    copy(myField = 1)\n" % rec)
        diffs["Share%s.kt" % tag] = diff
    callee = ["fun myCallee() {",
              "    x",
              "}"]
    caller_a = (["c%d" % i for i in range(1, 8)]
                + ["call bigWorkA() here"]
                + ["c%d" % i for i in range(9, 15)])
    caller_b = (["d%d" % i for i in range(1, 8)]
                + ["call bigWorkB() here"]
                + ["d%d" % i for i in range(9, 15)])
    caller_c = (["e%d" % i for i in range(1, 8)]
                + ["call bigWorkC() here"]
                + ["e%d" % i for i in range(9, 15)])
    field_other = (["f%d" % i for i in range(1, 8)]
                   + ["if (row.myField != me) {"]
                   + ["f%d" % i for i in range(9, 15)])
    files["Callee.kt"] = callee
    files["CallerA.kt"] = caller_a
    files["CallerB.kt"] = caller_b
    files["CallerC.kt"] = caller_c
    files["FieldOther.kt"] = field_other
    greps = {
        "myCallee": "Callee.kt:1:fun myCallee() {\n",
        "bigWorkA": ("ShareA.kt:1:fun bigWorkA() {\n"
                     "CallerA.kt:8:call bigWorkA() here\n"),
        "bigWorkB": ("ShareB.kt:1:fun bigWorkB() {\n"
                     "CallerB.kt:8:call bigWorkB() here\n"),
        "bigWorkC": ("ShareC.kt:1:fun bigWorkC() {\n"
                     "CallerC.kt:8:call bigWorkC() here\n"),
        "myField": ("ShareA.kt:151:    copy(myField = 1)\n"
                    "FieldOther.kt:8:if (row.myField != me) {\n"),
    }
    chunk = ["ShareA.kt", "ShareB.kt", "ShareC.kt"]
    return files, diffs, greps, chunk


class SharesFix2Test(unittest.TestCase):
    def test_shares_give_every_rule_and_file(self):
        files, diffs, greps, chunk = _shares_files()
        cfg = _cfg(related_max_chars=3500)
        git = _fake_git_factory(files, diffs, greps)
        pack = related_mod.build_pack(None, HEAD, BASE, chunk, cfg,
                                      git=git)
        rules = set(item.rule for item in pack.items)
        for rule in ("R1", "R2", "R3", "R4", "R5"):
            self.assertIn(rule, rules, pack.text)
        r1_files = set(item.path for item in pack.items
                       if item.rule == "R1")
        for path in chunk:
            self.assertIn(path, r1_files, pack.text)
        by_share = pack.stats.get("by_share") or {}
        self.assertIn("R1", by_share)
        share = by_share["R1"][1]
        self.assertEqual(share, 3500 * 30 // 100)
        others = sum(by_share[r][0] for r in ("R2", "R3", "R4", "R5")
                     if r in by_share)
        leftover = 3500 - others - share
        self.assertLessEqual(by_share["R1"][0], share + leftover)
        self.assertLessEqual(pack.stats.get("chars", 0), 3500)

    def test_only_r1_uses_whole_budget(self):
        files = {}
        diffs = {}
        chunk = []
        for tag in ("A", "B", "C"):
            lines = ["fun only%s() {" % tag]
            for idx in range(2, 40):
                lines.append("    val v%d = %d" % (idx, idx))
            lines.append("}")
            path = "Only%s.kt" % tag
            files[path] = lines
            chunk.append(path)
            diffs[path] = "@@ -1,1 +10,1 @@\n+x\n"
        cfg = _cfg(related_max_chars=1000)
        git = _fake_git_factory(files, diffs, {})
        pack = related_mod.build_pack(None, HEAD, BASE, chunk, cfg,
                                      git=git)
        by_share = pack.stats.get("by_share") or {}
        share = by_share.get("R1", [0, 0])[1]
        self.assertGreater(pack.stats.get("chars", 0), share)
        self.assertLessEqual(pack.stats.get("chars", 0), 1000)


class R1TrimFix2Test(unittest.TestCase):
    def _fun(self, total, name="bigTrim"):
        lines = ["fun %s() {" % name]
        for idx in range(2, total):
            lines.append("    val v%d = %d" % (idx, idx))
        lines.append("}")
        self.assertEqual(len(lines), total)
        return lines

    def test_long_function_windows(self):
        lines = self._fun(200)
        files = {"T.kt": lines}
        diff = ("@@ -1,1 +50,1 @@\n+changed\n"
                "@@ -1,1 +150,1 @@\n+changed\n")
        git = _fake_git_factory(files, {"T.kt": diff}, {})
        pack = related_mod.build_pack(None, HEAD, BASE, ["T.kt"],
                                      _cfg(), git=git)
        r1 = [(item.start, item.end) for item in pack.items
              if item.rule == "R1"]
        self.assertIn((1, 15), r1, pack.text)
        self.assertIn((38, 62), r1, pack.text)
        self.assertIn((138, 162), r1, pack.text)
        for start, end in r1:
            self.assertFalse(start <= 100 <= end,
                             (start, end, pack.text))

    def test_short_function_whole(self):
        lines = self._fun(50, "smallTrim")
        files = {"S.kt": lines}
        diff = "@@ -1,1 +25,1 @@\n+changed\n"
        git = _fake_git_factory(files, {"S.kt": diff}, {})
        pack = related_mod.build_pack(None, HEAD, BASE, ["S.kt"],
                                      _cfg(), git=git)
        r1 = [item for item in pack.items if item.rule == "R1"]
        self.assertTrue(any(item.start == 1 and item.end == 50
                            for item in r1), pack.text)


class R5LocalsFix2Test(unittest.TestCase):
    def test_locals_not_fields(self):
        changed = ["fun holder() {",
                   "    val existing = load()",
                   "    existing.total = 3",
                   "}"]
        other = (["o%d" % i for i in range(1, 8)]
                 + ["if (row.total != me) {"]
                 + ["o%d" % i for i in range(9, 15)])
        other2 = (["p%d" % i for i in range(1, 8)]
                  + ["if (row.existing != me) {"]
                  + ["p%d" % i for i in range(9, 15)])
        files = {"Own.kt": changed, "Other.kt": other,
                 "Other2.kt": other2}
        diff = ("@@ -1,1 +2,2 @@\n"
                "+    val existing = load()\n"
                "+    existing.total = 3\n")
        greps = {"total": ("Own.kt:3:    existing.total = 3\n"
                           "Other.kt:8:if (row.total != me) {\n"),
                 "existing": ("Own.kt:2:    val existing = load()\n"
                              "Other2.kt:8:if (row.existing != me) {\n")}
        git = _fake_git_factory(files, {"Own.kt": diff}, greps)
        pack = related_mod.build_pack(None, HEAD, BASE, ["Own.kt"],
                                      _cfg(), git=git)
        symbols = pack.stats.get("symbols") or []
        self.assertIn("R5:total", symbols, pack.text)
        self.assertNotIn("R5:existing", symbols, pack.text)


class R5NamedFix2Test(unittest.TestCase):
    def test_named_argument_forms(self):
        changed = ["fun holder() {",
                   "    copy(lockOwner = x)",
                   "}"]
        other = (["o%d" % i for i in range(1, 8)]
                 + ["if (row.lockOwner != me) {"]
                 + ["o%d" % i for i in range(9, 15)])
        files = {"Own.kt": changed, "Other.kt": other}
        diff = "@@ -1,1 +2,1 @@\n+    copy(lockOwner = x)\n"
        greps = {"lockOwner": ("Own.kt:2:    copy(lockOwner = x)\n"
                               "Other.kt:8:if (row.lockOwner != me) {\n")}
        git = _fake_git_factory(files, {"Own.kt": diff}, greps)
        pack = related_mod.build_pack(None, HEAD, BASE, ["Own.kt"],
                                      _cfg(), git=git)
        symbols = pack.stats.get("symbols") or []
        self.assertIn("R5:lockOwner", symbols, pack.text)

    def test_trailing_comma_form(self):
        changed = ["fun holder() {",
                   "    lockOwner = x,",
                   "}"]
        other = (["o%d" % i for i in range(1, 8)]
                 + ["if (row.lockOwner != me) {"]
                 + ["o%d" % i for i in range(9, 15)])
        files = {"Own.kt": changed, "Other.kt": other}
        diff = "@@ -1,1 +2,1 @@\n+    lockOwner = x,\n"
        greps = {"lockOwner": ("Own.kt:2:    lockOwner = x,\n"
                               "Other.kt:8:if (row.lockOwner != me) {\n")}
        git = _fake_git_factory(files, {"Own.kt": diff}, greps)
        pack = related_mod.build_pack(None, HEAD, BASE, ["Own.kt"],
                                      _cfg(), git=git)
        symbols = pack.stats.get("symbols") or []
        self.assertIn("R5:lockOwner", symbols, pack.text)

    def test_bare_statement_not_field(self):
        changed = ["fun holder() {",
                   "    count = 0",
                   "}"]
        other = (["o%d" % i for i in range(1, 8)]
                 + ["if (row.count != me) {"]
                 + ["o%d" % i for i in range(9, 15)])
        files = {"Own.kt": changed, "Other.kt": other}
        diff = "@@ -1,1 +2,1 @@\n+    count = 0\n"
        greps = {"count": ("Own.kt:2:    count = 0\n"
                           "Other.kt:8:if (row.count != me) {\n")}
        git = _fake_git_factory(files, {"Own.kt": diff}, greps)
        pack = related_mod.build_pack(None, HEAD, BASE, ["Own.kt"],
                                      _cfg(), git=git)
        symbols = pack.stats.get("symbols") or []
        self.assertNotIn("R5:count", symbols, pack.text)


class R5QuotedFix2Test(unittest.TestCase):
    def test_quoted_fields(self):
        changed = ["fun holder() {",
                   '    "lockOwnerTerminalUuid", "shiftUuid",',
                   "}"]
        other = (["o%d" % i for i in range(1, 8)]
                 + ["val lockOwner = item.lockOwnerTerminalUuid"]
                 + ["o%d" % i for i in range(9, 15)])
        files = {"Own.kt": changed, "Other.kt": other}
        diff = ("@@ -1,1 +2,1 @@\n"
                '+    "lockOwnerTerminalUuid", "shiftUuid",\n')
        greps = {
            "lockOwnerTerminalUuid": (
                'Own.kt:2:    "lockOwnerTerminalUuid", "shiftUuid",\n'
                "Other.kt:8:val lockOwner = item.lockOwnerTerminalUuid\n"),
            "shiftUuid": (
                'Own.kt:2:    "lockOwnerTerminalUuid", "shiftUuid",\n'
                "Other.kt:9:val y = item.shiftUuid\n"),
            "hello": 'Own.kt:2:    "hello"\n',
        }
        files["Other.kt"] = (["o%d" % i for i in range(1, 8)]
                             + ["val lockOwner = item.lockOwnerTerminalUuid"]
                             + ["val y = item.shiftUuid"]
                             + ["o%d" % i for i in range(9, 16)])
        git = _fake_git_factory(files, {"Own.kt": diff}, greps)
        pack = related_mod.build_pack(None, HEAD, BASE, ["Own.kt"],
                                      _cfg(), git=git)
        symbols = pack.stats.get("symbols") or []
        self.assertIn("R5:lockOwnerTerminalUuid", symbols, pack.text)
        self.assertIn("R5:shiftUuid", symbols, pack.text)
        r5 = [item for item in pack.items if item.rule == "R5"]
        self.assertTrue(any(item.symbol == "lockOwnerTerminalUuid"
                            and item.path == "Other.kt" for item in r5),
                        pack.text)

    def test_prose_strings_not_fields(self):
        changed = ["fun holder() {",
                   '    "hello"',
                   '    "Some text"',
                   "}"]
        files = {"Own.kt": changed}
        diff = ("@@ -1,1 +2,2 @@\n"
                '+    "hello"\n'
                '+    "Some text"\n')
        git = _fake_git_factory(files, {"Own.kt": diff},
                                {"hello": "", "Some text": ""})
        pack = related_mod.build_pack(None, HEAD, BASE, ["Own.kt"],
                                      _cfg(), git=git)
        symbols = pack.stats.get("symbols") or []
        self.assertNotIn("R5:hello", symbols, pack.text)
        self.assertFalse(any(sym == "R5:Some text" for sym in symbols),
                         symbols)


class StopListFix2Test(unittest.TestCase):
    def test_is_not_blank_stopped(self):
        caller = ["fun caller() {",
                  "    isNotBlank(x)",
                  "}"]
        callee = ["fun isNotBlank(x: String): Boolean {",
                  "    x",
                  "}"]
        files = {"Caller.kt": caller, "Callee.kt": callee}
        diff = "@@ -1,1 +2,1 @@\n+    isNotBlank(x)\n"
        greps = {"isNotBlank":
                 "Callee.kt:1:fun isNotBlank(x: String): Boolean {\n"}
        git = _fake_git_factory(files, {"Caller.kt": diff}, greps)
        pack = related_mod.build_pack(None, HEAD, BASE, ["Caller.kt"],
                                      _cfg(), git=git)
        symbols = pack.stats.get("symbols") or []
        self.assertNotIn("R3:isNotBlank", symbols, pack.text)


class DeterminismFix2Test(unittest.TestCase):
    def test_shares_fixture_deterministic(self):
        files, diffs, greps, chunk = _shares_files()
        cfg = _cfg(related_max_chars=3500)
        first = related_mod.build_pack(
            None, HEAD, BASE, chunk, cfg,
            git=_fake_git_factory(files, diffs, greps))
        second = related_mod.build_pack(
            None, HEAD, BASE, chunk, cfg,
            git=_fake_git_factory(files, diffs, greps))
        self.assertEqual(first.text, second.text)
        self.assertEqual(
            [(item.rule, item.path, item.start, item.end, item.symbol)
             for item in first.items],
            [(item.rule, item.path, item.start, item.end, item.symbol)
             for item in second.items])
        self.assertEqual(first.stats, second.stats)


class KotlinWindowFix3Test(unittest.TestCase):
    def test_kotlin_class_window_whole(self):
        lines = ["class Foo {"]
        for idx in range(2, 100):
            lines.append("    val v%d = %d" % (idx, idx))
        lines.append("}")
        self.assertEqual(len(lines), 100)
        files = {"K.kt": lines}
        diff = "@@ -1,1 +50,1 @@\n+changed\n"
        git = _fake_git_factory(files, {"K.kt": diff}, {})
        pack = related_mod.build_pack(None, HEAD, BASE, ["K.kt"],
                                      _cfg(), git=git)
        r1 = [item for item in pack.items if item.rule == "R1"]
        self.assertTrue(r1, pack.text)
        self.assertTrue(any(item.start == 20 and item.end == 80
                            for item in r1), pack.text)


class ConfigFix3Test(unittest.TestCase):
    def test_default_60000(self):
        cfg = config_mod.default_config()
        self.assertEqual(cfg.related_max_chars, 60000)

    def test_template_says_60000(self):
        import tomllib
        data = tomllib.loads(config_mod.DEFAULT_TOML)
        self.assertEqual(data.get("related_max_chars"), 60000)


def _fix3_files():
    main = ["fun mainWork() {",
            "    callee01(1)",
            "    callee02(1)",
            "    callee03(1)",
            "    callee04(1)",
            "    helperWork(1)",
            "    copy(fieldA = 1)",
            "    copy(fieldB = 2)",
            "    copy(fieldC = 3)",
            "}",
            "fun helperWork(x: Int) {",
            "    x",
            "}"]
    callee01 = ["fun callee01(x: Int) {", "    x", "}"]
    callee02 = ["fun callee02(x: Int) {", "    x", "}"]
    callee03 = ["fun callee03(x: Int) {", "    x", "}"]
    callee04 = ["fun callee04(x: Int) {", "    x", "}"]
    helper_def = ["fun helperWork(x: Int) {", "    x", "}"]
    caller_main = (["c%d" % i for i in range(1, 8)]
                   + ["call mainWork() here"]
                   + ["c%d" % i for i in range(9, 15)])
    caller_helper = (["d%d" % i for i in range(1, 8)]
                     + ["call helperWork() here"]
                     + ["d%d" % i for i in range(9, 15)])
    shared = (["s%d" % i for i in range(1, 8)]
              + ["x = row.fieldA + row.fieldB"]
              + ["s%d" % i for i in range(9, 15)])
    unique_b = (["u%d" % i for i in range(1, 8)]
                + ["b = row.fieldB"]
                + ["u%d" % i for i in range(9, 15)])
    other_c = (["o%d" % i for i in range(1, 8)]
               + ["y = row.fieldC"]
               + ["o%d" % i for i in range(9, 15)])
    files = {"Main.kt": main, "Callee01.kt": callee01,
             "Callee02.kt": callee02, "Callee03.kt": callee03,
             "Callee04.kt": callee04, "HelperDef.kt": helper_def,
             "CallerMain.kt": caller_main,
             "CallerHelper.kt": caller_helper,
             "Shared.kt": shared, "UniqueB.kt": unique_b,
             "OtherC.kt": other_c}
    diff = ("@@ -1,1 +2,8 @@\n"
            "+    callee01(1)\n+    callee02(1)\n"
            "+    callee03(1)\n+    callee04(1)\n"
            "+    helperWork(1)\n+    copy(fieldA = 1)\n"
            "+    copy(fieldB = 2)\n+    copy(fieldC = 3)\n"
            "@@ -1,1 +12,1 @@\n+    x\n")
    diffs = {"Main.kt": diff}
    shared_line = "Shared.kt:8:x = row.fieldA + row.fieldB\n"
    greps = {
        "callee01": "Callee01.kt:1:fun callee01(x: Int) {\n",
        "callee02": "Callee02.kt:1:fun callee02(x: Int) {\n",
        "callee03": "Callee03.kt:1:fun callee03(x: Int) {\n",
        "callee04": "Callee04.kt:1:fun callee04(x: Int) {\n",
        "helperWork": ("HelperDef.kt:1:fun helperWork(x: Int) {\n"
                       "Main.kt:6:    helperWork(1)\n"
                       "CallerHelper.kt:8:call helperWork() here\n"),
        "mainWork": ("Main.kt:1:fun mainWork() {\n"
                     "CallerMain.kt:8:call mainWork() here\n"),
        "fieldA": ("Main.kt:7:    copy(fieldA = 1)\n" + shared_line),
        "fieldB": ("Main.kt:8:    copy(fieldB = 2)\n" + shared_line
                   + "UniqueB.kt:8:b = row.fieldB\n"),
        "fieldC": ("Main.kt:9:    copy(fieldC = 3)\n"
                   "OtherC.kt:8:y = row.fieldC\n"),
    }
    return files, diffs, greps


class BatchedGrepFix3Test(unittest.TestCase):
    def test_single_call_nine_names_shared_line(self):
        files, diffs, greps = _fix3_files()
        calls = []
        base = _fake_git_factory(files, diffs, greps)

        def _git(args):
            if args and args[0] == "grep":
                calls.append(list(args))
            return base(args)

        pack = related_mod.build_pack(None, HEAD, BASE, ["Main.kt"],
                                      _cfg(), git=_git)
        # 1 count-pass call (9 names) + 1 hit-pass call (9 names).
        self.assertEqual(pack.stats.get("grep_calls"), 2, calls)
        self.assertEqual(len(calls), 2, calls)
        count_calls = [c for c in calls if "-h" in c and "-o" in c]
        hit_calls = [c for c in calls if "-n" in c]
        self.assertEqual(len(count_calls), 1, calls)
        self.assertEqual(len(hit_calls), 1, calls)
        for grp in (count_calls[0], hit_calls[0]):
            self.assertIn("-P", grp)
            self.assertNotIn("-F", grp)
            self.assertNotIn("-w", grp)
            self.assertNotIn("-e", grp)
            self.assertEqual(sum(1 for t in grp if t == "-P"), 1)
            p_names, _pat = _p_names(grp)
            self.assertEqual(len(p_names), 9, p_names)
            self.assertEqual(sorted(p_names), sorted(
                ["callee01", "callee02", "callee03", "callee04",
                 "helperWork", "mainWork", "fieldA", "fieldB",
                 "fieldC"]))
            self.assertEqual(p_names, ["helperWork", "callee01",
                                       "callee02", "callee03",
                                       "callee04", "mainWork",
                                       "fieldA", "fieldB", "fieldC"],
                             p_names)
        expected = [
            ("Callee01.kt", 1, 3, "R3"), ("Callee02.kt", 1, 3, "R3"),
            ("Callee03.kt", 1, 3, "R3"), ("Callee04.kt", 1, 3, "R3"),
            ("HelperDef.kt", 1, 3, "R3"),
            ("CallerMain.kt", 2, 14, "R4"),
            ("CallerHelper.kt", 2, 14, "R4"),
            ("Shared.kt", 2, 14, "R5"), ("UniqueB.kt", 2, 14, "R5"),
            ("OtherC.kt", 2, 14, "R5")]
        for path, start, end, rule in expected:
            found = [i for i in pack.items if i.path == path
                     and i.start == start and i.end == end
                     and i.rule == rule]
            self.assertTrue(found, (path, start, end, rule, pack.text))
        symbols = pack.stats.get("symbols") or []
        for sym in ("R3:callee01", "R3:helperWork", "R4:mainWork",
                    "R4:helperWork", "R5:fieldA", "R5:fieldB",
                    "R5:fieldC"):
            self.assertIn(sym, symbols, pack.text)

    def test_group_failure_gives_nothing_with_grep_error(self):
        files, diffs, greps = _fix3_files()

        def _git(args):
            if args and args[0] == "grep":
                raise GitError("git grep failed (exit 2): boom",
                               stderr="boom")
            return _fake_git_factory(files, diffs, greps)(args)

        pack = related_mod.build_pack(None, HEAD, BASE, ["Main.kt"],
                                      _cfg(), git=_git)
        r3 = [i for i in pack.items if i.rule == "R3"]
        r4 = [i for i in pack.items if i.rule == "R4"]
        r5 = [i for i in pack.items if i.rule == "R5"]
        self.assertEqual(r3, [])
        self.assertEqual(r4, [])
        self.assertEqual(r5, [])
        self.assertTrue(pack.items)
        errs = pack.stats.get("errors") or []
        self.assertTrue(any("grep:" in e and "boom" in e for e in errs),
                        errs)

    def test_450_names_three_calls(self):
        lines = ["line %d" % i for i in range(1, 101)]
        files = {"Many.zzz": lines}
        added = "".join("+    callee%03d(1)\n" % i for i in range(450))
        diffs = {"Many.zzz": "@@ -1,1 +2,450 @@\n" + added}
        calls = []

        def _git(args):
            if not args:
                raise GitError("empty args")
            if args[0] == "diff":
                return diffs.get(args[-1], "")
            if args[0] == "show":
                spec = args[1]
                path = spec.split(":", 1)[1]
                return "\n".join(files[path])
            if args[0] == "grep":
                calls.append(list(args))
                raise GitError("git grep many failed (exit 1): ",
                               stderr="")
            raise GitError("unknown git call: %r" % (args,))

        pack = related_mod.build_pack(None, HEAD, BASE, ["Many.zzz"],
                                      _cfg(), git=_git)
        # 3 count-pass calls (200, 200, 50) + 0 hit-pass calls.
        self.assertEqual(pack.stats.get("grep_calls"), 3, calls)
        self.assertEqual(len(calls), 3)
        count_calls = [c for c in calls if "-h" in c and "-o" in c]
        hit_calls = [c for c in calls if "-n" in c]
        self.assertEqual(len(count_calls), 3, calls)
        self.assertEqual(len(hit_calls), 0, calls)
        for grp in count_calls:
            self.assertIn("-P", grp)
            self.assertNotIn("-F", grp)
            self.assertNotIn("-w", grp)
            self.assertNotIn("-e", grp)
        counts = []
        for args in count_calls:
            p_names, _pat = _p_names(args)
            counts.append(len(p_names))
        self.assertEqual(counts, [200, 200, 50], counts)


class Fix4SplitTest(unittest.TestCase):
    def test_zero_five_hundred_split_and_pack(self):
        main = ["line %d" % i for i in range(1, 101)]
        other = ["line %d" % i for i in range(1, 101)]
        big = ["line %d" % i for i in range(1, 101)]
        files = {"Main.zzz": main, "Other.kt": other, "Big.kt": big}
        diffs = {"Main.zzz": ("@@ -1,1 +2,3 @@\n"
                              "+    copy(zeroF = 1)\n"
                              "+    copy(fiveF = 1)\n"
                              "+    copy(bigF = 1)\n")}
        five_lines = "".join(
            "Other.kt:%d:x = row.fiveF\n" % ln
            for ln in (10, 30, 50, 70, 90))
        big_local = ("Main.zzz:50:x = row.bigF\n"
                     "Main.zzz:80:x = row.bigF\n")
        big_rest = "".join(
            "Big.kt:%d:x = row.bigF\n" % ln for ln in range(1, 99))
        greps = {"fiveF": five_lines,
                 "bigF": big_local + big_rest}
        calls = []
        base = _fake_git_factory(files, diffs, greps)

        def _git(args):
            if args and args[0] == "grep":
                calls.append(list(args))
            return base(args)

        pack = related_mod.build_pack(None, HEAD, BASE, ["Main.zzz"],
                                      _cfg(), git=_git)
        # 1 count pass (3 names) + 1 full hit (fiveF) + 1 restricted (bigF).
        self.assertEqual(pack.stats.get("grep_calls"), 3, calls)
        self.assertEqual(len(calls), 3, calls)
        count_calls = [c for c in calls if "-h" in c and "-o" in c]
        hit_calls = [c for c in calls if "-n" in c]
        self.assertEqual(len(count_calls), 1, calls)
        self.assertEqual(len(hit_calls), 2, calls)
        for grp in count_calls + hit_calls:
            self.assertIn("-P", grp)
            self.assertNotIn("-F", grp)
            self.assertNotIn("-w", grp)
            self.assertNotIn("-e", grp)
        count_names, _pat = _p_names(count_calls[0])
        self.assertEqual(sorted(count_names), ["bigF", "fiveF", "zeroF"])
        full_hits = [c for c in hit_calls
                     if not any(isinstance(t, str) and
                                t.startswith(":(literal)")
                                for t in c)]
        rest_hits = [c for c in hit_calls
                     if any(isinstance(t, str) and
                            t.startswith(":(literal)") for t in c)]
        self.assertEqual(len(full_hits), 1, calls)
        self.assertEqual(len(rest_hits), 1, calls)
        full_names, _fp = _p_names(full_hits[0])
        rest_names, _rp = _p_names(rest_hits[0])
        self.assertEqual(full_names, ["fiveF"])
        self.assertEqual(rest_names, ["bigF"])
        all_hit_names = []
        for grp in hit_calls:
            hit_names, _hp = _p_names(grp)
            all_hit_names.extend(hit_names)
        self.assertNotIn("zeroF", all_hit_names, calls)
        r1 = [(i.path, i.start, i.end, i.rule) for i in pack.items
              if i.rule == "R1"]
        self.assertIn(("Main.zzz", 1, 34, "R1"), r1, pack.text)
        r5_five = sorted((i.path, i.start, i.end) for i in pack.items
                         if i.rule == "R5" and i.symbol == "fiveF")
        self.assertEqual(r5_five,
                         [("Other.kt", 4, 16), ("Other.kt", 24, 36),
                          ("Other.kt", 44, 56), ("Other.kt", 64, 76),
                          ("Other.kt", 84, 96)], pack.text)
        r5_big = sorted((i.path, i.start, i.end) for i in pack.items
                        if i.rule == "R5" and i.symbol == "bigF")
        self.assertEqual(r5_big,
                         [("Main.zzz", 44, 56), ("Main.zzz", 74, 86)],
                         pack.text)
        symbols = pack.stats.get("symbols") or []
        self.assertIn("R5:fiveF", symbols, pack.text)
        self.assertIn("R5:bigF", symbols, pack.text)
        self.assertFalse(any(s == "R5:zeroF" for s in symbols), symbols)


class Fix4LiteralTest(unittest.TestCase):
    def test_restricted_uses_literal_and_skips_absent(self):
        glob_path = "src/[id]/A.kt"
        files = {glob_path: ["line %d" % i for i in range(1, 101)],
                 "Big.kt": ["line %d" % i for i in range(1, 101)]}
        diffs = {glob_path: ("@@ -1,1 +10,1 @@\n"
                             "+    copy(bigG = 1)\n")}
        big_local = ("%s:60:x = row.bigG\n"
                     "%s:85:x = row.bigG\n" % (glob_path, glob_path))
        big_rest = "".join(
            "Big.kt:%d:x = row.bigG\n" % ln for ln in range(1, 99))
        greps = {"bigG": big_local + big_rest}
        chunk = [glob_path, "Missing.kt"]
        calls = []
        base = _fake_git_factory(files, diffs, greps)

        def _git(args):
            if args and args[0] == "grep":
                calls.append(list(args))
            return base(args)

        pack = related_mod.build_pack(None, HEAD, BASE, chunk,
                                      _cfg(), git=_git)
        rest_calls = [c for c in calls
                      if any(isinstance(t, str) and
                             t.startswith(":(literal)") for t in c)]
        self.assertTrue(rest_calls, calls)
        self.assertTrue(any(":(literal)%s" % glob_path in c
                            for c in rest_calls), calls)
        self.assertFalse(any("Missing.kt" in t for c in calls for t in c),
                         calls)
        r5 = [i for i in pack.items
              if i.rule == "R5" and i.symbol == "bigG"]
        self.assertTrue(r5, pack.text)


class Fix4BinaryTest(unittest.TestCase):
    def test_count_ignores_binary_line(self):
        main = ["line %d" % i for i in range(1, 101)]
        other = ["line %d" % i for i in range(1, 101)]
        files = {"Main.zzz": main, "Other.kt": other}
        diffs = {"Main.zzz": ("@@ -1,1 +2,1 @@\n"
                              "+    copy(binSym = 1)\n")}
        local = ("Main.zzz:50:x = row.binSym\n"
                 "Main.zzz:80:x = row.binSym\n")
        rest = "".join(
            "Other.kt:%d:x = row.binSym\n" % ln for ln in range(1, 59))
        greps = {"binSym": local + rest}
        base = _fake_git_factory(files, diffs, greps)
        calls = []

        def _git(args):
            if args and args[0] == "grep":
                calls.append(list(args))
                if "-h" in args and "-o" in args:
                    return "\n".join(["binSym"] * 60) + (
                        "\nBinary file Big.kt matches\n")
            return base(args)

        pack = related_mod.build_pack(None, HEAD, BASE, ["Main.zzz"],
                                      _cfg(), git=_git)
        count_calls = [c for c in calls if "-h" in c and "-o" in c]
        self.assertEqual(len(count_calls), 1, calls)
        # 60 occurrences -> in cap, so the hit pass is full and global.
        hit_calls = [c for c in calls if "-n" in c]
        self.assertEqual(len(hit_calls), 1, calls)
        self.assertFalse(any(isinstance(t, str) and
                             t.startswith(":(literal)")
                             for t in hit_calls[0]), calls)
        r5 = [i for i in pack.items
              if i.rule == "R5" and i.symbol == "binSym"]
        self.assertTrue(any(i.path == "Other.kt" for i in r5), pack.text)


class Fix4OccurrenceTest(unittest.TestCase):
    def _fixture(self, nlines):
        main = ["line %d" % i for i in range(1, 101)]
        other = ["line %d" % i for i in range(1, 101)]
        files = {"Main.zzz": main, "Other.kt": other}
        diffs = {"Main.zzz": ("@@ -1,1 +2,1 @@\n"
                              "+    copy(occSym = 1)\n")}
        greps = {"occSym": "".join(
            "Other.kt:%d:x = row.occSym + row.occSym\n" % (ln + 1)
            for ln in range(nlines))}
        return files, diffs, greps

    def test_sixty_two_occurrences_is_over_cap(self):
        files, diffs, greps = self._fixture(31)
        calls = []
        base = _fake_git_factory(files, diffs, greps)

        def _git(args):
            if args and args[0] == "grep":
                calls.append(list(args))
            return base(args)

        pack = related_mod.build_pack(None, HEAD, BASE, ["Main.zzz"],
                                      _cfg(), git=_git)
        count_calls = [c for c in calls if "-h" in c and "-o" in c]
        hit_calls = [c for c in calls if "-n" in c]
        self.assertEqual(len(count_calls), 1, calls)
        self.assertEqual(len(hit_calls), 1, calls)
        self.assertTrue(any(isinstance(t, str) and
                            t.startswith(":(literal)")
                            for t in hit_calls[0]), calls)
        r5 = [i for i in pack.items
              if i.rule == "R5" and i.symbol == "occSym"]
        self.assertEqual(r5, [], pack.text)

    def test_sixty_occurrences_is_in_cap(self):
        files, diffs, greps = self._fixture(30)
        base = _fake_git_factory(files, diffs, greps)
        pack = related_mod.build_pack(None, HEAD, BASE, ["Main.zzz"],
                                      _cfg(), git=base)
        r5 = [i for i in pack.items
              if i.rule == "R5" and i.symbol == "occSym"]
        self.assertTrue(r5, pack.text)


class Fix4AlternationTest(unittest.TestCase):
    def test_shared_line_both_and_boundary(self):
        main = ["line %d" % i for i in range(1, 101)]
        shared = ["line %d" % i for i in range(1, 101)]
        other = ["line %d" % i for i in range(1, 101)]
        files = {"Main.zzz": main, "Shared.kt": shared,
                 "Other.kt": other}
        diffs = {"Main.zzz": ("@@ -1,1 +2,2 @@\n"
                              "+    copy(ab = 1)\n"
                              "+    copy(abc = 1)\n")}
        shared_line = "Shared.kt:8:x = row.ab + row.abc\n"
        greps = {"ab": shared_line,
                 "abc": shared_line + "Other.kt:10:x = row.abc\n"}
        calls = []
        base = _fake_git_factory(files, diffs, greps)

        def _git(args):
            if args and args[0] == "grep":
                calls.append(list(args))
            return base(args)

        pack = related_mod.build_pack(None, HEAD, BASE, ["Main.zzz"],
                                      _cfg(), git=_git)
        count_calls = [c for c in calls if "-h" in c and "-o" in c]
        hit_calls = [c for c in calls if "-n" in c]
        self.assertEqual(len(count_calls), 1, calls)
        self.assertEqual(len(hit_calls), 1, calls)
        r5_ab = [i for i in pack.items
                 if i.rule == "R5" and i.symbol == "ab"]
        r5_abc = [i for i in pack.items
                  if i.rule == "R5" and i.symbol == "abc"]
        self.assertTrue(any(i.path == "Shared.kt" and i.start <= 8 <= i.end
                            for i in pack.items
                            if i.rule == "R5" and i.symbol in ("ab", "abc")),
                        pack.text)
        self.assertTrue(any(i.path == "Other.kt" and i.start <= 10 <= i.end
                            for i in r5_abc),
                        pack.text)
        self.assertFalse(any(i.path == "Other.kt" for i in r5_ab),
                         pack.text)
        self.assertIn("R5:abc", pack.stats["symbols"], pack.text)
        self.assertIn("R5:ab", pack.stats["symbols"], pack.text)


class Fix4Count450Test(unittest.TestCase):
    def test_450_names_three_count_pass_calls(self):
        lines = ["line %d" % i for i in range(1, 101)]
        files = {"Many.zzz": lines}
        added = "".join("+    callee%03d(1)\n" % i for i in range(450))
        diffs = {"Many.zzz": "@@ -1,1 +2,450 @@\n" + added}
        calls = []
        base = _fake_git_factory(files, diffs, {})

        def _git(args):
            if args and args[0] == "grep":
                calls.append(list(args))
            return base(args)

        pack = related_mod.build_pack(None, HEAD, BASE, ["Many.zzz"],
                                      _cfg(), git=_git)
        self.assertEqual(pack.stats.get("grep_calls"), 3, calls)
        count_calls = [c for c in calls if "-h" in c and "-o" in c]
        hit_calls = [c for c in calls if "-n" in c]
        self.assertEqual(len(count_calls), 3, calls)
        self.assertEqual(len(hit_calls), 0, calls)
        for grp in count_calls:
            self.assertIn("-P", grp)
            self.assertNotIn("-F", grp)
            self.assertNotIn("-w", grp)
            self.assertNotIn("-e", grp)
        counts = []
        for args in count_calls:
            p_names, _pat = _p_names(args)
            counts.append(len(p_names))
        self.assertEqual(counts, [200, 200, 50], counts)


class Fix6PatternTest(unittest.TestCase):
    def test_count_call_single_pcre_longest_first(self):
        files, diffs, greps = _fix3_files()
        calls = []
        base = _fake_git_factory(files, diffs, greps)

        def _git(args):
            if args and args[0] == "grep":
                calls.append(list(args))
            return base(args)

        pack = related_mod.build_pack(None, HEAD, BASE, ["Main.kt"],
                                      _cfg(), git=_git)
        count_calls = [c for c in calls if "-h" in c and "-o" in c]
        self.assertEqual(len(count_calls), 1, calls)
        grp = count_calls[0]
        self.assertIn("-P", grp)
        self.assertNotIn("-F", grp)
        self.assertNotIn("-w", grp)
        self.assertNotIn("-e", grp)
        self.assertEqual(sum(1 for t in grp if t == "-P"), 1)
        p_names, pat = _p_names(grp)
        self.assertEqual(p_names, ["helperWork", "callee01",
                                   "callee02", "callee03",
                                   "callee04", "mainWork",
                                   "fieldA", "fieldB", "fieldC"],
                         p_names)
        self.assertTrue(pack.items)


class Fix6DollarTest(unittest.TestCase):
    def test_dollar_name_escaped_and_boundary(self):
        a_js = ["$name() {",
                "    x",
                "}"]
        b_js = (["b%d" % i for i in range(1, 8)]
                + ["  return $name + 1"]
                + ["b%d" % i for i in range(9, 40)]
                + ["a$nameb"]
                + ["b%d" % i for i in range(41, 51)])
        self.assertEqual(len(b_js), 50)
        files = {"A.js": a_js, "B.js": b_js}
        diffs = {"A.js": "@@ -1,1 +1,1 @@\n+changed\n"}
        greps = {"$name": ("B.js:8:  return $name + 1\n"
                           "B.js:40:a$nameb\n")}
        calls = []
        base = _fake_git_factory(files, diffs, greps)

        def _git(args):
            if args and args[0] == "grep":
                calls.append(list(args))
            return base(args)

        pack = related_mod.build_pack(None, HEAD, BASE, ["A.js"],
                                      _cfg(), git=_git)
        count_calls = [c for c in calls if "-h" in c and "-o" in c]
        self.assertTrue(count_calls, calls)
        _, pat = _p_names(count_calls[0])
        self.assertIn("\\$name", pat, pat)
        r4 = [i for i in pack.items
              if i.rule == "R4" and i.symbol == "$name"]
        self.assertTrue(any(i.path == "B.js" and i.start <= 8 <= i.end
                            for i in r4), pack.text)
        self.assertFalse(any(i.path == "B.js" and i.start <= 40 <= i.end
                             and i.start >= 30 for i in r4),
                         [(i.path, i.start, i.end) for i in r4])


class Fix6FallbackTest(unittest.TestCase):
    def _pcre_fail_git(self, files, diffs, greps, msg, calls):
        base = _fake_git_factory(files, diffs, greps)

        def _git(args):
            if args and args[0] == "grep":
                calls.append(list(args))
                if "-P" in args:
                    raise GitError(msg, stderr=msg)
            return base(args)

        return _git

    def test_pcre_missing_falls_back_once_same_items(self):
        files, diffs, greps = _fix3_files()
        msg = ("fatal: cannot use Perl-compatible regexes "
               "when not compiled with USE_LIBPCRE")
        ref = related_mod.build_pack(
            None, HEAD, BASE, ["Main.kt"], _cfg(),
            git=_fake_git_factory(files, diffs, greps))
        calls = []
        git = self._pcre_fail_git(files, diffs, greps, msg, calls)
        pack = related_mod.build_pack(None, HEAD, BASE, ["Main.kt"],
                                      _cfg(), git=git)
        self.assertEqual([(i.rule, i.path, i.start, i.end, i.symbol)
                          for i in pack.items],
                         [(i.rule, i.path, i.start, i.end, i.symbol)
                          for i in ref.items])
        self.assertEqual(pack.text, ref.text)
        errs = pack.stats.get("errors") or []
        self.assertEqual(
            sum(1 for e in errs if e == "grep: -P unavailable, "
                "fixed-string fallback"), 1, errs)
        self.assertTrue(any("-e" in c for c in calls), calls)
        pcre_calls = [c for c in calls if "-P" in c]
        self.assertEqual(len(pcre_calls), 1, calls)
        fixed_calls = [c for c in calls if "-e" in c]
        self.assertTrue(fixed_calls, calls)
        for grp in fixed_calls:
            self.assertIn("-w", grp)
            self.assertIn("-F", grp)
            self.assertNotIn("-P", grp)

    def test_pcre_jit_failure_same_retry(self):
        files, diffs, greps = _fix3_files()
        msg = "fatal: pcre2_jit_match failed: -46"
        ref = related_mod.build_pack(
            None, HEAD, BASE, ["Main.kt"], _cfg(),
            git=_fake_git_factory(files, diffs, greps))
        calls = []
        git = self._pcre_fail_git(files, diffs, greps, msg, calls)
        pack = related_mod.build_pack(None, HEAD, BASE, ["Main.kt"],
                                      _cfg(), git=git)
        self.assertEqual([(i.rule, i.path, i.start, i.end, i.symbol)
                          for i in pack.items],
                         [(i.rule, i.path, i.start, i.end, i.symbol)
                          for i in ref.items])
        errs = pack.stats.get("errors") or []
        self.assertEqual(
            sum(1 for e in errs if e == "grep: -P unavailable, "
                "fixed-string fallback"), 1, errs)


class Fix6EmptyTest(unittest.TestCase):
    def test_empty_exit1_no_retry_no_fallback(self):
        lines = ["line %d" % i for i in range(1, 101)]
        files = {"Many.zzz": lines}
        diffs = {"Many.zzz": "@@ -1,1 +2,1 @@\n+    copy(onlyMissing = 1)\n"}
        calls = []
        base = _fake_git_factory(files, diffs, {})

        def _git(args):
            if args and args[0] == "grep":
                calls.append(list(args))
            return base(args)

        pack = related_mod.build_pack(None, HEAD, BASE, ["Many.zzz"],
                                      _cfg(), git=_git)
        self.assertEqual(pack.stats.get("grep_calls"), 1, calls)
        self.assertEqual(len(calls), 1, calls)
        self.assertIn("-P", calls[0])
        self.assertNotIn("-e", calls[0])
        errs = pack.stats.get("errors") or []
        self.assertFalse(any("fixed-string fallback" in e for e in errs),
                         errs)

    def test_empty_first_group_next_still_pcre(self):
        lines = ["line %d" % i for i in range(1, 101)]
        files = {"Many.zzz": lines}
        added = "".join("+    aaa%03d(1)\n" % i for i in range(200))
        added += "".join("+    zzz%03d(1)\n" % i for i in range(50))
        diffs = {"Many.zzz": "@@ -1,1 +2,250 @@\n" + added}
        greps = {}
        for i in range(50):
            name = "zzz%03d" % i
            greps[name] = "Other.kt:1:x = %s\n" % name
        calls = []
        base = _fake_git_factory(files, diffs, greps)

        def _git(args):
            if args and args[0] == "grep":
                calls.append(list(args))
            return base(args)

        pack = related_mod.build_pack(None, HEAD, BASE, ["Many.zzz"],
                                      _cfg(), git=_git)
        self.assertEqual(pack.stats.get("grep_calls"), 3, calls)
        self.assertEqual(len(calls), 3, calls)
        for grp in calls:
            self.assertIn("-P", grp, calls)
            self.assertNotIn("-e", grp, calls)
        errs = pack.stats.get("errors") or []
        self.assertFalse(any("fixed-string fallback" in e for e in errs),
                         errs)


if __name__ == "__main__":
    unittest.main()
