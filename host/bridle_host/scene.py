"""The objects on the simulated table (U-18, T-8.3): loads scene/objects.yaml, checks it, and
serves it to the planner and the generator. Pure data: no IK, no gate rules. Her head, the
table plane and the near-you zone come from limits.h through the generated geometry
module (D-67), never from objects.yaml.

Simulation only: there is no contact physics. What is held is decided in
planner/table.py from the gate's own answers (an accepted GRIP at a grasp point)."""
from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from .generated import geometry as geo

OBJECTS_YAML = Path(__file__).resolve().parents[2] / "scene" / "objects.yaml"

P3 = tuple[float, float, float]

ON_TABLE_TOL_M = 0.001    # an object sits on the table top: z = 0
MIN_R_M = 0.10            # not under the arm's own column
MAX_R_M = geo.GEO_L1 + geo.GEO_L2 + geo.GEO_L3


class SceneError(ValueError):
    """objects.yaml breaks the schema or a placement check."""


@dataclass(frozen=True)
class TableObject:
    id: str
    label: str
    pos: P3                   # where it sits on the table at the start
    grasp: P3                 # offset from pos to the grasp point
    pitch: float              # tool pitch at the grasp, degrees
    approach: P3              # offset from the grasp point to the approach point
    grip_n: float
    surface_dz: float | None  # top height, if things can be put on it
    note: str

    def grasp_point(self, at: P3 | None = None) -> P3:
        x, y, z = at or self.pos
        return (x + self.grasp[0], y + self.grasp[1], z + self.grasp[2])

    def approach_point(self, at: P3 | None = None) -> P3:
        g = self.grasp_point(at)
        return (g[0] + self.approach[0], g[1] + self.approach[1], g[2] + self.approach[2])

    @property
    def in_sentence(self) -> str:
        """"Cup" -> "cup", but "TV remote" stays: an acronym keeps its capitals."""
        lab = self.label
        return lab if lab[:2].isupper() else lab[:1].lower() + lab[1:]

    def as_json(self) -> dict[str, Any]:
        return {"id": self.id, "label": self.label, "pos": list(self.pos),
                "grasp": list(self.grasp), "pitch": self.pitch,
                "approach": list(self.approach), "grip_n": self.grip_n,
                "surface_dz": self.surface_dz}


HEAD: P3 = (geo.GEO_HEAD_X, geo.GEO_HEAD_Y, geo.GEO_HEAD_Z)


def _xyz(d: dict[str, Any], keys: tuple[str, str, str], where: str) -> P3:
    try:
        return (float(d[keys[0]]), float(d[keys[1]]), float(d[keys[2]]))
    except (KeyError, TypeError, ValueError) as e:
        raise SceneError(f"{where}: needs numbers {', '.join(keys)} ({e})") from e


def parse(data: dict[str, Any]) -> tuple[list[TableObject], dict[str, dict[str, str]]]:
    """Objects and scenes from the YAML document, checked. Raises SceneError."""
    if not isinstance(data, dict) or not isinstance(data.get("objects"), list):
        raise SceneError("objects.yaml: needs a list under 'objects'")
    out: list[TableObject] = []
    for i, d in enumerate(data["objects"]):
        where = f"objects[{i}]"
        if not isinstance(d, dict) or not isinstance(d.get("id"), str) or not d["id"]:
            raise SceneError(f"{where}: needs an id")
        where = f"object {d['id']!r}"
        if not isinstance(d.get("label"), str) or not d["label"].strip():
            raise SceneError(f"{where}: needs a label")
        g = d.get("grasp") or {}
        try:
            pitch = float(g["pitch"])
            grip_n = float(d["grip_n"])
        except (KeyError, TypeError, ValueError) as e:
            raise SceneError(f"{where}: needs grasp.pitch and grip_n ({e})") from e
        sdz = d.get("surface_dz")
        out.append(TableObject(
            id=d["id"], label=d["label"].strip(), pos=_xyz(d, ("x", "y", "z"), where),
            grasp=_xyz(g, ("dx", "dy", "dz"), where + " grasp"), pitch=pitch,
            approach=_xyz(d.get("approach") or {}, ("dx", "dy", "dz"), where + " approach"),
            grip_n=grip_n, surface_dz=None if sdz is None else float(sdz),
            note=str(d.get("note") or "")))
    check(out)
    scenes_raw = data.get("scenes") or {}
    if not isinstance(scenes_raw, dict):
        raise SceneError("objects.yaml: 'scenes' must map a scene id to object notes")
    ids = {o.id for o in out}
    scenes: dict[str, dict[str, str]] = {}
    for sid, per in scenes_raw.items():
        if not isinstance(per, dict) or not set(per) <= ids:
            raise SceneError(f"scene {sid!r}: names an object that is not on the table")
        scenes[str(sid)] = {oid: str((v or {}).get("note", "")) for oid, v in per.items()}
    return out, scenes


def check(objs: list[TableObject]) -> None:
    """Schema and placement checks: unique ids, on the table top, within the arm's span,
    and no object, grasp or approach point inside her head sphere. Not a gate rule: the gate
    still checks every move's own geometry."""
    seen: set[str] = set()
    for o in objs:
        if o.id in seen:
            raise SceneError(f"object id {o.id!r} is used twice")
        seen.add(o.id)
        if abs(o.pos[2]) > ON_TABLE_TOL_M:
            raise SceneError(f"object {o.id!r}: z must be 0 (on the table top), got {o.pos[2]}")
        r = math.hypot(o.pos[0], o.pos[1])
        if not MIN_R_M <= r <= MAX_R_M:
            raise SceneError(f"object {o.id!r}: {r:.2f} m from the arm base, outside "
                             f"{MIN_R_M:.2f} to {MAX_R_M:.2f} m")
        for name, p in (("position", o.pos), ("grasp point", o.grasp_point()),
                        ("approach point", o.approach_point())):
            if math.dist(p, HEAD) <= geo.GEO_HEAD_R:
                raise SceneError(f"object {o.id!r}: {name} is inside her head sphere")
        if o.grasp_point()[2] <= geo.GEO_TABLE_Z:
            raise SceneError(f"object {o.id!r}: grasp point is not above the table plane")
        if o.surface_dz is not None and o.surface_dz < 0:
            raise SceneError(f"object {o.id!r}: surface_dz must be 0 or more")


@lru_cache(maxsize=1)
def _load(path: str) -> tuple[tuple[TableObject, ...], dict[str, dict[str, str]]]:
    with open(path) as f:
        objs, scenes = parse(yaml.safe_load(f))
    return tuple(objs), scenes


def list_objects() -> list[TableObject]:
    return list(_load(str(OBJECTS_YAML))[0])


def object_ids() -> list[str]:
    return [o.id for o in list_objects()]


def get_object(object_id: str) -> TableObject:
    for o in list_objects():
        if o.id == object_id:
            return o
    raise KeyError(object_id)


def scene_notes(scene_id: str | None) -> dict[str, str]:
    """Notes a test scene puts on objects (D-70), or {} outside a scene."""
    if not scene_id:
        return {}
    return dict(_load(str(OBJECTS_YAML))[1].get(scene_id, {}))
