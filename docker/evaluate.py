"""Compare a 3D-DAT annotation with the synthetic ground truth.

Pose error: ADD (mean model-point distance) for asymmetric objects, ADD-S (closest point)
for the rotationally symmetric can; an annotation is correct if the error is below 10 % of
the object diameter (BOP / LINEMOD criterion).
Mask error: IoU between the masks scripts/vis_masks.py rendered from the annotation and the
ground-truth visibility masks, over all views where the object is visible.

Usage: python evaluate.py <dataset.yaml> <scene_id> <gt_dir> <mask_dir>
Prints one line per object and "[demo] RESULT: PASS|FAIL".
"""
import argparse
import glob
import os
import sys

import cv2
import numpy as np
import yaml
from scipy.spatial import cKDTree

import v4r_dataset_toolkit as v4r

SYMMETRIC = {"can"}


def load_poses(path):
    with open(path) as fp:
        return [(item["id"], np.array(item["pose"]).reshape(4, 4)) for item in yaml.safe_load(fp)]


def transform(points, pose):
    return points @ pose[:3, :3].T + pose[:3, 3]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dataset")
    parser.add_argument("scene_id")
    parser.add_argument("gt_dir")
    parser.add_argument("mask_dir")
    args = parser.parse_args()

    reader = v4r.io.SceneFileReader.create(args.dataset)
    annotated = load_poses(os.path.join(reader.annotation_dir, args.scene_id,
                                        reader.object_pose_file))
    gt = dict(load_poses(os.path.join(args.gt_dir, args.scene_id, "poses.yaml")))
    rgb_names = [os.path.basename(p) for p in reader.get_images_rgb_path(args.scene_id)]

    ok = len(annotated) == len(gt)
    print(f"[eval] {len(annotated)} annotated objects, {len(gt)} ground-truth objects")
    ious_all = []
    for idx, (oid, pose) in enumerate(annotated):
        mesh = reader.object_library[oid].mesh.as_o3d()
        pts = np.asarray(mesh.sample_points_uniformly(5000).points)
        diameter = np.linalg.norm(pts.max(0) - pts.min(0))
        est, ref = transform(pts, pose), transform(pts, gt[oid])
        if oid in SYMMETRIC:
            err = cKDTree(est).query(ref)[0].mean()
            metric = "ADD-S"
        else:
            err = np.linalg.norm(est - ref, axis=1).mean()
            metric = "ADD"
        t_err = np.linalg.norm(pose[:3, 3] - gt[oid][:3, 3])
        cos = np.clip((np.trace(pose[:3, :3].T @ gt[oid][:3, :3]) - 1) / 2, -1, 1)
        r_err = np.degrees(np.arccos(cos))

        ious = []
        for name in rgb_names:
            gt_mask = cv2.imread(os.path.join(args.gt_dir, args.scene_id, "masks",
                                              f"{oid}_{name}"), cv2.IMREAD_GRAYSCALE) > 0
            files = glob.glob(os.path.join(args.mask_dir, f"*_{idx:03d}_{name}"))
            if not gt_mask.any() or not files:
                continue
            pred = cv2.imread(files[0], cv2.IMREAD_GRAYSCALE) > 0
            ious.append((pred & gt_mask).sum() / (pred | gt_mask).sum())
        ious_all.extend(ious)
        good = err < 0.1 * diameter
        ok &= bool(good) and len(ious) > 0
        print(f"[eval] {oid:8s} {metric}={1000 * err:5.2f} mm (diam {1000 * diameter:.0f} mm, "
              f"{'ok' if good else 'too large'}), t_err={1000 * t_err:5.2f} mm, "
              f"r_err={r_err:5.2f} deg, mask IoU mean={np.mean(ious) if ious else 0:.3f} "
              f"min={np.min(ious) if ious else 0:.3f} over {len(ious)} views")

    mean_iou = float(np.mean(ious_all)) if ious_all else 0.0
    ok &= mean_iou > 0.9
    print(f"[eval] mean mask IoU over all objects/views: {mean_iou:.3f}")
    print(f"[demo] RESULT: {'PASS' if ok else 'FAIL'}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
