#!/usr/bin/env python3
"""Welded closed rounded boxes with EXACT N chords per 90-degree fillet.

Surface is the Minkowski sum of an inset cube and a radius-r sphere.
Six planar faces, twelve cylindrical edge strips and eight spherical corner
patches are meshed independently and welded by exact geometric coordinates.
The quarter-circle is sampled at N intervals on each edge strip/corner edge;
unlike the Stage 1 audit generator, N here is the ACTUAL fillet count.
"""
import argparse
import math
from pathlib import Path


def make_rounded_box(segments, half=5., radius=1.2, rotated=False,
                     triangulation=0, scale=1., mirrored=False):
    if segments < 1: raise ValueError('segments must be >= 1')
    half_dims=tuple(float(half) for _ in range(3)) if isinstance(half,(int,float)) else tuple(half)
    if len(half_dims)!=3 or min(half_dims)<=radius: raise ValueError("all half extents must exceed radius")
    inner=tuple(v-radius for v in half_dims)
    vertices=[]; tris=[]; lookup={}

    def vertex(p):
        p=tuple(p)
        key=tuple(round(c, 12) for c in p)
        if key not in lookup:
            lookup[key]=len(vertices)+1
            vertices.append(p)
        return lookup[key]

    def tri(a,b,c):
        p0,p1,p2=[vertices[x-1] for x in (a,b,c)]
        cr=((p1[1]-p0[1])*(p2[2]-p0[2])-(p1[2]-p0[2])*(p2[1]-p0[1]),
            (p1[2]-p0[2])*(p2[0]-p0[0])-(p1[0]-p0[0])*(p2[2]-p0[2]),
            (p1[0]-p0[0])*(p2[1]-p0[1])-(p1[1]-p0[1])*(p2[0]-p0[0]))
        midpoint=tuple((p0[i]+p1[i]+p2[i])/3 for i in range(3))
        if sum(cr[i]*midpoint[i] for i in range(3))<0: b,c=c,b
        tris.append((a,b,c))

    def quad(a,b,c,d):
        if triangulation%2:
            tri(a,b,d);tri(b,c,d)
        else:
            tri(a,b,c);tri(a,c,d)

    # six planar core quads
    for ax in range(3):
        other=[i for i in range(3) if i!=ax]
        for sign in (-1,1):
            corners=[]
            for u,v in ((-1,-1),(1,-1),(1,1),(-1,1)):
                p=[0.]*3;p[ax]=sign*half_dims[ax];p[other[0]]=u*inner[other[0]];p[other[1]]=v*inner[other[1]]
                corners.append(vertex(p))
            quad(*corners)

    # 12 edge strips, each exactly 'segments' intervals across its 90 deg bend
    for along in range(3):
        other=[i for i in range(3) if i!=along]
        u,v=other
        for su in (-1,1):
            for sv in (-1,1):
                rows=[]
                for station in (-inner[along],inner[along]):
                    row=[]
                    for j in range(segments+1):
                        a=(segments-j)/segments;b=j/segments
                        hyp=math.hypot(a,b)
                        p=[0.]*3;p[along]=station
                        p[u]=su*(inner[u]+radius*a/hyp)
                        p[v]=sv*(inner[v]+radius*b/hyp)
                        row.append(vertex(p))
                    rows.append(row)
                for j in range(segments):
                    quad(rows[0][j],rows[0][j+1],rows[1][j+1],rows[1][j])

    # eight spherical corner octants: triangular barycentric lattice
    for sx in (-1,1):
        for sy in (-1,1):
            for sz in (-1,1):
                grid={}
                for i in range(segments+1):
                    for j in range(segments+1-i):
                        k=segments-i-j
                        ll=math.sqrt(i*i+j*j+k*k)
                        p=(sx*(inner[0]+radius*i/ll),
                           sy*(inner[1]+radius*j/ll),
                           sz*(inner[2]+radius*k/ll))
                        grid[i,j]=vertex(p)
                for i in range(segments):
                    for j in range(segments-i):
                        tri(grid[i,j],grid[i+1,j],grid[i,j+1])
                        if i+j<=segments-2:
                            tri(grid[i+1,j],grid[i+1,j+1],grid[i,j+1])

    if rotated:
        # rigid rotations about X=30, Y=40, Z=10 degrees, plus translation
        rx,ry,rz=(math.radians(v) for v in (30,40,10))
        final=[]
        for x,y,z in vertices:
            y,z=y*math.cos(rx)-z*math.sin(rx),y*math.sin(rx)+z*math.cos(rx)
            x,z=x*math.cos(ry)+z*math.sin(ry),-x*math.sin(ry)+z*math.cos(ry)
            x,y=x*math.cos(rz)-y*math.sin(rz),x*math.sin(rz)+y*math.cos(rz)
            final.append((scale*x+2.3*scale,scale*y-4.7*scale,scale*z+0.8*scale))
        vertices=final
    else:
        vertices=[(x*scale,y*scale,z*scale) for x,y,z in vertices]
    if mirrored:
        # Mirrored transform with corrected triangle winding preserves outward normals.
        vertices=[(-x,y,z) for x,y,z in vertices]
        tris=[(a,c,b) for a,b,c in tris]
    return vertices,tris


def write_obj(path,segments,**kwargs):
    vertices,faces=make_rounded_box(segments,**kwargs)
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('w') as out:
        out.write(f'# rounded-box exact quarter-fillet segments={segments}\n')
        for p in vertices:out.write('v '+' '.join(f'{x:.17g}' for x in p)+'\n')
        for f in faces:out.write('f '+' '.join(str(x) for x in f)+'\n')
    return len(vertices),len(faces)


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('folder',type=Path)
    args=ap.parse_args()
    for n in (1,2,3,5,8,16,32):
        for suffix,kw in [('',{}),('_rot',{'rotated':True}),('_alt',{'triangulation':1})]:
            v,f=write_obj(args.folder/f'rounded_box_{n:02}{suffix}.obj',n,**kw)
            print(n,suffix,v,f)
