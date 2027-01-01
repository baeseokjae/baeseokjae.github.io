#!/usr/bin/env python3
"""Read-only estimator test. Writes only new miniature fixtures under TMPDIR.

No input paths, Ollama process, network, real model, or deletion operation.
The TemporaryDirectory context discards only the synthetic fixtures it creates.
"""

from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
from tempfile import TemporaryDirectory


DEFICIT = 1800
LIMIT = 64 * 1024 * 1024
MANIFEST_TYPE = "application/vnd.docker.distribution.manifest.v2+json"
CONFIG_TYPE = "application/vnd.docker.container.image.v1+json"
BLOB_PATTERN = re.compile(r"sha256:[0-9a-f]{64}")
TAG_PATHS = {
    "base": "registry.ollama.ai/library/demo:base".replace(":", "/"),
    "alias": "registry.ollama.ai/library/demo/alias",
    "variant": "registry.ollama.ai/library/demo/variant",
    "control": "registry.example/other/demo/control",
}
# Byte literals are placeholders, not loadable model formats.
PAYLOAD = {
    "config": b'{"fixture":"shared"}\n',
    "base": b"B" * 4096,
    "template": b"T" * 300,
    "params": b"P" * 700,
    "control_config": b'{"fixture":"disjoint"}\n',
    "control_weights": b"W" * 2500,
}
LAYOUT = {
    "base": ("config", "base", "template"),
    "alias": ("config", "base", "template"),
    "variant": ("config", "base", "params"),
    "control": ("control_config", "control_weights"),
}
# Independent oracle: explicitly name payload files to write for each after-state.
# Neither observed total comes from parsing a manifest or evaluating the predictor.
CASES = (
    ((), ("config", "base", "template", "params", "control_config", "control_weights")),
    (("base",), ("config", "base", "template", "params", "control_config", "control_weights")),
    (("alias",), ("config", "base", "template", "params", "control_config", "control_weights")),
    (("variant",), ("config", "base", "template", "control_config", "control_weights")),
    (("base", "alias"), ("config", "base", "params", "control_config", "control_weights")),
    (("base", "variant"), ("config", "base", "template", "control_config", "control_weights")),
    (("base", "alias", "variant"), ("control_config", "control_weights")),
    (("control",), ("config", "base", "template", "params")),
    (("base", "alias", "variant", "control"), ()),
)
MEDIA = {
    "base": "application/vnd.ollama.image.model",
    "template": "application/vnd.ollama.image.template",
    "params": "application/vnd.ollama.image.params",
    "control_weights": "application/vnd.ollama.image.model",
}


def digest(data):
    return "sha256:" + sha256(data).hexdigest()


def descriptor(role):
    data = PAYLOAD[role]
    return {"mediaType": MEDIA.get(role, CONFIG_TYPE), "digest": digest(data), "size": len(data)}


def manifest_bytes(tag):
    config, *layers = LAYOUT[tag]
    obj = {"schemaVersion": 2, "mediaType": MANIFEST_TYPE,
           "config": descriptor(config), "layers": [descriptor(x) for x in layers]}
    return (json.dumps(obj, separators=(",", ":")) + "\n").encode()


class FixtureWriter:
    written = 0

    def put(self, path, data):
        if self.written + len(data) > LIMIT:
            raise RuntimeError("fixture write budget exceeded")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as f:
            self.written += f.write(data)

    def store(self, root, tags, roles, omit_manifests=(), omit_roles=()):
        for directory in ("blobs", "manifests"):
            (root / directory).mkdir(parents=True)
        for tag in tags:
            if tag not in omit_manifests:
                self.put(root / "manifests" / TAG_PATHS[tag], manifest_bytes(tag))
        for role in roles:
            if role not in omit_roles:
                data = PAYLOAD[role]
                self.put(root / "blobs" / digest(data).replace(":", "-"), data)


def logical_bytes(root):
    return sum(p.stat().st_size for p in root.rglob("*") if p.is_file())


