"""Small counterexamples for the pilot, no production data required."""
from mathutils import Matrix, Vector
import numpy as np

# A uniform miniature transform is well conditioned even if its determinant
# would put it below an absolute degeneracy threshold.
linear = np.eye(3)*1e-8
assert abs(np.linalg.det(linear)) < 1e-12
assert np.linalg.cond(linear) == 1
assert np.allclose(linear @ [1e9,0,0], [10,0,0])

# A child rotating below a non-uniformly scaled parent acquires shear.
# A flat FBX bone with a single translation, rotation and scale loses it.
parent = Matrix.Diagonal((1.5,1.,1.,1.))
pose = parent @ Matrix.Rotation(.7,4,"Z")
baked = Matrix.LocRotScale(*pose.decompose())
tip = Vector((0,1,0))
error_cm = ((pose @ tip)-(baked @ tip)).length*100
assert error_cm > 1
print("Single TRS error (cm)",error_cm)
