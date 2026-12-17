---
venue: ICRA
year: 2023
repo: markus-suchi__3D-DAT
url: https://github.com/markus-suchi/3D-DAT
commit: 57e1af8
paper: "3D-DAT: 3D-Dataset Annotation Toolkit for Robotic Vision"
languages: Python (Blender addon + Open3D toolkit)
ros: none
upstream_docker: none
replication_files: Dockerfile, docker/run_demo.sh, docker/gen_synthetic_scene.py, docker/blender_annotate.py, docker/evaluate.py
base_image: ubuntu:20.04 (+ Blender 2.92.0 tarball)
gpu_required: "no"
data: synthetic (table-top RGB-D scene rendered at run time; the README's example dataset link on Google Drive returns 404)
demo: synthetic 36-view RGB-D scene -> scripts/reconstruct.py TSDF -> Blender 2.92 addon headless (load dataset, import scene, add objects at rough poses, Align, Save) -> scripts/vis_masks.py masks -> pose/mask error vs ground truth
run_command: docker build -t osrr/markus-suchi__3d-dat:demo . && docker run --rm -e NVIDIA_VISIBLE_DEVICES=void osrr/markus-suchi__3d-dat:demo
result: partial
result_detail: "synthetic scene only (example dataset gone): addon Align from 5 mm / 5 deg rough poses gives ADD 0.54/0.47 mm, ADD-S 1.11 mm (diam 112-138 mm), mask IoU 0.991 over 36 views x 3 objects; one-press Align converges 74/75 from 2-20 mm offsets; NeRF depth (Instant-DexNerf) and GUI not run"
fixes: Blender 2.92 + toolkit in Blender's Python 3.7 with pinned cp37 wheels; scipy added (imported, not in setup.py); trimesh[easy] replaced by its used extras (xxhash has no cp37 wheel); PyOpenGL 3.1.6 over pyrender's 3.1.0 pin for OSMesa (OSMesaCreateContextAttribs); addon operators driven through v4r_blender_utils in background mode (operators call context.window.cursor_set); File > New > 3D-DAT template loaded so the default Cube is not swept into the objects collection
image_size: 2.85 GB
build_minutes: 4
work_minutes: 55
date: "2026-12-17"
---

## Summary

3D-DAT is a Blender 2.92 addon plus a small Open3D/pyrender package (`v4r_dataset_toolkit`) for annotating
6D object poses in multi-view RGB-D recordings: the user drops object meshes roughly into the scene over the
camera images, presses "Align" (ICP of the object model against a TSDF reconstruction of the scene), saves the
poses, and reprojects them into every view to get masks/boxes. Depth can optionally come from a NeRF
(Instant-DexNerf, a CUDA submodule that trains a NeRF per scene).

The README's example dataset (Google Drive) is no longer available (HTTP 404 on both the view and download
URLs), and no other data is published. The replication therefore renders a synthetic table-top scene in the
dataset layout the toolkit expects, with known object poses, and runs the whole non-interactive pipeline on
it with the upstream code unmodified: `scripts/reconstruct.py`, the Blender addon (in `blender --background`,
via the functions its operators call), and `scripts/vis_masks.py`. Auto-align recovers the poses to about
0.5-1 mm and the masks rendered from the saved annotation reach IoU 0.99 against ground truth. Result
`partial`: the paper's own data and its user-study timings/accuracies cannot be checked, the interactive
GUI is not exercised (rough placement is simulated by perturbing the true pose), and the NeRF depth part was
not run (it trains a network per scene and needs the CUDA instant-ngp build).

## Repository

- `__init__.py` (addon entry, installs the `3D-DAT` app template), `blender/v4r_annotation_tool.py`
  (operators/panels), `blender/v4r_blender_utils.py` (bpy work), `blender/cycle_cameras.py`,
  `blender/3D-DAT-single.blend`.
- `v4r_dataset_toolkit/`: `io.py` (dataset reader), `reconstructor.py` (Open3D ScalableTSDFVolume),
  `icp.py`, `autoalign.py` (point-to-plane + 4-scale point-to-point ICP, 5.6 mm correspondence distance),
  `pyrender_wrapper.py` (MSAA off for exact mask colours).
- `scripts/`: `reconstruct.py`, `vis_masks.py`, `vis_annotation.py`, `create_depth_nerf.py`.
- `nerf/instant-DexNerf` git submodule (not checked out in the OSRR clone). No tests, no Docker files.

## Steps

