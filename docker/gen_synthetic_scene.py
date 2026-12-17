"""Render a synthetic table-top RGB-D scene in the 3D-DAT dataset layout.

Writes, below the output directory:
  dataset.yaml                         dataset config (README format)
  objects/object_library.yaml          three meshes (PLY in millimetres, scale 0.001)
  scenes/camera.yaml                   intrinsics
  scenes/001/rgb/*.png, depth/*.png    RGB and depth (uint16, mm) per view
  scenes/001/groundtruth_handeye.txt   camera-to-world poses, "id tx ty tz qx qy qz qw"
  groundtruth/001/poses.yaml           ground-truth object poses (hidden from the toolkit)
  groundtruth/001/masks/*.png          ground-truth per-object visibility masks

Usage: python gen_synthetic_scene.py <out_dir> [--views N] [--seed S]
"""
import argparse
import os

import cv2
import numpy as np
import pyrender
import trimesh
import yaml
from scipy.spatial.transform import Rotation
from shapely.geometry import Polygon

WIDTH, HEIGHT = 640, 480
FX = FY = 600.0
CX, CY = 319.5, 239.5
# OpenCV camera (x right, y down, z forward) -> OpenGL camera (y up, z backward)
CV_TO_GL = np.diag([1.0, -1.0, -1.0, 1.0])


def make_objects():
    """Three object meshes in millimetres, origin at the base centre."""
    l_shape = Polygon([(-40, -30), (40, -30), (40, -5), (-15, -5), (-15, 30), (-40, 30)])
    l_mesh = trimesh.creation.extrude_polygon(l_shape, height=50.0)
    box = trimesh.creation.box(extents=[70.0, 45.0, 110.0])
    box.apply_translation([0, 0, 55.0])
    cyl = trimesh.creation.cylinder(radius=32.0, height=90.0, sections=48)
    cyl.apply_translation([0, 0, 45.0])
    return [
        ("l_block", "L block", l_mesh, [220, 60, 40]),
        ("box", "tall box", box, [40, 120, 220]),
        ("can", "can", cyl, [60, 180, 70]),
    ]


def colored(mesh, rgb, rng, jitter=25):
    mesh = mesh.copy()
    n = len(mesh.vertices)
    cols = np.clip(np.array(rgb)[None, :] + rng.integers(-jitter, jitter, (n, 3)), 0, 255)
    mesh.visual.vertex_colors = np.hstack([cols, np.full((n, 1), 255)]).astype(np.uint8)
    return mesh


def table_mesh(rng):
    # 0.9 x 0.9 m table top, z = 0 is the surface; checker colours give texture
    tiles = []
    n, size = 9, 0.1
    for i in range(n):
        for j in range(n):
            tile = trimesh.creation.box(extents=[size, size, 0.02])
            tile.apply_translation([(i - n / 2 + 0.5) * size, (j - n / 2 + 0.5) * size, -0.01])
            base = 200 if (i + j) % 2 == 0 else 120
            tiles.append(colored(tile, [base, base - 20, base - 50], rng, 10))
    return trimesh.util.concatenate(tiles)


