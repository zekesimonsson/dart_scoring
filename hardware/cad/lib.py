"""Små verktyg för att bygga 3D-modeller som avståndsfunktioner (SDF) och göra mesh av dem."""
import numpy as np
from skimage.measure import marching_cubes
U = np.minimum
def I(*a):
    r = a[0]
    for b in a[1:]: r = np.maximum(r, b)
    return r
def D(a, *b):
    for x in b: a = np.maximum(a, -x)
    return a
def box(X,Y,Z,x0,x1,y0,y1,z0,z1): return I(x0-X,X-x1,y0-Y,Y-y1,z0-Z,Z-z1)
def cyl_z(X,Y,Z,cx,cy,r,z0,z1): return I(np.hypot(X-cx,Y-cy)-r,z0-Z,Z-z1)
def cyl_x(X,Y,Z,cy,cz,r,x0,x1): return I(np.hypot(Y-cy,Z-cz)-r,x0-X,X-x1)
def cone_z(X,Y,Z,cx,cy,r0,r1,z0,z1):
    rz = r0+(r1-r0)*(Z-z0)/(z1-z0); return I((np.hypot(X-cx,Y-cy)-rz)*0.7,z0-Z,Z-z1)
def rrect2(X,Y,cx,cy,l,b,r):
    qx=np.abs(X-cx)-(l/2-r); qy=np.abs(Y-cy)-(b/2-r)
    return np.hypot(np.maximum(qx,0),np.maximum(qy,0))+np.minimum(np.maximum(qx,qy),0)-r
def capsule2(u,v,v0,v1,r): return np.hypot(u,np.maximum(np.maximum(v-v1,v0-v),0))-r
def poly_sdf(px,pz,V):
    d=np.full(px.shape,np.inf); s=np.ones(px.shape)
    for i in range(len(V)):
        a,b=V[i],V[i-1]; e=b-a; wx,wz=px-a[0],pz-a[1]
        t=np.clip((wx*e[0]+wz*e[1])/(e@e),0,1)
        d=np.minimum(d,(wx-e[0]*t)**2+(wz-e[1]*t)**2)
        c1=pz>=a[1]; c2=pz<b[1]; c3=e[0]*wz>e[1]*wx
        s=np.where((c1&c2&c3)|(~c1&~c2&~c3),-s,s)
    return s*np.sqrt(d)
def frame(X,Y,phi):
    p=np.radians(phi); return X*np.cos(p)-Y*np.sin(p), X*np.sin(p)+Y*np.cos(p)
def clean(v,f):
    u,inv=np.unique(v.astype(np.float32),axis=0,return_inverse=True); f=inv.reshape(-1)[f]
    f=f[(f[:,0]!=f[:,1])&(f[:,1]!=f[:,2])&(f[:,0]!=f[:,2])]
    _,k=np.unique(np.sort(f,1),axis=0,return_index=True); return u.astype(np.float64), f[np.sort(k)]
def mesh(fn,lo,hi,h):
    lo=np.array(lo,float)-1+h*0.3711; hi=np.array(hi,float)+1
    n=np.ceil((hi-lo)/h).astype(int)+1; xs,ys,zs=[lo[i]+np.arange(n[i])*h for i in range(3)]
    vol=np.empty(n,np.float32); Yg,Zg=np.meshgrid(ys,zs,indexing='ij')
    for i,x in enumerate(xs): vol[i]=fn(np.full_like(Yg,x),Yg,Zg)
    v,f,_,_=marching_cubes(-vol,0.0,spacing=(h,h,h)); return clean(v+lo,f[:,::-1].copy())
def check(v,f,name):
    e=np.sort(np.vstack([f[:,[0,1]],f[:,[1,2]],f[:,[2,0]]]),1); _,c=np.unique(e,axis=0,return_counts=True)
    print(f'{name}: {len(f)} trianglar, felaktiga kanter: {(c!=2).sum()}, mått {np.round(v.max(0)-v.min(0),1)} mm')