1. Read README, `setup.py`, scripts and addon. Tried the example dataset:
   `curl https://drive.google.com/uc?export=download&id=1S5Y8DAO5bLHSku7jRLE5PrHXpbTEkCS1` -> 404; the
   `/file/d/.../view` page -> 404 "Página no encontrada". GitHub issues (#7, #8) do not give another link.
   Decided on a synthetic scene with ground truth.
2. Dockerfile: `ubuntu:20.04`, Blender 2.92.0 tarball (as tested by the authors), toolkit installed into
   Blender's Python 3.7m as in the README, repo symlinked into `2.92/scripts/addons/3d-dat`, non-root user
   `dat`. Container runs used `--cpus=3`, `-e NVIDIA_VISIBLE_DEVICES=void`; `MAKEFLAGS=-j3` set (nothing is
   compiled).
   - build 1: `configparser==6.0.0` has no py3.7 release -> pinned 5.3.0 (shapely 2.0.1).
   - build 2: `trimesh[easy]` pulls `xxhash` 3.6.1 sdist -> "Failed building wheel for xxhash" (Blender's
     Python has no headers) -> plain `trimesh==3.23.5` plus shapely, mapbox-earcut, networkx, rtree, pillow.
   - scipy added: `reconstructor.py` imports `scipy.spatial.transform` but `setup.py` does not list it.
   - run 1: pyrender OSMesa backend: `ImportError: cannot import name 'OSMesaCreateContextAttribs' from
     'OpenGL.osmesa'` (pyrender pins PyOpenGL 3.1.0) -> install PyOpenGL 3.1.6 afterwards,
     `PYOPENGL_PLATFORM=osmesa`.
3. `docker/gen_synthetic_scene.py`: three meshes in mm (scale 0.001 in the object library: an L-shaped
   extrusion, a 70x45x110 mm box, a 64x90 mm cylinder) on a checkered table, 36 views 0.6 m away on two rings
   (40 and 60 deg elevation), 640x480, uint16 depth in mm with 1 mm Gaussian noise, TUM-format camera poses,
   plus ground-truth poses and visibility masks kept outside the dataset tree.
4. `docker/blender_annotate.py` (run 2): the GUI operators call `bpy.context.window.cursor_set()`, which is
   `None` in background mode, so the script calls the same `v4r_blender_utils` functions the operators wrap
   (`load_objects`, `load_cameras`, `load_reconstruction`, `add_object`, `align_current_object`, `save_pose`).
   First attempt failed in `save_pose` with `KeyError: 'bpy_struct[key]: key "v4r_id" not found'`: in the
   default startup scene the Cube is selected, and `bpy.ops.collection.create(name="objects")` puts the
   selected objects into the new collection. In the GUI the user starts from File > New > 3D-DAT (an empty
   template), so the script now does `bpy.ops.wm.read_homefile(app_template="3D-DAT")` first - no upstream
   change needed.
   In the same run, objects started 15 mm / 10 deg off: box and can aligned to 0.5 mm, the L block ended
   23.9 mm off. The addon's ICP correspondence distance is 1.4 x 4 mm = 5.6 mm, so the rough placement must
   be close; the README says to repeat placement and Align. The demo now places objects 5 mm / 5 deg off and
   presses Align twice, and a sweep reports how often a single press converges from 2-20 mm offsets.
5. `scripts/vis_masks.py -o` renders masks for every view from the saved `poses.yaml`;
   `docker/evaluate.py` computes ADD (ADD-S for the cylinder), translation/rotation error and mask IoU.
   PASS rule: error < 10 % of object diameter for each object and mean IoU > 0.9.
6. Final rebuild with the scripts baked in, run without mounts, outputs in a `mktemp -d` directory: PASS in
   2 min 50 s.

## Result

```
[demo] 2/5 scripts/reconstruct.py (TSDF fusion of the RGB-D views)
Integration: 100%|██████████| 36/36 [00:01<00:00, 31.34it/s]Meshing out
[demo] 3/5 Blender 2.92 addon: load dataset, import scene, add objects, Align, Save
[blender] addon enabled: 3D-DAT - Annotation Plugin (0, 1)
[blender] dataset scenes: ['001'], object library: ['l_block', 'box', 'can']
[blender] imported 36 cameras with background images, reconstruction with 500000 points
[sweep] one Align press from random offsets (rotation 5.0 deg), 5 trials each; converged = final translation error < 2 mm
[sweep] l_block  2mm:5/5  5mm:5/5  10mm:5/5  15mm:5/5  20mm:4/5
[sweep] box      2mm:5/5  5mm:5/5  10mm:5/5  15mm:5/5  20mm:5/5
[sweep] can      2mm:5/5  5mm:5/5  10mm:5/5  15mm:5/5  20mm:5/5
[blender] l_block: rough offset 5.0 mm -> aligned offset 0.6 mm
[blender] box: rough offset 5.0 mm -> aligned offset 0.5 mm
[blender] can: rough offset 5.0 mm -> aligned offset 0.3 mm
[blender] annotation saved
[demo] 4/5 scripts/vis_masks.py (object masks for every view from the annotation)
[demo] 108 mask images written
[demo] 5/5 evaluation against ground truth
[eval] l_block  ADD= 0.54 mm (diam 112 mm, ok), t_err= 0.59 mm, r_err= 0.20 deg, mask IoU mean=0.987 min=0.981 over 36 views
[eval] box      ADD= 0.47 mm (diam 138 mm, ok), t_err= 0.46 mm, r_err= 0.05 deg, mask IoU mean=0.993 min=0.988 over 36 views
[eval] can      ADD-S= 1.11 mm (diam 128 mm, ok), t_err= 0.31 mm, r_err=18.99 deg, mask IoU mean=0.995 min=0.987 over 36 views
[eval] mean mask IoU over all objects/views: 0.991
[demo] RESULT: PASS
```

(The cylinder's rotation error is about its symmetry axis and is meaningless; ADD-S is the metric used.
The previous run with mounted scripts gave the same picture: ADD 0.61/0.40 mm, ADD-S 0.96 mm, IoU 0.991,
sweep 73/75.)

## How to reproduce

```bash
git clone -b osrr-replication https://github.com/OpenSourceRoboticsRepos/markus-suchi__3D-DAT.git
cd markus-suchi__3D-DAT
docker build -t osrr/markus-suchi__3d-dat:demo .
docker run --rm -e NVIDIA_VISIBLE_DEVICES=void osrr/markus-suchi__3d-dat:demo
# keep the generated dataset, reconstruction, annotation and masks:
mkdir -p out && chmod 777 out
docker run --rm -e NVIDIA_VISIBLE_DEVICES=void -e DEMO_OUT=/out -v "$PWD/out:/out" osrr/markus-suchi__3d-dat:demo
# own dataset in the README layout:
docker run --rm -v <data>:/data osrr/markus-suchi__3d-dat:demo \
    blender-python /opt/3d-dat/scripts/reconstruct.py -d /data/dataset.yaml
```

CPU only (OSMesa rendering); `--cpus=3` was used here. The GUI needs X11
(`-e DISPLAY=$DISPLAY -v /tmp/.X11-unix:/tmp/.X11-unix ... blender`, then File > New > 3D-DAT), not tested.

## Limitations / notes

- The authors' example dataset is gone, so nothing in the paper (annotation accuracy on real recordings, user
  study, time per scene) could be compared; only synthetic data with exact camera poses and mild depth noise.
  Real recordings have pose and depth errors that make reconstruction and ICP harder.
