/* Spherical AEQD, shared contract with route_planner/geometry.py. x east, y north. */
(function (root) {
  'use strict';
  const R = 6371008.8, rad = Math.PI / 180;
  function localPoints(points, size, rotation) {
    let l=Infinity, r=-Infinity, b=Infinity, t=-Infinity;
    for (const [x,y] of points) { l=Math.min(l,x);r=Math.max(r,x);b=Math.min(b,y);t=Math.max(t,y); }
    const scale=size/Math.max(r-l,t-b), cx=(l+r)/2, cy=(b+t)/2, c=Math.cos(rotation*rad),s=Math.sin(rotation*rad);
    return points.map(([x,y])=>[(x-cx)*scale*c+(y-cy)*scale*s,-(x-cx)*scale*s+(y-cy)*scale*c]);
  }
  function unproject(x, y, center) {
    const lon0=center[0]*rad, lat0=center[1]*rad, rho=Math.hypot(x,y);
    if (rho<1e-12) return [...center];
    const c=rho/R;
    const lat=Math.asin(Math.cos(c)*Math.sin(lat0)+y*Math.sin(c)*Math.cos(lat0)/rho);
    const lon=lon0+Math.atan2(x*Math.sin(c),rho*Math.cos(lat0)*Math.cos(c)-y*Math.sin(lat0)*Math.sin(c));
    return [((lon/rad+180)%360+360)%360-180,lat/rad];
  }
  function project(lon, lat, center) {
    const lon0=center[0]*rad,lat0=center[1]*rad,dl=lon*rad-lon0;lat*=rad;
    const c=Math.acos(Math.max(-1,Math.min(1,Math.sin(lat0)*Math.sin(lat)+Math.cos(lat0)*Math.cos(lat)*Math.cos(dl))));
    const k=c<1e-10?1:c/Math.sin(c);
    return [R*k*Math.cos(lat)*Math.sin(dl),R*k*(Math.cos(lat0)*Math.sin(lat)-Math.sin(lat0)*Math.cos(lat)*Math.cos(dl))];
  }
  function validatePoints(input) {
    let p=Array.isArray(input)?input:input?.points;
    if (!Array.isArray(p)||p.length<3||p.length>16384) throw Error('Supply 3–16,384 [x, y] pairs.');
    if (p.some(a=>!Array.isArray(a)||a.length!==2||a.some(n=>typeof n!=='number'||!Number.isFinite(n)||Math.abs(n)>1.000001))) throw Error('Coordinates must be finite numbers from -1 to 1.');
    p=p.map(a=>[...a]);
    if (p.length>3&&p[0][0]===p.at(-1)[0]&&p[0][1]===p.at(-1)[1]) p.pop();
    let area=0;
    for(let i=0;i<p.length;i++){const a=p[i],b=p[(i+1)%p.length];area+=a[0]*b[1]-b[0]*a[1];}
    if(Math.abs(area)<1e-10) throw Error('The outline must enclose a nonzero area.');
    return p;
  }
  root.ShapeGeometry={localPoints,unproject,project,validatePoints};
})(globalThis);
