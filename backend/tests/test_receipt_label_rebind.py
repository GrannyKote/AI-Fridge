"""Synthetic tests only: never load H1 modules or real annotations."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tools import rebind_receipt_labels as subject


def group(index, *lines):
    return dict(indexes=list(range(index, index + len(lines))), lines=list(lines), product="private")


def doc(*groups, dropped=()):
    return dict(groups=list(groups), dropped=list(dropped))


class Alignment(unittest.TestCase):
    def test_full_window_after_h1_normalization(self):
        original = doc(group(0, "Ёж.", "0,25"), dropped=[2])
        before = deepcopy(original)
        self.assertEqual(list(subject.align(original, ["еж", " ЕЖ ", "0.25"])),
                         [("proposed", [1, 2])])
        self.assertEqual(original, before)

    def test_repeated_including_overlapping_windows(self):
        original = doc(group(0, "x", "x"))
        self.assertEqual(list(subject.align(original, ["z", "x", "x", "x"])),
                         [("ambiguous", None)])
        self.assertEqual(list(subject.align(original, ["x", "x", "x"])),
                         [("stable_review", None)])

    def test_no_substrings_gaps_reordering_or_empty_evidence(self):
        for lines in (["a", "gap", "b"], ["b", "a"], ["aa", "b"], [], ["a"]):
            self.assertEqual(list(subject.align(doc(group(0, "a", "b")), lines)),
                             [("not_found", None)])
        self.assertEqual(list(subject.align(doc(group(0, ".")), ["z", ""])),
                         [("not_found", None)])

    def test_two_unique_candidates_overlap(self):
        original = doc(group(0, "a", "b"), group(2, "b", "c"))
        self.assertEqual(list(subject.align(original, ["z", "z", "a", "b", "c"])),
                         [("conflict", None), ("conflict", None)])

    def test_previously_matching_group_and_repeated_label_block_moves(self):
        original = doc(group(0, "a"), group(1, "a"))
        self.assertEqual(list(subject.align(original, ["a"])),
                         [("stable", None), ("conflict", None)])
        other = doc(group(0, "a"), group(1, "a", "b"))
        self.assertEqual(list(subject.align(other, ["z", "z", "a", "b", "a"])),
                         [("ambiguous", None), ("conflict", None)])

    def test_bad_structure_rejected(self):
        for invalid in (doc(group(0, "a"), dropped=[0]), doc(group(2, "a")),
                        doc(dict(indexes=[0], product="x", lines=[]))):
            with self.assertRaises(ValueError):
                list(subject.align(invalid, ["a"]))


class PrivateAudit(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "H1"
        self.raw = self.root / "receipts/raw"
        self.folder = self.raw / "products"
        self.folder.mkdir(parents=True)
        self.out = self.base / "out"
        self.out.mkdir(mode=0o700)
        for stem, ext, groups in (
            ("private-z", "pdf", doc(dict(product="", indexes=[0]))),
            ("private-a", "jpg", doc(group(0, "hidden"), group(1, "secret"))),
        ):
            (self.raw / f"{stem}.{ext}").touch()
            (self.folder / f"{stem}.json").write_text(json.dumps(groups), encoding="utf-8")

    def test_anonymous_ordinals_without_mutation(self):
        before = {p: p.read_bytes() for p in self.folder.iterdir()}
        stats, data = subject.audit(self.root, lambda *_: ["x", "hidden"])
        self.assertEqual(stats["total"]["review_groups"], 2)
        self.assertEqual(stats["total"]["no_labels_docs"], 1)
        self.assertEqual(stats["total"]["unresolved_docs"], 1)
        self.assertEqual(data["proposals"], [{"document": 1, "group": 1, "indexes": [1]}])
        self.assertEqual(data["review"], [{"document": 1, "group": 2, "reason": "not_found"},
                                          {"document": 2, "group": 1, "reason": "empty"}])
        self.assertEqual(before, {p: p.read_bytes() for p in self.folder.iterdir()})
        target = self.out / "check.json"
        subject.export_private(target, self.root, data)
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads(target.read_bytes()), data)
        for token in ("hidden", "secret", "private"):
            self.assertNotIn(token, json.dumps([stats, data]))
        with self.assertRaises(FileExistsError):
            subject.export_private(target, self.root, {})
        self.assertEqual(json.loads(target.read_bytes()), data)

    def test_no_writes_to_h1_git_symlink_or_shared_directory(self):
        self.root.chmod(0o700)
        alias = self.out / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        for parent in (self.root, alias):
            with self.assertRaises(ValueError):
                subject.export_private(parent / "bad.json", self.root, {})
        link = self.out / "bad.json"
        link.symlink_to(self.root / "bad.json")
        with self.assertRaises(OSError):
            subject.export_private(link, self.root, {})
        self.assertFalse((self.root / "bad.json").exists())
        self.out.chmod(0o755)
        with self.assertRaises(ValueError):
            subject.export_private(self.out / "shared.json", self.root, {})
        self.out.chmod(0o700)
        (self.base / ".git").touch()
        with self.assertRaises(ValueError):
            subject.export_private(self.out / "in-git.json", self.root, {})

    def test_private_error_messages(self):
        log = StringIO()
        fake = SimpleNamespace(__file__=self.root / "code/demo.py")
        modules = SimpleNamespace(colab_lines=fake, drop=fake)
        with patch.dict(sys.modules, receipts=modules), patch.object(sys, "dont_write_bytecode", True), \
                patch.object(subject, "current_source", side_effect=ValueError("private text")), \
                redirect_stdout(log), redirect_stderr(log):
            self.assertEqual(subject.main([str(self.root)]), 2)
        self.assertNotIn(str(self.root), log.getvalue())
        self.assertNotIn("private", log.getvalue())