- The interactive part (dragging objects, cycling views) is simulated by placing each object at a random
  offset from its true pose. The addon's Align uses a 5.6 mm correspondence distance: in an early run a
  15 mm / 10 deg start sent the L block 23.9 mm away, while 15 mm / 5 deg starts converged 15/15 times; the
  user is expected to place objects closely and repeat Align, as the README says.
- Instant-DexNerf depth generation (`scripts/create_depth_nerf.py`) not run: it trains a NeRF per scene with
  a CUDA instant-ngp build under NVIDIA's licence; the submodule is not in the OSRR clone.
- Results vary slightly between runs (Open3D Poisson-disk sampling in the reconstruction and auto-align is
  not seeded).
- Upstream observations: `setup.py` misses `scipy`; `trimesh[easy]` cannot be installed into Blender 2.92's
  Python 3.7 any more (xxhash sdist); pyrender's PyOpenGL 3.1.0 pin breaks its OSMesa backend; addon
  operators cannot run in `blender --background` (they call `context.window.cursor_set`); with the default
  startup scene, `load_objects` adds the selected Cube into the `objects` collection and `save_pose` then
  fails on the missing `v4r_id` (not an issue when starting from the 3D-DAT template as the README says).
  `scripts/reconstruct.py` has `return none` (lowercase) after the `with` in `load_config` (unreachable).

## Reviewer note (2026-12-17)

Partial is correct: the README's example dataset (Google Drive file 1S5Y8DAO5bLHSku7jRLE5PrHXpbTEkCS1) returns 404 (re-checked today), so the pipeline (TSDF reconstruction, headless Blender addon import and Align, mask export) ran only on our own synthetic scene with known poses, and the "user's rough placement" is a simulated 5 mm / 5° offset. ADD/ADD-S and mask IoU are our metrics on that scene; nothing from the paper was compared, and the Instant-DexNerf depth step was not run (it trains a NeRF per scene). Verified in the source: `blender/v4r_annotation_tool.py` calls `bpy.context.window.cursor_set` (lines 146, 168, 216), which is unavailable in background mode; `v4r_dataset_toolkit/reconstructor.py` imports scipy, which setup.py does not list; `icp.py` sets the correspondence threshold from `voxel_size * 1.4`, consistent with Align needing a close initial pose.
