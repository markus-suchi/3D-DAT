"""Drive the 3D-DAT Blender addon headless (blender --background --python ...).

Replays the annotation workflow of the README with the addon's own functions:
File > New > 3D-DAT -> Load Dataset -> Import Scene (objects + cameras + reconstruction for auto-align) ->
Add Object (placed at a perturbed "rough" pose, standing in for the user's drag/rotate) ->
Align (ICP against the reconstruction) -> Save Objects (annotations/<scene>/poses.yaml).

The GUI operators call bpy.context.window.cursor_set(), which does not exist in background
mode, so the addon's v4r_blender_utils functions that the operators wrap are called directly.

Before the annotation, a robustness sweep places each object at increasing random offsets
from the ground-truth pose and reports how often one Align press converges (the addon's ICP
uses a 5.6 mm correspondence distance, so the rough placement has to be close).

Usage: blender --background --python blender_annotate.py -- <dataset.yaml> <scene_id>
       --gt <poses.yaml> [--trans-mm 5] [--rot-deg 5] [--aligns 2] [--seed 1]
"""
import argparse
import sys

import addon_utils
import bpy
import mathutils
import numpy as np
import yaml
from scipy.spatial.transform import Rotation


def perturb(pose, rng, trans_m, rot_deg):
    direction = rng.normal(size=3)
    direction /= np.linalg.norm(direction)
    axis = rng.normal(size=3)
    axis /= np.linalg.norm(axis)
    delta = np.eye(4)
    delta[:3, :3] = Rotation.from_rotvec(np.deg2rad(rot_deg) * axis).as_matrix()
    out = pose.copy()
    out[:3, :3] = delta[:3, :3] @ pose[:3, :3]
    out[:3, 3] = pose[:3, 3] + trans_m * direction
    return out


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="headless 3D-DAT annotation")
    parser.add_argument("dataset")
    parser.add_argument("scene_id")
    parser.add_argument("--gt", required=True,
                        help="ground-truth poses.yaml used only to place the rough initial pose")
    parser.add_argument("--trans-mm", type=float, default=5.0)
    parser.add_argument("--rot-deg", type=float, default=5.0)
    parser.add_argument("--aligns", type=int, default=2,
                        help="Align presses per object (the README suggests repeating Align)")
    parser.add_argument("--sweep", type=str, default="2,5,10,15,20",
                        help="translation offsets in mm for the robustness sweep ('' to skip)")
    parser.add_argument("--sweep-trials", type=int, default=5)
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args(argv)
    rng = np.random.default_rng(args.seed)

    addon_utils.enable("3d-dat", default_set=True, handle_error=None)
    # File > New > 3D-DAT: the app template the addon installs (empty scene, nothing selected)
    bpy.ops.wm.read_homefile(app_template="3D-DAT")
    addon = sys.modules["3d-dat"]
    tool = addon.v4r_annotation_tool
    utils = tool.v4r_blender_utils
    print(f"[blender] addon enabled: {addon.bl_info['name']} {addon.bl_info['version']}")

    # Load Dataset (V4R_OT_load_dataset.execute without the cursor calls)
    reader = addon.v4r.io.SceneFileReader.create(args.dataset)
    tool.SCENE_FILE_READER = reader
    context = bpy.context
    context.scene.v4r_infos.dataset_file = args.dataset
    for sid in reader.scene_ids:
        context.scene.v4r_infos.scene_ids.add().name = sid
    context.scene.v4r_infos.selected_scene_id = args.scene_id
    context.scene.v4r_infos.scene_id = args.scene_id
    print(f"[blender] dataset scenes: {reader.scene_ids}, "
          f"object library: {list(reader.object_library.keys())}")

    # Import Scene (V4R_OT_import_scene.execute without the 3D-view calls)
    utils.load_objects(reader, args.scene_id)
    utils.load_cameras(reader, args.scene_id)
    tool.SCENE_MESH = utils.load_reconstruction(reader, args.scene_id)
    if tool.SCENE_MESH is None:
        print("[blender] ERROR: no reconstruction_align.ply; run scripts/reconstruct.py first")
        sys.exit(2)
    n_cams = len(bpy.data.collections["cameras"].objects)
    print(f"[blender] imported {n_cams} cameras with background images, "
          f"reconstruction with {len(tool.SCENE_MESH.points)} points")

    with open(args.gt) as fp:
        gt = {item["id"]: np.array(item["pose"]).reshape(4, 4) for item in yaml.safe_load(fp)}

    view_layer = context.view_layer

    def place_and_align(obj, pose, presses):
        obj.matrix_world = mathutils.Matrix(pose.tolist())
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        view_layer.objects.active = obj
        view_layer.update()
        for _ in range(presses):
            # Align (V4R_OT_align_object.execute)
            utils.align_current_object(reader, tool.SCENE_MESH)
            view_layer.update()
        return np.array(obj.matrix_world)

    def add(oid):
        utils.add_object(reader, oid)
        return [o for o in bpy.data.collections["objects"].objects if o.get("v4r_id") == oid][-1]

    if args.sweep:
        offsets = [float(v) for v in args.sweep.split(",")]
        print(f"[sweep] one Align press from random offsets (rotation {args.rot_deg} deg), "
              f"{args.sweep_trials} trials each; converged = final translation error < 2 mm")
        for oid, gt_pose in gt.items():
            obj = add(oid)
            row = []
            for off in offsets:
                hits = 0
                for _ in range(args.sweep_trials):
                    rough = perturb(gt_pose, rng, off / 1000.0, args.rot_deg)
                    aligned = place_and_align(obj, rough, 1)
                    hits += np.linalg.norm(aligned[:3, 3] - gt_pose[:3, 3]) < 0.002
                row.append(f"{off:g}mm:{hits}/{args.sweep_trials}")
            print(f"[sweep] {oid:8s} " + "  ".join(row))
            mesh = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.meshes.remove(mesh, do_unlink=True)

    for oid, gt_pose in gt.items():
        # Add Object -> placed at identity by the addon; the "user" drags it near the object
        obj = add(oid)
        rough = perturb(gt_pose, rng, args.trans_mm / 1000.0, args.rot_deg)
        aligned = place_and_align(obj, rough, args.aligns)
        print(f"[blender] {oid}: rough offset {1000 * np.linalg.norm(rough[:3, 3] - gt_pose[:3, 3]):.1f} mm"
              f" -> aligned offset {1000 * np.linalg.norm(aligned[:3, 3] - gt_pose[:3, 3]):.1f} mm")

    # Save Objects (V4R_OT_save_pose.execute)
    utils.save_pose(reader, args.scene_id)
    print("[blender] annotation saved")


if __name__ == "__main__":
    main()
