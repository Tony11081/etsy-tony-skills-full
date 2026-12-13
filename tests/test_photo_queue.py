"""End-to-end CLI checks using disposable image fixtures. No external services."""
import base64
import hashlib
import json
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

SCRIPT = (Path(__file__).resolve().parents[1] / "skills" /
          "etsy-tony-full-gigab2b-photos" / "scripts" / "photo_queue.py")


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fixture(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (24, 24), (value, 40, 15)).save(path, format="PNG")


class PhotoQueueTest(unittest.TestCase):
    def setUp(self):
        base = Path(tempfile.gettempdir()).resolve()
        self.cwd = base / ("queue-test-" + secrets.token_hex(10))
        self.cwd.mkdir()
        self.addCleanup(self.cleanup, base)
        self.root = self.cwd / "etsy-output" / "测试 studio"
        ref = self.root / "reference-images/ref-01.png"
        fixture(ref, 20)
        self.ref = ref
        self.manifest = {
            "product_id": "123", "sku": "ZZ-1", "requested": 2,
            "references": [{"file": "reference-images/ref-01.png", "usage": "reference",
                            "visualStatus": "pass", "sha256": sha(ref)}]}
        self.plan = {"product_id": "123", "sku": "ZZ-1", "shot_count": 2,
                     "coverage_matrix": ["large plan" * 14000], "shots": []}
        (self.root / "prompts").mkdir()
        for n in (1, 2):
            name = f"prompts/shot-{n:02d}.txt"
            (self.root / name).write_text(f"镜头{n} photo", encoding="utf-8")
            self.plan["shots"].append({"shot": n, "prompt_path": name,
                                       "references": ["reference-images/ref-01.png"]})
        self.flush()

    def cleanup(self, base):
        self.assertEqual(self.cwd.resolve().parent, base)
        self.assertTrue(self.cwd.name.startswith("queue-test-"))
        shutil.rmtree(self.cwd)

    def flush(self):
        write(self.root / "manifest.json", self.manifest)
        write(self.root / "plan.codex-direct.json", self.plan)

    def cli(self, *args, key="123", fail=False):
        r = subprocess.run([sys.executable, str(SCRIPT), str(key), *map(str, args)],
                           capture_output=True, cwd=self.cwd)
        self.assertEqual(r.returncode, 2 if fail else 0, (r.stderr, r.stdout[:600]))
        self.assertLess(len(r.stdout), 1400)
        return json.loads(r.stdout)

    def test_minimal_read_only_packet_and_path_safety(self):
        before = set(self.root.rglob("*"))
        self.assertNotIn("prompt", self.cli("status"))
        info = self.cli("next", key="zz-1")
        self.assertEqual(info["prompt"], "镜头1 photo")
        self.assertEqual(before, set(self.root.rglob("*")))
        long_prompt = self.root / "prompts/shot-01.txt"
        long_prompt.write_text("z" * 40000, encoding="utf8")
        self.assertNotIn("prompt", self.cli("next"))
        self.plan["shots"][0]["prompt_path"] = "../../outside.txt"
        self.flush()
        self.assertEqual(self.cli("start")["action"], "repair")
        self.plan["sku"] = "OTHER"
        self.flush()
        self.cli("next", fail=True)
        self.assertFalse((self.root / "photo-progress.json").exists())

    def test_product_link_ignores_tracking_and_loads_existing_job(self):
        url = "https://www.gigab2b.com/index.php?route=product/product&product_id=123&campaign=demo"
        self.assertEqual("ready", self.cli("status", key=url)["action"])
        self.assertEqual("ready", self.cli("status", key=url.replace("&", "&amp;"))["action"])
        started = self.cli("start", key=url)
        self.assertEqual("generate", started["action"])
        self.assertEqual("check_interruption", self.cli("start", key=url)["action"])
        native, _ = self.stage(started)
        self.assertEqual("review", self.cli("receive", key=url)["action"])
        self.assertEqual(sha(native), sha(self.root / started["target"]))
        self.assertEqual(2, self.cli("pass", 1, started["target"], "photo checked", key=url)["shot"])
        self.assertNotIn("campaign", (self.root / "photo-progress.json").read_text(encoding="utf-8"))

    def test_new_link_runs_preparation_without_cross_product_reuse(self):
        self.manifest["sku"] = self.plan["sku"] = "567"
        self.flush()
        link = "https://gigab2b.com/index.php?product_id=567"
        self.assertEqual({"action": "collect_references", "id": "567"}, self.cli("start", key=link))
        self.cli("status", key=link + "&product_id=123", fail=True)
        self.cli("status", key=link.replace("gigab2b.com", "gigab2b.com.invalid"), fail=True)
        self.assertFalse((self.root / "photo-progress.json").exists())

    def stage(self, info, shade=73):
        native = self.cwd / "sample.png"
        fixture(native, shade)
        body = b"data:image/png;base64," + base64.b64encode(native.read_bytes())
        receipt = self.root / info["transfer"]
        receipt.write_bytes(body + b"\n")
        return native, receipt

    def test_receive_before_review_is_idempotent(self):
        info = self.cli("start")
        native, pending = self.stage(info)
        self.assertEqual("receive", self.cli("status")["action"])
        self.assertFalse((self.root / info["target"]).exists())
        self.assertTrue(pending.exists())
        self.cli("no-output", 1, "no output", fail=True)
        for _ in range(2):
            state = self.cli("receive")
            self.assertEqual(("review", 0), (state["action"], state["passed"]))
        self.assertFalse(pending.exists())
        self.assertEqual(sha(native), sha(self.root / state["file"]))
        self.assertEqual(2, self.cli("pass", 1, state["file"], "verified")["shot"])

    def test_start_recovers_interrupted_receipt(self):
        info = self.cli("start")
        native, _ = self.stage(info)
        self.assertEqual("review", self.cli("start")["action"])
        self.assertEqual(sha(native), sha(self.root / info["target"]))

    def test_retake_of_unavailable_result_does_not_discard_files(self):
        old = self.cli("start")
        self.cli("reopen", 2, "other shot", fail=True)
        self.assertEqual("check_interruption", self.cli("start")["action"])
        self.cli("reopen", 1, "requested replacement of lost output")
        new = self.cli("start")
        self.assertNotEqual(old["target"], new["target"])
        self.stage(new)
        self.cli("reopen", 1, "already saved", fail=True)
        self.cli("receive")
        self.cli("reopen", 1, "needs review", fail=True)
        self.assertEqual("review", self.cli("status")["action"])

    def test_incomplete_and_conflicting_handoffs_stay_recoverable(self):
        info = self.cli("start")
        target = self.root / info["target"]
        pending = self.root / info["transfer"]
        for data in (b"data:image/png;base64,bad!", b"data:image/png;base64,YWJj",
                     b"https://invalid.example/binary"):
            pending.write_bytes(data)
            self.cli("receive", fail=True)
            self.assertFalse(target.exists())
            self.assertTrue(pending.exists())
            self.cli("no-output", 1, "wrong", fail=True)
        self.stage(info, 80)
        fixture(target, 90)
        previous = sha(target)
        self.cli("receive", fail=True)
        self.assertEqual(sha(target), previous)
        self.assertTrue(pending.exists())

    def test_receipt_cannot_follow_a_changed_prompt(self):
        info = self.cli("start")
        _, pending = self.stage(info)
        (self.root / "prompts/shot-01.txt").write_text("other scene", encoding="utf-8")
        self.cli("receive", fail=True)
        self.assertTrue(pending.exists())
        self.assertFalse((self.root / info["target"]).exists())

    def test_interrupted_and_recovered_without_regeneration(self):
        a = self.cli("start")
        self.assertEqual("generate", a["action"])
        self.assertEqual("check_interruption", self.cli("start")["action"])
        fixture(self.root / a["target"], 90)
        self.assertEqual("review", self.cli("start")["action"])
        self.cli("no-output", 1, "exists", fail=True)
        self.cli("pass", 2, a["target"], "wrong shot", fail=True)
        self.cli("pass", 1, a["target"], " ", fail=True)
        self.assertEqual(2, self.cli("pass", 1, a["target"], "detail OK")["shot"])
        self.cli("pass", 1, a["target"], "duplicate acknowledgement")
        self.cli("finish", fail=True)
        b = self.cli("start")
        self.assertEqual(2, b["shot"])
        fixture(self.root / b["target"], 90)
        self.cli("pass", 2, b["target"], "duplicate bytes", fail=True)
        fixture(self.root / b["target"], 100)
        write(self.root / "work/audit.json", {"check": "edges OK"})
        self.assertEqual("finish", self.cli("pass", 2, b["target"], "@work/audit.json")["action"])
        self.assertEqual("complete", self.cli("finish")["action"])
        data = json.loads((self.root / "upload-handoff.json").read_bytes())
        self.assertEqual(2, data["count"])
        for item in data["files"]:
            self.assertEqual(sha(self.root / item["file"]), item["sha256"])
        self.assertEqual("complete", self.cli("start")["action"])
        old = self.root / data["files"][0]["file"]
        old_sha = sha(old)
        self.assertEqual(1, self.cli("reopen", 1, "requested new angle")["shot"])
        c = self.cli("start")
        fixture(self.root / c["target"], 110)
        self.assertEqual(2, self.cli("pass", 1, c["target"], "new angle")["passed"])
        self.assertEqual(sha(old), old_sha)
        self.cli("finish")
        (self.root / data["files"][1]["file"]).unlink()
        state = self.cli("status")
        self.assertEqual((1, 2), (state["passed"], state["shot"]))
        self.assertEqual(("review", b["target"]), (state["action"], state["file"]))
        self.cli("pass", 2, b["target"], "original recovered")
        self.assertEqual("complete", self.cli("finish")["action"])

    def test_downloaded_ref_review_and_hash_change(self):
        self.manifest = {"productId": "123", "sku": "ZZ-1", "shotCount": 2,
                         "referenceImages": [{"filePath": str(self.ref)}]}
        self.flush()
        self.assertEqual("inspect_references", self.cli("status")["action"])
        self.assertEqual("ready", self.cli("ref", "pass", self.ref, "side view")["action"])
        fixture(self.ref, 80)
        self.assertEqual("inspect_references", self.cli("start")["action"])
        self.assertEqual("repair", self.cli("ref", "reject", self.ref, "wrong model")["action"])

    def test_relocated_manifest_uses_only_the_local_original(self):
        self.manifest["references"][0]["file"] = r"D:\old\job\reference-images\ref-01.png"
        self.plan["shots"][0]["references"] = ["/old/path/reference-images/ref-01.png"]
        self.flush()
        self.assertEqual(["reference-images/ref-01.png"], self.cli("next")["references"])
        self.plan["shots"][0]["references"] = ["../reference-images/ref-01.png"]
        self.flush()
        self.assertEqual("repair", self.cli("next")["action"])

    def test_square_and_handoff_integrity(self):
        self.manifest["requested"] = self.plan["shot_count"] = 1
        self.plan["shots"].pop()
        self.plan["ratio"] = "1:1"
        self.flush()
        info = self.cli("start")
        out = self.root / info["target"]
        Image.new("RGB", (30, 45), "gray").save(out)
        self.cli("pass", 1, out, "wrong size", fail=True)
        fixture(out, 80)
        self.cli("pass", 1, out, "corrected")
        self.cli("finish")
        handoff = self.root / "upload-handoff.json"
        handoff.write_text("{}",encoding="utf8")
        self.assertEqual("finish", self.cli("status")["action"])
        self.assertEqual("complete", self.cli("finish")["action"])
        self.assertTrue((self.root / "upload-handoff.json.previous").is_file())

    def test_references_cannot_be_passed_as_outputs(self):
        info = self.cli("start")
        output = self.root / info["target"]
        output.write_bytes(self.ref.read_bytes())
        self.cli("pass", 1, output, "copy", fail=True)
        self.cli("reject", 1, output, "copy of source")
        self.manifest["references"][0]["usage"] = "cross-check only"
        self.flush()
        self.assertEqual("repair", self.cli("next")["action"])

    def test_preserve_previous_files_and_handle_corrupt_candidate(self):
        old = self.root / "final-images/final-01.png"
        old.parent.mkdir()
        old.write_bytes(b"incomplete")
        self.assertEqual("review", self.cli("start")["action"])
        self.cli("pass", 1, old, "not a photo", fail=True)
        self.cli("reject", 1, old, "incomplete file")
        info = self.cli("start")
        fixture(self.root / info["target"], 55)
        self.cli("pass", 1, info["target"], "shape OK")
        self.assertEqual(b"incomplete", old.read_bytes())
        (self.root / "prompts/shot-01.txt").write_text("updated", encoding="utf8")
        self.assertEqual("review", self.cli("next")["action"])

    def test_retry_budget_and_lock(self):
        for _ in range(2):
            self.assertEqual("generate", self.cli("start")["action"])
            self.cli("no-output", 1, "no file found")
        self.assertEqual("blocked", self.cli("start")["action"])
        self.assertEqual("ready", self.cli("reopen", 1, "service restored")["action"])
        workers = [subprocess.Popen([sys.executable, str(SCRIPT), str(self.root), "start"],
                                    cwd=self.cwd, stdout=subprocess.PIPE) for _ in range(2)]
        actions = [json.loads(w.communicate(timeout=20)[0])["action"] for w in workers]
        self.assertEqual(1, actions.count("generate"))

    def test_no_cross_shot_approval_or_silent_change_during_generation(self):
        info = self.cli("start")
        other = self.root / "work/different.png"
        fixture(other, 77)
        self.cli("pass", 1, other, "wrong attempt", fail=True)
        fixture(self.root / info["target"], 47)
        (self.root / "prompts/shot-01.txt").write_text("new prompt", encoding="utf-8")
        self.assertTrue(self.cli("start")["changed"])
        self.cli("pass", 1, info["target"], "outdated", fail=True)
        self.cli("reject", 1, info["target"], "outdated")
        self.assertEqual("new prompt", self.cli("start")["prompt"])

    def test_unrelated_future_prompt_is_not_loaded(self):
        (self.root / "prompts/shot-02.txt").unlink()
        info = self.cli("start")
        self.assertEqual(1, info["shot"])
        fixture(self.root / info["target"], 54)
        self.assertEqual("repair", self.cli("pass", 1, info["target"], "first OK")["action"])

    def test_ambiguous_runs_and_incomplete_plans(self):
        other = self.cwd / "etsy-output/gigab2b-photo-runs/second"
        other.mkdir(parents=True)
        write(other / "manifest.json", self.manifest)
        self.cli("next", fail=True)
        self.plan["shots"].pop()
        self.flush()
        self.cli("start", key=self.root, fail=True)
        self.assertFalse((self.root / "photo-progress.json").exists())


if __name__ == "__main__":
    unittest.main()
