"""Genererar alla utskriftsfiler (3MF) för dartringen v3.2.
Krav: python3, numpy, scipy, scikit-image.  Kör:  python3 build_all.py  (tar några minuter)
Filerna hamnar i ../3d/ i rätt utskriftsläge."""
import os, zipfile, numpy as np
from parts import *
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '3d')

def write_3mf(path, v, f, name):
    vx = '\n'.join(f'<vertex x="{a:.3f}" y="{b:.3f}" z="{c:.3f}"/>' for a, b, c in v)
    tr = '\n'.join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in f)
    model = ('<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="sv-SE" '
             'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">\n'
             f'<resources><object id="1" type="model" name="{name}"><mesh><vertices>\n{vx}\n</vertices><triangles>\n{tr}\n'
             '</triangles></mesh></object></resources><build><item objectid="1"/></build></model>')
    ct = ('<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', ct); z.writestr('_rels/.rels', rels); z.writestr('3D/3dmodel.model', model)

def best_rot(v):
    best = (1e9, 0)
    for a in np.radians(np.arange(0, 90, 0.5)):
        c, s_ = np.cos(a), np.sin(a); q = v[:, :2] @ np.array([[c, s_], [-s_, c]]); w = (q.max(0) - q.min(0)).max()
        if w < best[0]: best = (w, a)
    c, s_ = np.cos(best[1]), np.sin(best[1]); q = v[:, :2] @ np.array([[c, s_], [-s_, c]]); q -= (q.max(0) + q.min(0)) / 2
    return np.c_[q, v[:, 2]]

def job(name, fn, lo, hi, h, xf=None):
    v, f = mesh(fn, lo, hi, h)
    if xf: v = xf(v)
    v[:, 2] -= v[:, 2].min()
    check(v, f, name); write_3mf(os.path.join(OUT, name + '.3mf'), v, f, name)

if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    xm = R_OUT*np.sin(np.radians(SEG/2)) + 3
    ring_xf = lambda v: best_rot(np.c_[v[:, 0], -v[:, 1], T - v[:, 2]])      # framsidan mot bädden
    job('ring_kamerasegment', lambda X,Y,Z: ringsegment(X,Y,Z,True), (-xm, 244.5*np.cos(np.radians(SEG/2))-2, -DIST), (xm, R_OUT+1, T), 0.45, ring_xf)
    job('ring_slatt_segment', lambda X,Y,Z: ringsegment(X,Y,Z,False), (-xm, 244.5*np.cos(np.radians(SEG/2))-2, -DIST), (xm, R_OUT+1, T), 0.45, ring_xf)
    job('fognyckel', nyckel, (-6,-9,0), (6,9,20), 0.15)
    job('tackpropp', propp, (-4,-12,0), (4,12,5), 0.12)
    job('kamerabas', kamerabas, (-OX_UT,-5,0), (OX_UT,AX_Y+EAR_R2+1,EAR_Z+EAR_R2), 0.25)
    job('kamerahus', kamerahus, (-yb/2,-oh/2,0), (yb/2,oh/2,djup), 0.2)
    job('kamerahus_lock', huslock, (-yb/2,-oh/2,0), (yb/2,oh/2,lock_t), 0.18, lambda v: np.c_[v[:,0], -v[:,1], lock_t - v[:,2]])
