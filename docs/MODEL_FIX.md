# Forearm overlap and lower-face deformation fix

Blender 5.3 was used in a separate factory-startup background scene to inspect each source object. The original OBJ and textures were not edited.

- root.0/root.1 contain the torso, upper arm, neck and lower face, plus a proximal elbow seam. They are not standalone animated forearms.
- root.3/root.4 are the actual forearms; both move rigidly with the shared clasp root.2.
- root.5/root.6 are the upper heads and stay fixed.
- The body mesh only blends at the local elbow seam. Deformation fades out between source y=0.22 and y=0.36; the entire neck, mouth and jaw are fixed.
- The shared elbow axis is source y=0.02, z=0.04, with pad centers at source x=?0.37.

The previous highest-head-vertex check missed lower-face deformation. The regression now checks the full lateral face region, rigid motion of both forearms, invariant distances between moving forearm samples, and the absence of blended weights above the allowed elbow region.

34 Python tests and 6 3D tests passed. The production Three.js renderer was inspected at 0%, 40%, 75% and 100% progress.

[0%](../tests/model-pose-000.png) / [40%](../tests/model-pose-040.png) / [75%](../tests/model-pose-075.png) / [100%](../tests/model-pose-100.png)
