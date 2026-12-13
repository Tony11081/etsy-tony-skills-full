"""Small, local shot queue. No network, no image generation, no automatic visual verdicts."""
import argparse
import base64
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile
from urllib.parse import parse_qs, urlsplit


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load(path):
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    require(isinstance(value, dict), f"Expected an object in {path.name}")
    return value


def digest(path):
    h = sha256()
    with path.open("rb") as stream:
        for part in iter(lambda: stream.read(256 * 1024), b""):
            h.update(part)
    return h.hexdigest()


def fingerprint(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def write_json(path, value):
    """A stopped writer must not leave a half-written checkpoint."""
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
        try:
            json.dump(value, out, ensure_ascii=False, indent=2)
            out.write("\n")
            out.flush()
            os.fsync(out.fileno())
        except BaseException:
            out.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


@contextmanager
def writer(path):
    # OS locks disappear even if the client exits while saving a shot.
    with path.open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("Another writer is saving this run. Check status again.") from exc
        yield


def identity(doc):
    return (str(doc.get("product_id") or doc.get("productId") or "").strip(),
            str(doc.get("sku") or doc.get("itemCode") or "").strip().casefold())


def ref_path(value):
    # Downloader manifests can store an absolute path from a different computer.
    # Relocate only named reference files to the current job, never follow that root.
    parts = str(value).replace("\\", "/").split("/")
    require(".." not in parts and len(parts) >= 2 and parts[-2] == "reference-images"
            and parts[-1] not in ("", "."), "Use a local reference-images/<filename> path")
    return Path("reference-images") / parts[-1]


def link_id(value):
    """Use just the product ID. Do not request the URL or keep tracking parameters."""
    if "://" not in value:
        return None
    source = value.strip().replace("&amp;", "&").replace("\\&", "&")
    parts = urlsplit(source)
    require(parts.scheme in ("http", "https") and
            parts.hostname in ("www.gigab2b.com", "gigab2b.com") and
            parts.username is None and parts.password is None,
            "Use the direct GigaB2B product link")
    ids = parse_qs(parts.query, keep_blank_values=True).get("product_id", [])
    require(len(ids) == 1 and re.fullmatch("[0-9]+", ids[0]),
            "Expected exactly one numeric product_id")
    return ids[0]


def locate(value, *, by_product=False):
    path = Path(value)
    if not by_product and (path / "manifest.json").is_file():
        return path.resolve()
    require(re.fullmatch(r"[\w.-]+", value), "Specify a job folder containing manifest.json")
    root = Path("etsy-output")
    matches = []
    for base in (root, root / "gigab2b-photo-runs"):
        for manifest in base.glob("*/manifest.json"):
            try:
                ids = identity(load(manifest))
            except (OSError, ValueError):
                continue
            if (value == ids[0] if by_product else value.casefold() in ids):
                matches.append(manifest.parent.resolve())
    if not matches and by_product:
        return None
    require(matches, "No saved run for this ID/SKU. Check the output path before downloading.")
    require(len(matches) == 1, "Multiple runs. Select an exact directory: " +
            ", ".join(p.name for p in matches[:4]))
    return matches[0]


def image_ok(path):
    try:
        from PIL import Image
    except ImportError as exc:
        raise ValueError("Install Pillow for image verification (python -m pip install Pillow)") from exc
    with Image.open(path) as im:
        require(im.format in {"PNG", "JPEG", "WEBP"}, "Use a PNG, JPEG or WebP image")
        im.verify()
    with Image.open(path) as im:
        im.load()
        return im.format, im.size


class Job:
    def __init__(self, root):
        self.root = root
        self.manifest = load(self.path("manifest.json"))
        self.ids = identity(self.manifest)
        require(any(self.ids), "Missing product ID / SKU")
        self.key = self.path("photo-progress.json")
        self.state = load(self.key) if self.key.exists() else {
            "version": 1, "product": list(self.ids), "refs": {}, "passed": {},
            "history": [], "retries": {}, "active": None}
        require(self.state.get("version") == 1 and self.state.get("product") == list(self.ids),
                "Progress belongs to a different product or version. Check the run directory.")
        self.refs = {}
        for item in self.manifest.get("references") or self.manifest.get("referenceImages") or []:
            if isinstance(item, str):
                item = {"file": item}
            file = item.get("file") or item.get("filePath") or item.get("path")
            require(file, "Reference entry needs file or filePath")
            p = self.path(ref_path(file))
            name = self.rel(p)
            require(name.startswith("reference-images/"), "References must be inside reference-images/")
            actual = digest(p) if p.is_file() else None
            verdict = self.state["refs"].get(name, {})
            if verdict.get("sha256") != actual:
                verdict = {}
            status = verdict.get("status")
            if not actual:
                status = "missing"
            elif not status and item.get("sha256") == actual:
                status = item.get("visualStatus")
            role = str(item.get("usage", "reference")).casefold()
            self.refs[name] = (actual, status or "inspect", role)
        self.plan_path = self.path("plan.codex-direct.json")
        self.plan = load(self.plan_path) if self.plan_path.exists() else {}
        for actual, planned in zip(self.ids, identity(self.plan)):
            require(not actual or not planned or actual == planned, "Plan and manifest product mismatch")
        self.shots = {}
        for idx, shot in enumerate(self.plan.get("shots", []), 1):
            n = int(shot.get("shot", idx))
            require(n > 0 and n not in self.shots, "Invalid or duplicate shot number")
            self.shots[n] = shot
        requested = self.manifest.get("requested") or self.manifest.get("shotCount")
        if requested and self.plan.get("shot_count") is not None:
            require(int(requested) == int(self.plan["shot_count"]), "Plan and manifest counts differ")
        self.total = int(self.manifest.get("requested") or self.manifest.get("shotCount")
                         or self.plan.get("shot_count") or len(self.shots) or 15)
        require(self.total > 0 and (not self.shots or
                (len(self.shots) == self.total and max(self.shots) == self.total)),
                "Complete the saved plan first. Shot numbers must match the requested count.")
        self.inputs = {}
        self.valid = {}
        self.problems = {}
        for n, shot in self.shots.items():
            entry = self.state["passed"].get(str(n))
            if not entry:
                continue
            try:
                self.inputs[n] = self.read_shot(n, shot)
            except (ValueError, OSError) as exc:
                self.problems[n] = str(exc)
                continue
            if entry["input"] == self.inputs[n]["input"]:
                file = self.path(entry["file"])
                if file.is_file() and digest(file) == entry["sha256"]:
                    self.valid[n] = entry
        self.pending = [n for n in range(1, self.total+1) if n not in self.valid]
        if self.state["active"] and self.state["active"]["shot"] not in self.pending:
            raise ValueError("Resolve the earlier active shot before changing the shot count.")
        if self.pending and self.shots:
            active = self.state["active"]
            n = active["shot"] if active else self.pending[0]
            if n not in self.inputs and n not in self.problems:
                try:
                    self.inputs[n] = self.read_shot(n, self.shots[n])
                except (ValueError, OSError) as exc:
                    self.problems[n] = str(exc)

    def path(self, name):
        path = (self.root / name).resolve()
        require(path.is_relative_to(self.root), "Path must stay inside the selected job")
        return path

    def rel(self, path):
        return path.relative_to(self.root).as_posix()

    def read_shot(self, n, shot):
        sources = shot.get("references") or shot.get("reference_images") or []
        require(isinstance(sources, list) and sources, f"Set references for shot {n}")
        refs = []
        for value in sources:
            name = self.rel(self.path(ref_path(value)))
            require(name in self.refs, f"Unlisted reference: {name}")
            h, status, usage = self.refs[name]
            require(status == "pass" and usage in {"reference", "generation", "primary"},
                    f"Check reference {name} ({status}, {usage})")
            if h not in [self.refs[f][0] for f in refs]:
                refs.append(name)
        limit = 2 if n == 1 else 4
        require(len(refs) <= limit, f"Choose up to {limit} original references for shot {n}")
        prompt_file = shot.get("prompt_path") or shot.get("prompt_file") or f"prompts/shot-{n:02d}.txt"
        p = self.path(prompt_file)
        require(self.rel(p).startswith("prompts/") and p.suffix.lower() == ".txt",
                "Use a text file inside prompts/")
        require(p.is_file() and p.stat().st_size, f"Missing or empty prompt for shot {n}")
        signature = fingerprint([self.ids, digest(p), [(f, self.refs[f][0]) for f in refs],
                                 self.plan.get("ratio"), self.plan.get("image_backend"),
                                 self.plan.get("reference_invariants"), shot.get("reference_invariants"),
                                 shot.get("must_not_change"), shot.get("detail_validation"),
                                 self.manifest.get("dimensions")])
        return {"input": signature, "references": refs,
                "prompt_file": self.rel(p), "check": str(shot.get("detail_validation", ""))[:280]}

    def review_ref(self, name, status, note):
        p = self.path(name)
        name = self.rel(p)
        require(name in self.refs and self.refs[name][0], "Unknown or missing original")
        if status == "pass":
            image_ok(p)
        self.state["refs"][name] = {"sha256": self.refs[name][0], "status": status, "note": note}
        self.save()

    def save(self):
        self.state.pop("finished", None)
        write_json(self.key, self.state)
        if self.manifest.get("generationStatus") == "complete":
            self.manifest.update(generationStatus="in_progress")
            self.manifest.pop("verifiedShots", None)
            self.manifest.pop("pending", None)
            write_json(self.path("manifest.json"), self.manifest)

    def candidate(self, n):
        # Reconcile files left behind between generation and visual approval.
        active = self.state["active"]
        paths = []
        if active and active["shot"] == n:
            paths.append(self.path(active["target"]))
        prior = self.state["passed"].get(str(n))
        if prior:
            paths.append(self.path(prior["file"]))
            if prior.get("source"):
                original = self.path(prior["source"])
                if original.is_file() and digest(original) == prior["sha256"]:
                    paths.append(original)
        for folder, prefix in (("final-images", "final"), ("final-images", "shot"), (".", "shot")):
            paths.extend(sorted(self.path(folder).glob(f"{prefix}-{n:02d}.*")))
        refused = {(r["file"], r["sha256"]) for r in self.state["history"]
                   if r["shot"] == n and r["verdict"] == "reject"}
        for p in paths:
            if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
                p = self.path(p)
                if (self.rel(p), digest(p)) not in refused:
                    return self.rel(p)
        return None

    def transfer(self):
        """A single handoff file belongs to a single, already claimed render."""
        active = self.state["active"]
        require(active, "No active shot. Check status before importing any file.")
        name = active["target"]
        require(re.fullmatch(rf"work/shot-{active['shot']:02d}-[a-f0-9]{{10}}\.png", name),
                "Unexpected render target")
        dest = self.path(name)
        side = self.path(name + ".b64")
        require(self.rel(dest) == name and self.rel(side) == name + ".b64",
                "Do not redirect the active target")
        return dest, side

    def receive(self):
        """Validate a returned image without ever printing it or marking it approved."""
        dest, side = self.transfer()
        active = self.state["active"]
        require(self.inputs.get(active["shot"], {}).get("input") == active["input"],
                "The shot changed. Preserve the transfer and check the original plan.")
        if not side.exists():
            require(dest.is_file(), "No local image or transfer. Keep this shot active.")
            image_ok(dest)
            return
        require(side.is_file() and 0 < side.stat().st_size <= 96 * 1024**2,
                "Empty or oversize image transfer. Keep the original and inspect the file.")
        encoded = side.read_bytes().strip()
        prefix, sep, payload = encoded.partition(b",")
        generic = prefix.lower() == b"data:application/octet-stream;base64"
        require(sep and (generic or prefix.lower() in (b"data:image/png;base64",
                b"data:image/jpeg;base64", b"data:image/webp;base64")), "Unexpected transfer type")
        try:
            data = base64.b64decode(payload, validate=True)
        except ValueError as exc:
            raise ValueError("Incomplete image transfer. Recover the existing result.") from exc
        sha = sha256(data).hexdigest()
        # Retain originals byte-for-byte. Only publish a fully decoded, loadable file.
        with tempfile.NamedTemporaryFile(dir=dest.parent, suffix=".part", delete=False) as out:
            temp = Path(out.name)
            try:
                out.write(data)
                out.flush()
                os.fsync(out.fileno())
            except BaseException:
                out.close()
                temp.unlink(missing_ok=True)
                raise
        try:
            fmt, _ = image_ok(temp)
            require(generic or prefix.lower() == f"data:image/{fmt.lower()};base64".encode(),
                    "Image type mismatch. Check the original result.")
            if not dest.exists():
                if os.name == "nt":
                    os.rename(temp, dest)  # Windows never overwrites an existing path here.
                else:
                    os.link(temp, dest)
            require(digest(dest) == sha, "A different image already exists. Both versions retained.")
            side.unlink()
        finally:
            temp.unlink(missing_ok=True)

    def summary(self, packet=False):
        info = {"run": self.root.name, "id": self.ids[0], "sku": self.manifest.get("sku") or self.ids[1],
                "passed": len(self.valid), "total": self.total, "refs": len(self.refs)}
        unverified = [name for name, (_, status, _) in self.refs.items()
                      if status not in ("pass", "reject")]
        if not self.refs:
            return dict(info, action="collect_references")
        if unverified:
            return dict(info, action="inspect_references", remaining=len(unverified), files=unverified[:3])
        if not self.shots:
            return dict(info, action="plan", dimensions_file="manifest.json")
        if not self.pending:
            exported = self.state.get("finished")
            if isinstance(exported, dict) and all(
                    self.path(f).is_file() and digest(self.path(f)) == exported.get(f)
                    for f in ("upload-handoff.json", "fidelity-audit.json")):
                return dict(info, action="complete")
            return dict(info, action="finish")
        active = self.state["active"]
        n = active["shot"] if active else self.pending[0]
        info.update(shot=n)
        if active and self.transfer()[1].is_file():
            return dict(info, action="receive", target=active["target"])
        if n in self.problems:
            return dict(info, action="repair", reason=self.problems[n])
        item = self.inputs[n]
        old = self.candidate(n)
        if active and active["input"] != item["input"]:
            return dict(info, action="check_interruption", target=active["target"], changed=True,
                        file=old)
        if old:
            info.update(action="review", file=old)
        elif active:
            return dict(info, action="check_interruption", target=active["target"])
        elif self.state["retries"].get(str(n), 0) >= 2:
            return dict(info, action="blocked", reason="Two attempts had no output. Check the image service.")
        else:
            info.update(action="ready")
        if packet:
            info.update(backend=self.plan.get("image_backend", "builtin"),
                        references=item["references"], check=item["check"])
            if info["action"] == "ready":
                info.update(prompt_file=item["prompt_file"])
                p = self.path(item["prompt_file"])
                if p.stat().st_size <= 6000:
                    info.update(prompt=p.read_text(encoding="utf-8-sig").strip())
                    require(info["prompt"], "Prompt is blank")
                else:
                    info.update(prompt_bytes=p.stat().st_size)
        return info

    def start(self):
        info = self.summary(packet=True)
        if info["action"] == "receive":
            self.receive()
            return self.summary(packet=True)
        if info["action"] == "ready":
            n = info["shot"]
            target = f"work/shot-{n:02d}-{secrets.token_hex(5)}.png"
            self.path("work").mkdir(exist_ok=True)
            self.state["active"] = {"shot": n, "input": self.inputs[n]["input"], "target": target}
            self.save()
            info.update(action="generate", target=target, transfer=target + ".b64",
                        capture="references/capture.md")
        return info

    def retry(self, n, note):
        active = self.state["active"]
        require(active and n == active["shot"], "No matching interrupted shot")
        require(not self.transfer()[1].exists(), "Recover the transfer before retrying")
        require(not self.candidate(n), "Review the existing image before retrying")
        self.state["history"].append({**active, "verdict": "no_output", "note": note})
        self.state["active"] = None
        self.state["retries"][str(n)] = self.state["retries"].get(str(n), 0) + 1
        self.save()

    def reopen(self, n, note):
        active = self.state["active"]
        if active:
            require(active["shot"] == n and not self.transfer()[1].exists()
                    and not self.candidate(n), "Recover the active result before reopening a shot")
            self.state["history"].append({**active, "verdict": "unavailable_retake", "note": note})
            self.state["active"] = None
            self.state["retries"].pop(str(n), None)
            self.save()
            return
        if self.state["retries"].get(str(n), 0) >= 2:
            self.state["retries"].pop(str(n))
            self.state["history"].append({"shot": n, "verdict": "unblocked", "note": note})
            self.save()
            return
        old = self.state["passed"].pop(str(n), None)
        require(old, "No prior approval for this shot")
        self.state["history"].append({**old, "verdict": "reject", "note": note})
        self.save()

    def record(self, n, file, verdict, note):
        require(n in self.inputs, "Resolve reference or prompt issues before recording a verdict")
        p = self.path(file)
        require(p.is_file() and self.rel(p).startswith(("work/", "final-images/", "shot-")),
                "Use an actual run output in work/ or final-images/")
        sha = digest(p)
        if n in self.valid and verdict == "pass" and self.valid[n]["sha256"] == sha:
            return
        info = self.summary()
        require(n == info.get("shot") and info["action"] in ("review", "check_interruption", "ready"),
                "Resolve the current shot first")
        active = self.state["active"]
        if info.get("file"):
            require(info["file"] == self.rel(p), "Review the recovered candidate first")
        elif active:
            require(active["target"] == self.rel(p), "Save this attempt to the active target first")
        else:
            require(info["action"] != "ready", "Use start before submitting a new candidate")
        if active and active["input"] != self.inputs[n]["input"]:
            require(verdict == "reject", "The plan changed. Resolve the previous attempt first.")
        record = {"shot": n, "input": self.inputs[n]["input"], "file": self.rel(p),
                  "sha256": sha, "verdict": verdict, "note": note}
        if verdict == "pass":
            require(sha not in {ref[0] for ref in self.refs.values()}, "Originals are not generated outputs")
            require(sha not in {r["sha256"] for r in self.valid.values()}, "Duplicate output")
            require(not any(r["verdict"] == "reject" and r["sha256"] == sha
                            for r in self.state["history"]), "Previously rejected file")
            fmt, size = image_ok(p)
            if self.plan.get("ratio") == "1:1":
                require(size[0] == size[1], "A square image is required by this plan")
            ext = {"JPEG": "jpg", "WEBP": "webp", "PNG": "png"}[fmt]
            out = self.path("final-images")
            out.mkdir(exist_ok=True)
            dest = self.path(f"final-images/final-{n:02d}.{ext}")
            if dest.exists() and digest(dest) != sha:
                dest = self.path(f"final-images/final-{n:02d}-{sha[:12]}.{ext}")
            if not dest.exists():
                with dest.open("xb") as f:
                    f.write(p.read_bytes())
            require(digest(dest) == sha, "Output changed while saving. Check the file.")
            record.update(file=self.rel(dest), source=self.rel(p), pixels=size)
            self.state["passed"][str(n)] = record
            self.state["retries"].pop(str(n), None)
        else:
            self.state["passed"].pop(str(n), None)
        self.state["history"].append(record)
        self.state["active"] = None
        self.save()

    def finish(self):
        require(not self.pending and self.summary()["action"] in ("finish", "complete"),
                "Only finish after every requested shot has passed")
        rows = [self.valid[n] for n in range(1, self.total+1)]
        common = {"product_id": self.ids[0], "sku": self.manifest.get("sku", self.ids[1]),
                  "sourceUrl": self.manifest.get("sourceUrl"), "count": self.total,
                  "dimensions": self.manifest.get("dimensions"), "producer": "photo-queue-v1"}
        exports = {"fidelity-audit.json": dict(common, shots=rows, history=self.state["history"]),
                   "upload-handoff.json": dict(common, files=rows, outputDirectory=str(self.root))}
        for name, doc in exports.items():
            p = self.path(name)
            if p.exists() and load(p).get("producer") != common["producer"]:
                require(not self.path(name+".previous").exists(), "Back up the earlier audit first")
                with self.path(name+".previous").open("xb") as f:
                    f.write(p.read_bytes())
            write_json(p, doc)
        self.manifest.update(generationStatus="complete", verifiedShots=list(range(1, self.total+1)),
                             pending=[], generationSkill="etsy-tony-full-photo-engine")
        write_json(self.path("manifest.json"), self.manifest)
        self.state["finished"] = {name: digest(self.path(name)) for name in exports}
        write_json(self.key, self.state)


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", help="GigaB2B product URL, job folder or unique ID/SKU under etsy-output")
    cmds = parser.add_subparsers(dest="cmd")
    for cmd in ("status", "next", "start", "receive", "finish"):
        cmds.add_parser(cmd)
    for cmd in ("ref", "pass", "reject", "no-output", "reopen"):
        sub = cmds.add_parser(cmd)
        if cmd == "ref":
            sub.add_argument("status", choices=["pass", "reject"])
        else:
            sub.add_argument("shot", type=int)
        if cmd in ("ref", "pass", "reject"):
            sub.add_argument("file", help="Path relative to the run")
        sub.add_argument("note", help="Visual evidence or reason, or @work/shot-audit.json")
    return parser.parse_args()


def run():
    args = parse_args()
    product = link_id(args.run)
    root = locate(product or args.run, by_product=product is not None)
    if root is None:
        require(args.cmd in (None, "status", "next", "start"), "No local job for that product")
        return {"action": "collect_references", "id": product}
    if args.cmd in (None, "status", "next"):
        return Job(root).summary(packet=args.cmd == "next")
    with writer(root / ".photo-queue.lock"):
        job = Job(root)
        if args.cmd == "start":
            return job.start()
        if args.cmd == "receive":
            job.receive()
        elif args.cmd == "finish":
            job.finish()
        else:
            note = args.note.strip()
            require(note, "Record evidence or a reason")
            if note.startswith("@"):
                file = job.path(note[1:])
                require(job.rel(file).startswith("work/") and file.suffix == ".json", "Use @work/*.json")
                note = load(file)
                require(note, "Empty review")
            if args.cmd == "ref":
                job.review_ref(args.file, args.status, note)
            elif args.cmd == "no-output":
                job.retry(args.shot, note)
            elif args.cmd == "reopen":
                job.reopen(args.shot, note)
            else:
                job.record(args.shot, args.file, args.cmd, note)
        return Job(root).summary()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        print(json.dumps(run(), ensure_ascii=False, separators=(",", ":")))
    except (ValueError, OSError, TypeError, KeyError, AttributeError) as exc:
        print(json.dumps({"action": "check_run", "error": str(exc)[:350]}, ensure_ascii=False))
        sys.exit(2)
