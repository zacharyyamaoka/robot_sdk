"""Read the real like_keras Systems the headline view zooms through and write them as plain JSON.

    env -u VIRTUAL_ENV uv run --frozen --directory /home/bam/like_keras python /home/bam/robot_sdk/headline/export_like_keras.py

WHY a separate script in like_keras's own environment: the headline's environment (viser, meshes) must not grow
like_keras's examples' dependencies, and like_keras's must not grow viser. This script only *reads*: it builds each
System (its typed __call__ traces once, nothing is activated, no device or MuJoCo opens) and walks the tree the
build produced: children, exposed ports, the bindings between them, and the source of one component's callback.

Writes /home/bam/robot_sdk/headline/data/like_keras.json.
"""

from __future__ import annotations

import dataclasses
import inspect
import json
import pathlib
import subprocess
import sys

LIKE_KERAS = pathlib.Path("/home/bam/like_keras")
sys.path.insert(0, str(LIKE_KERAS))  # the examples package lives at the repo root, beside src/

import like_keras as lk  # noqa: E402
from like_keras.component import PortRef, type_name  # noqa: E402
from like_keras.system import port_of  # noqa: E402

from examples.bam_fb_arm.arm import BamFBArm  # noqa: E402
from examples.scenarios.pd_joint_servo import PdJointController, ShoulderServoLoop  # noqa: E402

OUT = pathlib.Path(__file__).resolve().parent / "data" / "like_keras.json"


def short_type(owner: lk.Component, port: str) -> str:
    """`control/ServoState` -> `ServoState`; a python: type -> its class name."""
    try:
        name = type_name(port_of(PortRef(owner, port)).type)
    except Exception:  # a facility port or an untyped boundary: the name alone is enough for a label
        return ""
    return name.rsplit("/", 1)[-1].rsplit(".", 1)[-1]


def ports(component: lk.Component) -> tuple[list[dict], list[dict]]:
    if isinstance(component, lk.System):
        signature = type(component)._lk_signature
        ins = list(signature[0]) if signature else []
        outs = list(signature[1]._fields) if signature else []
        exposed_in = [name for name in component._exposed if name not in outs]
        ins = ins or exposed_in
    else:
        ins, outs = list(type(component)._lk_ins), list(type(component)._lk_outs)
    return ([{"name": n, "type": short_type(component, n)} for n in ins],
            [{"name": n, "type": short_type(component, n)} for n in outs])


def first_line(obj) -> str:
    doc = inspect.getdoc(type(obj)) or ""
    return doc.split("\n\n", 1)[0].replace("\n", " ")


def source_of(cls) -> dict:
    file = pathlib.Path(inspect.getsourcefile(cls)).resolve()
    _, line = inspect.getsourcelines(cls)
    return {"file": str(file), "line": line, "module": cls.__module__, "qualname": cls.__qualname__}


def node(component: lk.Component) -> dict:
    ins, outs = ports(component)
    out = {
        "name": component._lk.name,
        "class": type(component).__name__,
        "is_system": isinstance(component, lk.System),
        "doc": first_line(component),
        "inputs": ins,
        "outputs": outs,
        "source": source_of(type(component)),
        "callbacks": sorted(n for n, v in vars(type(component)).items()
                            if inspect.isfunction(v) and n.startswith("on_")),
    }
    if isinstance(component, lk.System):
        out["children"] = [node(child) for child in component._children.values()]
        edges = []
        for binding in component._bindings:
            src_owner = "" if binding.src.owner is component else binding.src.owner._lk.name
            edges.append({"src": src_owner, "src_port": binding.src.name,
                          "dst": binding.dst.owner._lk.name, "dst_port": binding.dst.name})
        for name, (inner, _at) in component._exposed.items():  # the boundary: an exposed In enters, an Out leaves
            if inner.name in ("log", "health", "metrics"):
                continue
            if port_of(inner).output:
                edges.append({"src": inner.owner._lk.name, "src_port": inner.name, "dst": "", "dst_port": name})
            else:
                edges.append({"src": "", "src_port": name, "dst": inner.owner._lk.name, "dst_port": inner.name})
        out["edges"] = edges
    return out


def fields_of(cls) -> list[dict]:
    return [{"name": f.name, "type": f.type if isinstance(f.type, str) else f.type.__name__,
             "default": repr(f.default) if f.default is not dataclasses.MISSING else ""}
            for f in dataclasses.fields(cls)]


def code_of(function) -> dict:
    lines, start = inspect.getsourcelines(function)
    file = pathlib.Path(inspect.getsourcefile(function)).resolve()
    return {"file": str(file), "start_line": start, "qualname": function.__qualname__, "source": "".join(lines)}


def git_head(repo: pathlib.Path) -> str:
    return subprocess.run(["git", "-C", str(repo), "rev-parse", "--short", "HEAD"], capture_output=True,
                          text=True).stdout.strip()


def main() -> None:
    arm, loop = BamFBArm(), ShoulderServoLoop()
    controller = loop._children["controller"]
    data = {
        "schema": "headline-like-keras/1",
        "like_keras_commit": git_head(LIKE_KERAS),
        "systems": {"bam_fb_arm": node(arm), "shoulder_servo_loop": node(loop)},
        "component": {
            **node(controller),
            "config": fields_of(PdJointController.Config),
            "state": fields_of(PdJointController.State),
        },
        "code": code_of(PdJointController.on_joint_feedback),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, indent=1) + "\n")
    print(f"wrote {OUT} (like_keras {data['like_keras_commit']})")


if __name__ == "__main__":
    main()
