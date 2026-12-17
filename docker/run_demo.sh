#!/bin/bash
# Headless 3D-DAT demo: synthetic RGB-D scene -> reconstruction -> Blender addon
# annotation with auto-align -> object masks -> evaluation against ground truth.
# Outputs go to $DEMO_OUT (default: a new temporary directory).
set -eo pipefail

REPO=/opt/3d-dat
PY=blender-python
OUT="${DEMO_OUT:-$(mktemp -d -t 3ddat_demo.XXXXXX)}"
DATA="$OUT/dataset"
SCENE=001
mkdir -p "$DATA" "$OUT/masks"
echo "[demo] output directory: $OUT"

finish() {
    status=$?
    if [ $status -ne 0 ]; then
        echo "[demo] RESULT: FAIL (step exited with status $status)"
    fi
}
trap finish EXIT

echo "[demo] 1/5 rendering synthetic table-top scene"
$PY "$REPO/docker/gen_synthetic_scene.py" "$DATA" --views "${DEMO_VIEWS:-36}"
# ground truth is kept outside the dataset tree so the toolkit never sees it
rm -rf "$OUT/groundtruth"
mv "$DATA/groundtruth" "$OUT/groundtruth"

echo "[demo] 2/5 scripts/reconstruct.py (TSDF fusion of the RGB-D views)"
$PY "$REPO/scripts/reconstruct.py" -d "$DATA/dataset.yaml" --scene_id "$SCENE"
ls -l "$DATA/reconstructions/$SCENE"

echo "[demo] 3/5 Blender 2.92 addon: load dataset, import scene, add objects, Align, Save"
blender --background --python-exit-code 1 --python "$REPO/docker/blender_annotate.py" -- \
    "$DATA/dataset.yaml" "$SCENE" --gt "$OUT/groundtruth/$SCENE/poses.yaml"
head -20 "$DATA/annotations/$SCENE/poses.yaml"

echo "[demo] 4/5 scripts/vis_masks.py (object masks for every view from the annotation)"
$PY "$REPO/scripts/vis_masks.py" -d "$DATA/dataset.yaml" -s "$SCENE" -o "$OUT/masks"
echo "[demo] $(find "$OUT/masks" -name '*.png' | wc -l) mask images written"

echo "[demo] 5/5 evaluation against ground truth"
trap - EXIT
$PY "$REPO/docker/evaluate.py" "$DATA/dataset.yaml" "$SCENE" "$OUT/groundtruth" "$OUT/masks"
