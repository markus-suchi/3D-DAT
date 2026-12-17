# 3D-DAT (ICRA 2023) - headless replication image.
#
# Installs Blender 2.92 (the version the authors tested), installs the v4r_dataset_toolkit
# package into Blender's bundled Python 3.7 exactly as the README describes, and links the
# repository into Blender's addon folder as the "3d-dat" addon.
#
# Build:   docker build -t 3d-dat .
#
# Run the self-terminating headless demo (CPU only, no download, ~2-4 min):
#          docker run --rm 3d-dat
#   1. renders a synthetic table-top RGB-D scene (36 views, 3 object meshes, known poses)
#      in the dataset layout the toolkit expects (docker/gen_synthetic_scene.py),
#   2. scripts/reconstruct.py builds the TSDF reconstruction used by auto-align,
#   3. Blender runs the annotation addon in background mode: loads the dataset and the
#      scene cameras, adds each object at a perturbed "rough" pose, runs the addon's Align
#      (ICP against the reconstruction) and saves poses.yaml (docker/blender_annotate.py),
#   4. scripts/vis_masks.py renders per-view object masks from the saved annotation,
#   5. docker/evaluate.py compares poses and masks with the ground truth and prints
#      "[demo] RESULT: PASS|FAIL".
#   Outputs go to $DEMO_OUT (default: a fresh temporary directory); mount a volume to keep them:
#          docker run --rm -e DEMO_OUT=/out -v "$PWD/out:/out" 3d-dat
#
# Own dataset (dataset.yaml layout from the README):
#          docker run --rm -v /path/to/dataset:/data 3d-dat \
#              blender-python /opt/3d-dat/scripts/reconstruct.py -d /data/dataset.yaml
#
# The interactive annotation GUI needs a display:
#          xhost +local:docker
#          docker run --rm -it -e DISPLAY=$DISPLAY -v /tmp/.X11-unix:/tmp/.X11-unix 3d-dat blender
#
# Not included: the optional Instant-DexNerf depth generator (git submodule, CUDA build of
# NVIDIA instant-ngp under NVIDIA's licence; it trains a NeRF per scene).

FROM ubuntu:20.04

ARG BLENDER_VERSION=2.92.0
ARG BLENDER_SERIES=2.92

ENV DEBIAN_FRONTEND=noninteractive \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MAKEFLAGS=-j3 \
    PYOPENGL_PLATFORM=osmesa

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates curl xz-utils \
        libx11-6 libxi6 libxxf86vm1 libxfixes3 libxrender1 libxkbcommon0 libsm6 libice6 \
        libgl1 libglu1-mesa libegl1 libosmesa6 libgomp1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Blender 2.92 with its bundled Python 3.7
RUN curl -fsSL "https://download.blender.org/release/Blender${BLENDER_SERIES}/blender-${BLENDER_VERSION}-linux64.tar.xz" \
        | tar -xJ -C /opt \
    && mv "/opt/blender-${BLENDER_VERSION}-linux64" /opt/blender \
    && ln -s /opt/blender/blender /usr/local/bin/blender \
    && ln -s "/opt/blender/${BLENDER_SERIES}/python/bin/python3.7m" /usr/local/bin/blender-python

# Toolkit dependencies (setup.py list) plus scipy, which v4r_dataset_toolkit/reconstructor.py
# imports but setup.py does not declare. Versions pinned to releases with Python 3.7 wheels;
# pyrender pins PyOpenGL 3.1.0, whose OpenGL.osmesa lacks OSMesaCreateContextAttribs that
# pyrender's OSMesa (headless CPU) backend calls, so 3.1.6 is installed over it. trimesh[easy] is
# replaced by the extras actually used (its xxhash dependency has no cp37 wheel any more and
# Blender's Python ships without headers to compile it).
RUN blender-python -m ensurepip \
    && blender-python -m pip install --upgrade "pip<24" "setuptools<68" wheel \
    && blender-python -m pip install \
        "numpy==1.21.6" "scipy==1.7.3" "open3d==0.17.0" "opencv-python-headless==4.8.1.78" \
        "trimesh==3.23.5" "shapely==2.0.1" "mapbox-earcut==1.0.1" "networkx==2.6.3" \
        "rtree==1.0.1" "pillow==9.5.0" "pyrender==0.1.45" "PyOpenGL==3.1.0" "pyglet==1.5.21" \
        "matplotlib==3.5.3" "pyyaml==6.0.1" "tqdm==4.66.1" "configparser==5.3.0" \
    && blender-python -m pip install "PyOpenGL==3.1.6"

COPY . /opt/3d-dat
# Install the toolkit (deps above already satisfy setup.py; the headless OpenCV wheel stands in
# for opencv-python) and register the repository as the Blender addon "3d-dat".
RUN blender-python -m pip install --no-deps /opt/3d-dat \
    && ln -s /opt/3d-dat "/opt/blender/${BLENDER_SERIES}/scripts/addons/3d-dat" \
    && mkdir -p "/opt/blender/${BLENDER_SERIES}/scripts/startup/bl_app_templates_system" \
    && chmod -R a+rwX "/opt/blender/${BLENDER_SERIES}/scripts/startup/bl_app_templates_system" \
    && chmod +x /opt/3d-dat/docker/run_demo.sh \
    && useradd -m -u 1000 dat

USER dat
WORKDIR /home/dat
CMD ["/opt/3d-dat/docker/run_demo.sh"]