def look_at(eye, target=np.zeros(3), up=np.array([0, 0, 1.0])):
    """Camera-to-world transform in the OpenCV convention."""
    z = target - eye
    z /= np.linalg.norm(z)
    x = np.cross(z, up)
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    tf = np.eye(4)
    tf[:3, 0], tf[:3, 1], tf[:3, 2], tf[:3, 3] = x, y, z, eye
    return tf


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out_dir")
    parser.add_argument("--views", type=int, default=36)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    rng = np.random.default_rng(args.seed)
    out = args.out_dir
    scene_id = "001"
    for sub in ["objects", f"scenes/{scene_id}/rgb", f"scenes/{scene_id}/depth",
                f"groundtruth/{scene_id}/masks"]:
        os.makedirs(os.path.join(out, sub), exist_ok=True)

    # --- object library -------------------------------------------------------
    objects = make_objects()
    library = []
    for oid, name, mesh_mm, rgb in objects:
        os.makedirs(os.path.join(out, "objects", oid), exist_ok=True)
        colored(mesh_mm, rgb, rng).export(os.path.join(out, "objects", oid, f"{oid}.ply"))
        library.append({"id": oid, "name": name, "mesh": f"{oid}/{oid}.ply", "class": "synthetic",
                        "description": "synthetic replication object", "color": rgb,
                        "scale": 0.001})
    with open(os.path.join(out, "objects", "object_library.yaml"), "w") as fp:
        yaml.safe_dump(library, fp, sort_keys=False)

    # --- object poses on the table ----------------------------------------------
    places = [(-0.10, -0.06), (0.09, -0.05), (0.0, 0.11)]
    gt = []
    for (oid, _, _, _), (px, py) in zip(objects, places):
        pose = np.eye(4)
        pose[:3, :3] = Rotation.from_euler("z", rng.uniform(0, 360), degrees=True).as_matrix()
        pose[:3, 3] = [px, py, 0.0]
        gt.append({"id": oid, "pose": pose.flatten().tolist()})
    with open(os.path.join(out, "groundtruth", scene_id, "poses.yaml"), "w") as fp:
        yaml.safe_dump(gt, fp)

    # --- configs ------------------------------------------------------------------
    with open(os.path.join(out, "scenes", "camera.yaml"), "w") as fp:
        yaml.safe_dump({"name": "synthetic", "image_width": WIDTH, "image_height": HEIGHT,
                        "camera_matrix": [FX, 0, CX, 0, FY, CY, 0, 0, 1]}, fp)
    dataset = {
        "General": {"scenes_dir": "scenes", "rgb_dir": "rgb", "depth_dir": "depth",
                    "camera_intrinsics_file": "camera.yaml",
                    "camera_pose_file": "groundtruth_handeye.txt",
                    "object_library_file": "objects/object_library.yaml",
                    "annotation_dir": "annotations", "object_pose_file": "poses.yaml",
                    "reconstruction_dir": "reconstructions"},
        "Reconstruction": {"debug_mode": False, "max_depth": 1.3, "voxel_size": 0.004,
                           "tsdf_cubic_size": 1.5, "icp_method": "color",
                           "icp_refinement": False, "save_refined": True, "sdf_trunc": 0.018,
                           "triangles": 100000, "simplify": False, "cluster": False},
    }
    with open(os.path.join(out, "dataset.yaml"), "w") as fp:
        yaml.safe_dump(dataset, fp, sort_keys=False)

    # --- render -------------------------------------------------------------------
    scene = pyrender.Scene(bg_color=[0, 0, 0, 0], ambient_light=[0.35, 0.35, 0.35])
    scene.add(pyrender.Mesh.from_trimesh(table_mesh(rng), smooth=False))
    obj_nodes = []
    for (oid, _, mesh_mm, rgb), item in zip(objects, gt):
        mesh_m = colored(mesh_mm, rgb, rng)
        mesh_m.apply_scale(0.001)
        node = scene.add(pyrender.Mesh.from_trimesh(mesh_m, smooth=False),
                         pose=np.array(item["pose"]).reshape(4, 4))
        obj_nodes.append(node)
    cam = pyrender.IntrinsicsCamera(FX, FY, CX, CY, znear=0.05, zfar=3.0)
    cam_node = scene.add(cam)
    light_node = scene.add(pyrender.DirectionalLight(color=np.ones(3), intensity=3.0))
    renderer = pyrender.OffscreenRenderer(WIDTH, HEIGHT)

    lines = []
    for k in range(args.views):
        ring = k % 2
        elev = np.deg2rad(40 if ring == 0 else 60)
        azim = 2 * np.pi * k / args.views
        radius = 0.6
        eye = radius * np.array([np.cos(elev) * np.cos(azim), np.cos(elev) * np.sin(azim),
                                 np.sin(elev)])
        cam_tf = look_at(eye, target=np.array([0.0, 0.0, 0.04]))
        scene.set_pose(cam_node, cam_tf @ CV_TO_GL)
        scene.set_pose(light_node, cam_tf @ CV_TO_GL)
        color, depth = renderer.render(scene)
        noisy = depth + rng.normal(0, 0.001, depth.shape) * (depth > 0)
        depth_mm = np.clip(np.round(noisy * 1000.0), 0, 65535).astype(np.uint16)
        fname = f"{k + 1:06d}.png"
        cv2.imwrite(os.path.join(out, "scenes", scene_id, "rgb", fname),
                    cv2.cvtColor(color, cv2.COLOR_RGB2BGR))
        cv2.imwrite(os.path.join(out, "scenes", scene_id, "depth", fname), depth_mm)
        # ground-truth visibility masks: object pixels whose depth equals the full-scene depth
        for idx, node in enumerate(obj_nodes):
            hidden = [n for n in scene.mesh_nodes if n is not node]
            for n in hidden:
                n.mesh.is_visible = False
            obj_depth = renderer.render(scene, flags=pyrender.RenderFlags.DEPTH_ONLY)
            for n in hidden:
                n.mesh.is_visible = True
            mask = (obj_depth > 0) & (np.abs(obj_depth - depth) < 1e-4)
            cv2.imwrite(os.path.join(out, "groundtruth", scene_id, "masks",
                                     f"{objects[idx][0]}_{fname}"), mask.astype(np.uint8) * 255)
        quat = Rotation.from_matrix(cam_tf[:3, :3]).as_quat()  # x, y, z, w
        lines.append(" ".join([str(k)] + [f"{v:.8f}" for v in np.concatenate([cam_tf[:3, 3], quat])]))
    renderer.delete()
    with open(os.path.join(out, "scenes", scene_id, "groundtruth_handeye.txt"), "w") as fp:
        fp.write("\n".join(lines) + "\n")
    print(f"[gen] wrote {args.views} RGB-D views, {len(objects)} objects to {out}")


if __name__ == "__main__":
    main()
