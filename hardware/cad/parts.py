"""Dartring v3.2 – alla delar som avståndsfunktioner. Mått i mm."""
from lib import *

# ---------- ringen ----------
T = 10.0            # ringens tjocklek (z=0 baksida, z=T framsida)
DIST = 30.0         # avstånd ring–skåpkant
SEG = 60.0          # 6 segment
R_OUT = 290.0
PROFIL = np.array([(290,-DIST),(290,T-2),(288,T),(246,T),(244.5,T-1.5),(244.5,5.5),(246,4),
                   (249.8,-6.3),(248.3,-7.0),(250.5,-8.5),(252,-8.5),(252,0),
                   (277,0),(277,-15),(279,-15),(279,0),(287,0),(287,-DIST)], float)   # inkl. ljuskanal, ribba, krage
POST_R0, POST_R1 = 253.0, 277.0
SLOT_R0, SLOT_R1 = 257.0, 273.0
CB_W = 7.6
BLK_V0, BLK_V1, BLK_S = 254.0, 276.0, 12.0
KEY_W0, KEY_W1, KEY_L, KEY_Z0, KEY_Z1, KEY_CL = 6.0, 10.0, 8.0, -28.0, -8.0, 0.15
BAS_R = 284.5

# ---------- kameran ----------
tol=0.3; pcb=32; hal=27.5; obj=17; dist_h=10; dist_d=5.5; m2=1.8; m3h=3.4
plat=3; vagg=5; inner_b=pcb+1.5; yb=inner_b+2*vagg; ih=pcb+4; tw=2.5; oh=ih+2*tw
djup=24.0; lock_t=2.5; ax_z=9.5
oron_r=8.0
PED_H=28.0; AX_Y=17.5; EAR_Z=PED_H+4+oh/2
OT2=7.0; OX_IN=yb/2+tol; OX_UT=OX_IN+OT2
PED2=(-OX_UT, OX_UT, -3.5, 24.5)
EAR_R2=17.5; LOCK_R=12.0; TILT_MIN, TILT_MAX = -40.0, 10.0; PAN=10.0; CBW=3.8
NUT_D=5.5/np.cos(np.radians(30))+0.35

def key_half(s, v, extra=0.0):
    hw=(KEY_W0+(KEY_W1-KEY_W0)*np.clip(s,0,KEY_L)/KEY_L)/2+extra
    return I(-s, s-(KEY_L+extra), np.abs(v-265.0)-hw)

def ringsegment(X,Y,Z,kamera):
    R=np.hypot(X,Y); a=np.radians(SEG/2)
    wedge=I(X*np.cos(a)-Y*np.sin(a), -X*np.cos(a)-Y*np.sin(a), -Y)
    s=poly_sdf(R,Z,PROFIL)
    for ph in (-22,-6,6,22):                      # kabelhakar
        u,v=frame(X,Y,ph)
        s=U(s, I(np.abs(u)-5, 279-v-0.01, v-282, -15-Z, Z+12, (v-279)-(-12-Z)))
    posts=(-10,10) if kamera else (-15,15)
    for ps in posts:                              # fästpelare
        u,v=frame(X,Y,ps)
        s=U(s, I(rrect2(u,v,0,(POST_R0+POST_R1)/2,16,POST_R1-POST_R0,3), -DIST-Z, Z-0.5))
    for pj in (SEG/2,-SEG/2):                     # fogklossar
        u2,v2=frame(X,Y,pj); sin=(-u2) if pj>0 else u2
        s=U(s, I(-sin, sin-BLK_S, BLK_V0-v2, v2-BLK_V1, -(DIST-2)-Z, Z-0.5))
    s=I(s,wedge)
    cut=[]
    for pj in (SEG/2,-SEG/2):                     # fickor för fognycklar
        u2,v2=frame(X,Y,pj); sin=(-u2) if pj>0 else u2
        cut.append(I(key_half(sin,v2,KEY_CL), KEY_Z0-5.5-Z, Z-(KEY_Z1+0.4)))
    for ps in posts:                              # justerspår + djup försänkning
        u,v=frame(X,Y,ps)
        cut.append(capsule2(u,v,SLOT_R0,SLOT_R1,1.7))
        cut.append(I(capsule2(u,v,SLOT_R0,SLOT_R1,CB_W/2), -(DIST-4)-Z))
    if kamera:
        cut.append(box(X,Y,Z,-6,6,BAS_R-4,BAS_R+2,-2,T+1))                 # kabelgenomföring
        for sx in (-13,13): cut.append(cyl_z(X,Y,Z,sx,BAS_R-14,1.25,2,T+1)) # förborrat för basen
        cut.append(I(np.abs(X)-20, 286-Y, Y-291, -DIST-1-Z, Z+12))         # kabelutgång i kragen
    return D(s,*cut)

def nyckel(X,Y,Z):
    s=np.abs(Y); hw=(KEY_W0+(KEY_W1-KEY_W0)*np.clip(s,0,KEY_L)/KEY_L)/2
    return I(np.abs(X)-hw, s-KEY_L, -Z, Z-(KEY_Z1-KEY_Z0-0.6))

def propp(X,Y,Z):
    L=SLOT_R1-SLOT_R0; c=capsule2(X,Y,-L/2,L/2,CB_W/2-0.15)
    return I(c, -Z, Z-5, c+0.8-(5-Z))