def estimate(root, expected_manifest_paths, remove_paths):
    """Predict exclusive on-disk payload from a known-complete fixture inventory.

    Caller supplies a trusted set of all expected manifest paths, relative to
    the manifests directory. Discovery alone cannot certify completeness.
    This deliberately rejects conditions outside the clean, canonical fixture.
    """
    try:
        expected = set(expected_manifest_paths)
        remove = set(remove_paths)
        manifests = root / "manifests"
        found = {p.relative_to(manifests).as_posix() for p in manifests.glob("*/*/*/*")}
        if found != expected or not remove <= expected:
            raise ValueError("expected manifest inventory does not match files")
        keep_digests, remove_digests = set(), set()
        sizes = {}
        for path in sorted(expected):
            manifest = manifests / path
            if not stat.S_ISREG(manifest.lstat().st_mode):
                raise ValueError("not a regular manifest: " + path)
            obj = json.loads(manifest.read_bytes())
            if obj["schemaVersion"] != 2 or obj["mediaType"] != MANIFEST_TYPE:
                raise ValueError("unsupported manifest: " + path)
            if not isinstance(obj["layers"], list):
                raise ValueError("layers is not a list: " + path)
            refs = remove_digests if path in remove else keep_digests
            for entry in [obj["config"], *obj["layers"]]:
                key, declared = entry["digest"], entry["size"]
                if not BLOB_PATTERN.fullmatch(key) or type(declared) is not int or declared < 0:
                    raise ValueError("invalid digest or size: " + path)
                if key not in sizes:
                    info = (root / "blobs" / key.replace(":", "-")).lstat()
                    if not stat.S_ISREG(info.st_mode):
                        raise ValueError("not a regular blob: " + key)
                    sizes[key] = info.st_size
                if declared != sizes[key]:
                    raise ValueError("descriptor length differs from file length: " + key)
                refs.add(key)
        exclusive = sorted(remove_digests - keep_digests)
        total = sum(sizes[key] for key in exclusive)
        return {"status": "known", "payload_bytes": total,
                "meets_deficit": total >= DEFICIT, "exclusive_digests": exclusive}
    except (OSError, KeyError, TypeError, ValueError) as error:
        reason = error.strerror if isinstance(error, OSError) else str(error)
        return {"status": "unknown", "payload_bytes": None, "meets_deficit": None,
                "reason": reason}


def run(root):
    writer = FixtureWriter()
    tags = list(TAG_PATHS)
    roles = tuple(PAYLOAD)
    before = root / "before"
    writer.store(before, tags, roles)
    independent = root / "independent"
    for tag in tags:
        for role in LAYOUT[tag]:
            writer.put(independent / tag / role, PAYLOAD[role])
    before_payload = logical_bytes(before / "blobs")
    before_manifest = logical_bytes(before / "manifests")
    rows = []
    for n, (remove, after_roles) in enumerate(CASES):
        keep = [t for t in tags if t not in remove]
        after = root / f"after-{n}"
        writer.store(after, keep, after_roles)
        after_payload = logical_bytes(after / "blobs")
        after_manifest = logical_bytes(after / "manifests")
        estimate_row = estimate(before, TAG_PATHS.values(), [TAG_PATHS[t] for t in remove])
        observed = before_payload - after_payload
        if estimate_row["payload_bytes"] != observed:
            raise AssertionError((remove, estimate_row, observed))
        rows.append({"remove": list(remove), "keep": keep, "prediction": estimate_row,
                     "after_payload_bytes": after_payload, "observed_payload_delta_bytes": observed,
                     "observed_manifest_delta_bytes": before_manifest - after_manifest})
    for label, kwargs in (
        ("missing retained alias manifest", {"omit_manifests": ("alias",)}),
        ("missing shared base blob", {"omit_roles": ("base",)}),
    ):
        incomplete = root / f"incomplete-{len(rows)}"
        writer.store(incomplete, tags, roles, **kwargs)
        remove = ["base", "variant"]
        prediction = estimate(incomplete, TAG_PATHS.values(), [TAG_PATHS[t] for t in remove])
        if prediction["status"] != "unknown" or prediction["payload_bytes"] is not None:
            raise AssertionError((label, prediction))
        rows.append({"inventory_issue": label, "remove": remove,
                     "keep": [t for t in tags if t not in remove], "prediction": prediction,
                     "after_payload_bytes": None, "observed_payload_delta_bytes": None,
                     "observed_manifest_delta_bytes": None})
    return {"unit": "logical bytes (st_size)", "deficit_bytes": DEFICIT,
            "payload_roles": {r: descriptor(r) for r in roles},
            "expected_manifest_paths": TAG_PATHS, "tag_roles": LAYOUT,
            "independent_payload_bytes_per_tag": {t: logical_bytes(independent / t) for t in tags},
            "independent_payload_bytes": logical_bytes(independent),
            "before_shared_payload_bytes": before_payload, "before_manifest_bytes": before_manifest,
            "rows": rows, "synthetic_bytes_written": writer.written}


if __name__ == "__main__":
    with TemporaryDirectory(prefix="ollama-disk-fixture-", dir=os.environ["TMPDIR"]) as sandbox:
        print(json.dumps(run(Path(sandbox)), indent=2, sort_keys=True))
