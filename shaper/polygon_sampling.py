"""Sample sourced polygons without shortcuts across narrow coastline features."""
import math
from .curves import validate_count
from .geometry import normalize


class TopologyContour:
    """Keep simplified boundary corners, then subdivide edges to exactly N.

    Uniform arclength sampling alone can cross narrow inlets at intermediate
    resolutions, even when the source polygon is simple. Topology-preserving
    simplification plus edge subdivision avoids that failure.
    """
    def __init__(self, vertices):
        try:
            from shapely.geometry import Polygon
        except ImportError as exc:
            raise RuntimeError('Outline sampling requires Shapely; install the service dependencies') from exc
        self.polygon=Polygon(vertices)
        if not self.polygon.is_valid or self.polygon.area<=1e-6:
            raise ValueError('Expected a simple nonzero polygon')
        self.vertices=vertices

    def sample(self,count):
        validate_count(count)
        polygon=self.polygon
        if len(self.vertices)>count:
            low,high=0.,4.
            best=polygon.simplify(high,preserve_topology=True)
            for _ in range(24):
                mid=(low+high)/2
                candidate=polygon.simplify(mid,preserve_topology=True)
                if len(candidate.exterior.coords)-1>count:
                    low=mid
                else:
                    high=mid;best=candidate
            polygon=best
        vertices=list(polygon.exterior.coords)[:-1]
        if len(vertices)>count:
            raise ValueError('Cannot simplify this polygon to the requested count')
        lengths=[math.dist(p,vertices[(i+1)%len(vertices)]) for i,p in enumerate(vertices)]
        total=sum(lengths);extras=count-len(vertices)
        quotas=[extras*length/total for length in lengths]
        divisions=[1+math.floor(q) for q in quotas]
        missing=count-sum(divisions)
        order=sorted(range(len(vertices)),key=lambda i:quotas[i]-math.floor(quotas[i]),reverse=True)
        for i in order[:missing]:divisions[i]+=1
        result=[]
        for i,a in enumerate(vertices):
            b=vertices[(i+1)%len(vertices)]
            for j in range(divisions[i]):
                t=j/divisions[i]
                result.append([a[k]+(b[k]-a[k])*t for k in (0,1)])
        return normalize(result)