def lock_path(rad):
    def f(Y,Z):
        out=None
        for a in np.radians(np.linspace(TILT_MIN-3, TILT_MAX+3, 40)):
            d=np.hypot(Y-(AX_Y-LOCK_R*np.cos(a)), Z-(EAR_Z-LOCK_R*np.sin(a)))-rad
            out=d if out is None else np.minimum(out,d)
        return out
    return f

def kamerabas(X,Y,Z):
    base2=rrect2(X,Y,0,(PED2[2]+PED2[3])/2,PED2[1]-PED2[0],PED2[3]-PED2[2],6)
    s=I(base2,-Z,Z-PED_H,(base2+1.5)+(Z-PED_H))
    for sx in (-1,1):
        x0,x1=(OX_IN,OX_UT) if sx>0 else (-OX_UT,-OX_IN)
        w=np.where(Z<PED_H+12, oron_r+5*(1-np.clip((Z-PED_H)/12,0,1)), oron_r)
        ear=U(I(np.abs(Y-AX_Y)-w, x0-X, X-x1, PED_H-1-Z, Z-EAR_Z), cyl_x(X,Y,Z,AX_Y,EAR_Z,EAR_R2,x0,x1))
        xin=(OX_IN-X) if sx>0 else (X+OX_IN)
        fil=I(np.abs(Y-AX_Y)-(oron_r+3), -xin, xin-5, PED_H-1-Z, (Z-PED_H)+xin-5)
        s=U(U(s,ear),fil)
    cut=[cyl_x(X,Y,Z,AX_Y,EAR_Z,m3h/2,-60,60), box(X,Y,Z,-6,6,-2,4,-1,PED_H+1)]
    lp_t, lp_c = lock_path(1.7), lock_path(CBW)
    for sx in (-1,1):
        xo=OX_UT if sx>0 else -OX_UT
        xa,xb=(xo-2.5,xo+1) if sx>0 else (xo-1,xo+2.5)
        cut.append(cyl_x(X,Y,Z,AX_Y,EAR_Z,CBW,xa,xb))
        x0,x1=(OX_IN-1,OX_UT+1) if sx>0 else (-OX_UT-1,-OX_IN+1)
        cut.append(I(lp_t(Y,Z), x0-X, X-x1))
        cut.append(I(lp_c(Y,Z), xa-X, X-xb))
    for sx in (-1,1):                             # bågslitsar för vridning ±10°
        def arcxy(rad, z0, z1, sx=sx):
            out=None
            for a in np.radians(np.linspace(-PAN, PAN, 30)):
                ang=(0 if sx>0 else np.pi)+a
                d=np.hypot(X-13*np.cos(ang), Y-(14+13*np.sin(ang)))-rad
                out=d if out is None else np.minimum(out,d)
            return I(out, z0-Z, Z-z1)
        cut += [arcxy(1.7,-1,60), arcxy(CBW,4,60)]
    return D(s,*cut)

def kamerahus(X,Y,Z):
    outer=rrect2(X,Y,0,0,yb,oh,4.5)
    s=I(outer, -Z, Z-djup, (outer+1.5)-Z)
    s=D(s, I(rrect2(X,Y,0,0,inner_b,ih,1.0), plat-Z, Z-djup-1))
    for x in (-1,1):
        for y in (-1,1): s=U(s, cyl_z(X,Y,Z,x*hal/2,y*hal/2,dist_d/2,0,plat+dist_h))
    cut=[I(rrect2(X,Y,0,0,obj,obj,2), -1-Z, Z-plat-1),
         box(X,Y,Z,-15,15,-oh/2-1,-ih/2+0.5,plat+dist_h,djup+1)]
    af=NUT_D*np.cos(np.radians(30))/2
    for hz in (ax_z, ax_z+LOCK_R):
        cut.append(cyl_x(X,Y,Z,0,hz,m3h/2,-60,60))
        for sx in (-1,1):
            xi=sx*inner_b/2
            hexd=I(*[np.abs(Y*np.cos(a)+(Z-hz)*np.sin(a))-af for a in np.radians([0,60,120])])
            cut.append(I(hexd, (xi-0.5-X) if sx>0 else (X-xi-0.5), (X-(xi+2.6)) if sx>0 else ((xi-2.6)-X)))
    for x in (-1,1):
        for y in (-1,1): cut.append(cyl_z(X,Y,Z,x*hal/2,y*hal/2,m2/2,-1,plat+dist_h+1))
        for y in (-12,12): cut.append(cyl_z(X,Y,Z,x*(inner_b/2+vagg/2),y,m2/2,djup-6,djup+1))
    return D(s,*cut)

def huslock(X,Y,Z):
    outer=rrect2(X,Y,0,0,yb,oh,4.5)
    s=I(outer, -Z, Z-lock_t, (outer+1.0)-(lock_t-Z))
    cut=[]
    for x in (-1,1):
        for y in (-12,12):
            cut.append(cyl_z(X,Y,Z,x*(inner_b/2+vagg/2),y,1.2,-1,5))
            cut.append(cone_z(X,Y,Z,x*(inner_b/2+vagg/2),y,1.2,2.2,lock_t-1.0,lock_t+0.01))
    return D(s,*cut)
