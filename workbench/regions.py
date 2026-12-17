"""Conservative blocks in the desk's registered head coordinates (front x, depth, row)."""
import math

# Bounds include a transition zone. Only a declared brush gets a hard boundary.
BOXES={
    'nose':(-31,31,48,115,398,465),
    'nose_base':(-24,24,55,106,439,465),
    'mouth':(-46,46,60,125,461,506),
    'cheek.L':(32,100,95,198,414,509),
    'cheek.R':(-100,-32,95,198,414,509),
    'jaw':(-98,98,86,215,441,540),
    'eyes':(-105,105,65,177,322,423),
}

# Parts to keep still during a single-area pass. Some lie inside the brush box.
PROTECT={
    'jaw':('eyes','nose','mouth','front_cheeks','chin_core'),
    'nose_base':('mouth','eyes'),
    'nose':('mouth',),
    'mouth':('nose_base','eyes'),
    'eyes':('nose_base','mouth'),
    'cheek.L':('mouth','nose','eyes'),
    'cheek.R':('mouth','nose','eyes'),
}
PROTECTED_NAMES=set(BOXES)|{'front_cheeks','chin_core'}


def check_stroke(focus,path,radius,symmetry='none',curve=False):
    if focus not in BOXES or not path or not math.isfinite(radius) or radius<=0:
        raise ValueError('Expected one known focus, a path and a positive radius')
    box=BOXES[focus]
    if curve and len(path)>2:
        raise ValueError('Use a straight polyline for a bounded stroke')
    if symmetry!='none':
        axis=('x','y','z').index(symmetry)
        path=path+[[(-v if i==axis else v) for i,v in enumerate(point)] for point in path]
    # A surface brush can project the centre by up to one radius, then travel
    # another radius along the surface. Bound both, including mirrored samples.
    r=2*radius*1430
    for x,y,z in path:
        for i,v in enumerate((1430*x,303.5+1430*y,394.5-1430*z)):
            if not box[2*i]+r<=v<=box[2*i+1]-r:
                raise ValueError('Stroke reaches outside '+focus+'. Reduce radius or reposition it.')
