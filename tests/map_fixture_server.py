"""Explicit browser-only fixture. No real street geometry; never used by the app.

Run: .venv/bin/python -m uvicorn tests.map_fixture_server:app --port 8003
"""
import math
from pathlib import Path

from fastapi.responses import HTMLResponse
import httpx

from route_planner.api import create_app
from route_planner.geometry import project, unproject


class FixtureProvider:
    key = "fixture-only"

    async def directions(self, coords, mode, tolerance):
        center=coords[0]
        local=[project(*p,center) for p in coords]
        route=[];indices=[]
        # Dense artificial paths deliberately exercise rendering and deviation measurements.
        for i,(x,y) in enumerate(local):
            indices.append(len(route));route.append(coords[i])
            if i<len(local)-1:
                nx,ny=local[i+1]
                offset=35 if mode=='walking' else 65
                route.append(unproject((x+nx)/2+offset,(y+ny)/2,center))
        distance=sum(math.dist(project(*a,center),project(*b,center)) for a,b in zip(route,route[1:]))
        return {'features':[{'type':'Feature','geometry':{'type':'LineString','coordinates':route},
            'properties':{'way_points':indices,'summary':{'distance':distance,'duration':distance/(1.4 if mode=='walking' else 4.5)}}}]}

    async def search(self,q):
        return [{'label':'London · test fixture', 'center':[-.1276,51.5072]}]


def generate(request):
    return httpx.Response(200,json={'points':[[-1,-1],[1,-1],[1,1],[-1,1]],'provenance':{'source':'Browser fixture, synthetic square','license':'CC0'}})


app=create_app(FixtureProvider(),'.cache/routes/browser-fixture.sqlite3',generator_client=httpx.AsyncClient(transport=httpx.MockTransport(generate)))
app.router.routes=[r for r in app.router.routes if getattr(r,'path',None)!='/']


@app.get('/')
def index():
    html=Path('map_ui/index.html').read_text()
    return HTMLResponse(html.replace('<body>', '<body><div style="position:fixed;top:0;right:0;z-index:2000;background:#8a3d24;color:white;padding:4px 12px;font:11px system-ui">TEST FIXTURE · synthetic paths, not street routes</div>'))


@app.get('/browser-tests')
def tests():
    return HTMLResponse(Path('tests/map_browser_checks.html').read_text())


@app.get('/projection-fixtures')
def projections():
    return [{'center':center,'xy':xy,'lonlat':unproject(*xy,center)}
            for center in ([0,0],[12,70],[179.999,-40]) for xy in ([0,0],[1000,0],[0,1000],[-12000,9500])]
