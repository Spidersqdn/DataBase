"""Geometry QA for Myanmar review only; preserve official point order."""
import math
def orient(a,b,c):
 return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
def between(a,b,p):
 return all(min(a[i],b[i])-1e-10<=p[i]<=max(a[i],b[i])+1e-10 for i in (0,1))
def intersects(a,b,c,d):
 x,y,z,w=orient(a,b,c),orient(a,b,d),orient(c,d,a),orient(c,d,b)
 if x*y < 0 and z*w < 0:return True
 return any(abs(q)<1e-10 and between(s,t,p) for q,s,t,p in [(x,a,b,c),(y,a,b,d),(z,c,d,a),(w,c,d,b)])
def valid_ring(p):
 n=len(p)
 if n<3 or len(set(map(tuple,p)))!=n:return False
 if abs(sum(p[i][0]*p[(i+1)%n][1]-p[(i+1)%n][0]*p[i][1] for i in range(n)))<1e-12:return False
 return not any(intersects(p[i],p[(i+1)%n],p[j],p[(j+1)%n]) for i in range(n) for j in range(i+2,n) if (j+1)%n!=i)
def sector_geometry(center,start,end,inner,outer):
 sweep=(end-start)%360
 if not (0<sweep<360 and 0<=inner<outer<=200):return None
 lat,lon=center
 if inner==0:return {"shape":"sector","lat":lat,"lng":lon,"radiusNM":outer,"startBearing":start,"endBearing":end}
 def dest(bearing,radius):
  phi,lam,br=map(math.radians,[lat,lon,bearing]); delta=radius*1852/6371008.8
  p2=math.asin(math.sin(phi)*math.cos(delta)+math.cos(phi)*math.sin(delta)*math.cos(br))
  l2=lam+math.atan2(math.sin(br)*math.sin(delta)*math.cos(phi),math.cos(delta)-math.sin(phi)*math.sin(p2))
  return [round(math.degrees(p2),8),round(math.degrees(l2),8)]
 n=max(2,math.ceil(sweep/5))
 values=[start+sweep*k/n for k in range(n+1)]
 pts=[dest(v,outer) for v in values]+[dest(v,inner) for v in reversed(values)]
 return {"shape":"polygon","points":pts} if valid_ring(pts) else None
