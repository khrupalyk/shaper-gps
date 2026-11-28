import asyncio
import json
import math
from pathlib import Path

from fastapi.testclient import TestClient
import httpx
import pytest
from pyproj import Proj
from shapely.geometry import LineString

from route_planner.api import FitRequest, create_app
from route_planner.geometry import (EARTH_RADIUS, fit_metrics, initial_anchors,
    local_points, outline_geometry, project, unproject, validate_points)
from route_planner.provider import ORSProvider, RateLimiter, RouteError
from route_planner.service import RouteCache, RouteService

SQUARE = [[-1,-1],[1,-1],[1,1],[-1,1]]
PAYLOAD = dict(points=SQUARE, center=[-.1276,51.5072], size_m=2000, rotation_deg=0, mode="walking", tolerance_m=100)


def response_for(coords):
    coords = [list(p) for p in coords]
    return {"features":[{"type":"Feature","geometry":{"type":"LineString","coordinates":coords},
        "properties":{"summary":{"distance":8000,"duration":5000},"way_points":list(range(len(coords))),
        "segments":[{"distance":2000,"duration":1250} for _ in coords[1:]]}}]}


class FakeProvider:
    key = "test-key-not-a-real-secret"
    def __init__(self, error=None): self.calls=[];self.error=error
    async def directions(self, coords, mode, tolerance):
        self.calls.append((coords,mode,tolerance))
        await asyncio.sleep(.005)
        if self.error: raise self.error
        return response_for(coords)
    async def search(self,q): return [{"label":"London", "center":[-.1276,51.5072]}]


@pytest.mark.parametrize("center",[[0,0],[12,70],[179.999,-40]])
def test_projection_and_orientation(center):
    proj=Proj(proj="aeqd",lat_0=center[1],lon_0=center[0],R=EARTH_RADIUS)
    for xy in [(0,0),(1000,0),(0,1000),(-12000,9500)]:
        lonlat=unproject(*xy,center)
        assert project(*lonlat,center)==pytest.approx(xy,abs=1e-6)
        assert proj(*lonlat)==pytest.approx(xy,abs=1e-6)
    local=local_points(SQUARE,2000,90)
    assert local[0]==pytest.approx((-1000,1000))
    assert max(p[0] for p in local)-min(p[0] for p in local)==pytest.approx(2000)


@pytest.mark.parametrize("points", [[],[[True,1],[0,0],[1,0]],[[float('nan'),0],[0,1],[1,0]],[[2,0],[0,1],[0,0]],[[0,0],[1,1],[0,1],[1,0]],[[0,0],[0,0],[1,1]]])
def test_invalid_figures(points):
    with pytest.raises(ValueError): validate_points(points)


def test_anchor_budget_corners_and_metrics():
    circle=[(1000*math.cos(i*2*math.pi/16384),1000*math.sin(i*2*math.pi/16384)) for i in range(16384)]
    line=LineString(circle+[circle[0]])
    anchors=initial_anchors(line)
    assert len(anchors)==24 and anchors==sorted(anchors) and anchors[0]==0
    _,geo=outline_geometry(SQUARE,PAYLOAD['center'],2000,0)
    assert geo['coordinates'][0]==geo['coordinates'][-1]
    square=LineString(local_points(SQUARE,2000,0)+[(-1000,-1000)])
    assert len(initial_anchors(square))==4
    assert not fit_metrics(square,square,100)['poor_fit']
    doubled=LineString(list(square.coords)*2)
    assert fit_metrics(square,doubled,100)['poor_fit']  # retracing caught by length ratio


def test_api_and_persistent_cache(tmp_path):
    provider=FakeProvider();path=tmp_path/'routes.db'
    with TestClient(create_app(provider,path)) as c:
        assert c.get('/').status_code==200
        assert c.get('/static/geometry.js').status_code==200
        assert c.post('/validate-figure',json={'points':SQUARE}).json()['points']==SQUARE
        assert c.post('/validate-figure',json={'points':[[0,0],[1,1],[0,1],[1,0]]}).status_code==422
        config=c.get('/config').json();assert config['routing_ready'] and provider.key not in json.dumps(config)
        r=c.post('/fit-route',json={**PAYLOAD,'provenance':{'license':'CC BY'}})
        assert r.status_code==200,r.text
        data=r.json();assert not data['cached'] and not data['fit']['poor_fit']
        assert data['route']['coordinates'][0]==data['route']['coordinates'][-1]
        assert data['provenance']['license']=='CC BY'
        assert c.post('/fit-route',json=PAYLOAD).json()['cached']
        assert len(provider.calls)==1
        assert c.post('/fit-route',json={**PAYLOAD,'mode':'bicycle'}).status_code==200
        assert provider.calls[-1][1]=='bicycle'
        assert c.get('/search?q=London').json()['results'][0]['label']=='London'
        for patch in ({'mode':'driving'},{'size_m':50},{'center':[0,89]},{'tolerance_m':300},{'points':[[0,0],[1,1],[0,1],[1,0]]}):
            assert c.post('/fit-route',json={**PAYLOAD,**patch}).status_code==422
        assert c.post('/fit-route',content='{"points":[[NaN,0],[0,1],[1,0]]}').status_code==422
        assert c.post('/fit-route',content='x'*2_000_001).status_code==413
    with TestClient(create_app(provider,path)) as c:
        assert c.post('/fit-route',json=PAYLOAD).json()['cached']


def test_singleflight_expiry_and_keys(tmp_path):
    async def run():
        provider=FakeProvider();cache=RouteCache(tmp_path/'routes.db');service=RouteService(provider,cache)
        req=FitRequest(**PAYLOAD)
        results=await asyncio.gather(*(service.fit(req) for _ in range(4)))
        assert len(provider.calls)==1 and len(results)==4
        # All geometry, placement and routing parameters invalidate cache.
        for patch in ({'center':[0,0]},{'size_m':3000},{'rotation_deg':20},{'mode':'bicycle'},{'tolerance_m':150},{'points':[[-1,-1],[1,-1],[0,1]]}):
            await service.fit(FitRequest(**{**PAYLOAD,**patch}))
        assert len(provider.calls)==7
        cache.db.execute('UPDATE routes SET created=0');cache.db.commit()
        await service.fit(req);assert len(provider.calls)==8
        cache.close()
    asyncio.run(run())


def test_refinement_and_disconnected_response(tmp_path):
    class Poor(FakeProvider):
        async def directions(self,coords,mode,tolerance):
            self.calls.append((coords,mode,tolerance));data=response_for(coords)
            if len(self.calls)==1:
                # Road detour between anchors forces refinement; indices remain truthful.
                route=[];indices=[]
                for c in coords:
                    indices.append(len(route));route.append(c)
                    if len(indices)==1: route.append([c[0]+.03,c[1]+.02])
                data['features'][0]['geometry']['coordinates']=route
                data['features'][0]['properties']['way_points']=indices
            return data
    p=Poor()
    with TestClient(create_app(p,tmp_path/'r.db')) as c:
        result=c.post('/fit-route',json=PAYLOAD)
        assert result.status_code==200,result.text
        assert result.json()['attempts']==2 and len(p.calls)==2
        assert len(p.calls[1][0])<=50 and len(p.calls[1][0])>len(p.calls[0][0])
        assert not result.json()['fit']['poor_fit']
    class Broken(FakeProvider):
        async def directions(self,coords,mode,tolerance):
            data=response_for(coords);data['features'][0]['geometry']['coordinates']=coords[:-1];return data
    with TestClient(create_app(Broken(),tmp_path/'b.db')) as c:
        assert c.post('/fit-route',json=PAYLOAD).status_code==502


@pytest.mark.parametrize("mode,profile",[("walking","foot-walking"),("bicycle","cycling-regular")])
def test_provider_profiles_auth_and_radius(mode,profile):
    async def run():
        def handle(request):
            assert request.url.host=='api.heigit.org'
            assert request.url.path==f'/openrouteservice/v2/directions/{profile}/geojson'
            assert 'api_key' not in str(request.url)
            assert request.headers['Authorization']=='secret'
            body=json.loads(request.content);assert body['radiuses']==[100]*5
            assert body['options']['avoid_features']==['ferries']
            return httpx.Response(200,json=response_for(body['coordinates']))
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            p=ORSProvider('secret',client)
            await p.directions([[0,0],[.01,0],[.01,.01],[0,.01],[0,0]],mode,100)
    asyncio.run(run())


def test_provider_search_endpoint_and_auth():
    async def run():
        def handle(request):
            assert request.url.host=='api.heigit.org'
            assert request.url.path=='/pelias/v1/search'
            assert dict(request.url.params)=={'text':'Seattle','size':'5'}
            assert 'api_key' not in str(request.url)
            assert request.headers['Authorization']=='secret'
            return httpx.Response(200,json={'features':[{
                'geometry':{'type':'Point','coordinates':[-122.33,47.61]},
                'properties':{'label':'Seattle, WA, USA'}}]})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            provider=ORSProvider('secret',client)
            assert await provider.search('Seattle')==[
                {'center':[-122.33,47.61],'label':'Seattle, WA, USA'}]
    asyncio.run(run())


@pytest.mark.parametrize('failure,status', [('timeout',504),('quota',429),('auth',503),('disconnected',422),('json',502)])
def test_provider_errors(tmp_path,failure,status):
    def handle(request):
        if failure=='timeout':raise httpx.ReadTimeout('secret provider URL should never leak')
        if failure=='json':return httpx.Response(200,text='not json')
        return httpx.Response({'quota':429,'auth':403,'disconnected':404}[failure],headers={'Retry-After':'12'},text='SECRET')
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            provider=ORSProvider('secret',client)
            with TestClient(create_app(provider,tmp_path/'r.db')) as c:
                response=c.post('/fit-route',json=PAYLOAD)
                assert response.status_code==status,response.text
                assert 'SECRET' not in response.text and 'secret provider URL' not in response.text
                if status==429:
                    assert response.headers['Retry-After']=='12'
                    assert c.post('/fit-route',json=PAYLOAD).status_code==429
    asyncio.run(run())


def test_missing_key_and_generator_proxy(tmp_path):
    async def run():
        def handle(request):
            assert request.url.path=='/generate'
            return httpx.Response(200,json={'points':SQUARE,'provenance':{'source':'test'}})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as generator:
            with TestClient(create_app(ORSProvider(''),tmp_path/'r.db',generator_client=generator)) as c:
                assert not c.get('/config').json()['routing_ready']
                assert c.post('/fit-route',json=PAYLOAD).status_code==503
                assert c.get('/search?q=London').status_code==503
                assert c.post('/generate',json={'text':'square','points':128}).json()['points']==SQUARE
                assert c.post('/generate',json={'text':'square','points':2}).status_code==422
    asyncio.run(run())


def test_provider_rate_limit():
    async def run():
        limit=RateLimiter(2)
        await limit.acquire();await limit.acquire()
        with pytest.raises(RouteError) as error: await limit.acquire()
        assert error.value.status==429 and error.value.retry_after>0
    asyncio.run(run())


def test_daily_quota_403_is_not_a_bad_key():
    async def run():
        def handle(request):
            return httpx.Response(403,json={'error':'Daily quota exceeded'},headers={'Retry-After':'123'})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            provider=ORSProvider('secret',client)
            with pytest.raises(RouteError) as error:
                await provider.search('London')
            assert error.value.status==429 and error.value.retry_after==123
    asyncio.run(run())


@pytest.mark.parametrize('broken',['malformed','multi','missed_anchor','nonfinite','summary','waypoints'])
def test_malformed_provider_routes(tmp_path,broken):
    class Bad(FakeProvider):
        async def directions(self,coords,mode,tolerance):
            data=response_for(coords);f=data['features'][0]
            if broken=='malformed':return {}
            if broken=='multi':f['geometry']['type']='MultiLineString'
            if broken=='missed_anchor':f['geometry']['coordinates'][1]=[0,0]
            if broken=='nonfinite':f['geometry']['coordinates'][1]=[float('nan'),0]
            if broken=='summary':f['properties']['summary']['duration']=float('nan')
            if broken=='waypoints':f['properties']['way_points']=[0,len(coords)-1]
            return data
    with TestClient(create_app(Bad(),tmp_path/'r.db')) as c:
        assert c.post('/fit-route',json=PAYLOAD).status_code==502


@pytest.mark.parametrize('failure',['timeout','unavailable','bad_json','bad_shape','busy'])
def test_generator_failures(tmp_path,failure):
    async def run():
        def handle(request):
            if failure=='timeout':raise httpx.ReadTimeout('secret')
            if failure=='unavailable':raise httpx.ConnectError('secret')
            if failure=='bad_json':return httpx.Response(200,text='bad json')
            if failure=='bad_shape':return httpx.Response(200,json={'points':[[0,0],[0,0],[0,0]]})
            return httpx.Response(429,text='secret')
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as generator:
            with TestClient(create_app(FakeProvider(),tmp_path/'r.db',generator_client=generator)) as c:
                response=c.post('/generate',json={'text':'square'})
                assert response.status_code=={'timeout':504,'unavailable':503,'busy':429}.get(failure,502)
                assert 'secret' not in response.text
    asyncio.run(run())


def test_typo_clarification_reaches_map_user(tmp_path):
    async def run():
        detail='Did you mean bat, cat, or rat? Enter the intended name.'
        async with httpx.AsyncClient(transport=httpx.MockTransport(
                lambda request:httpx.Response(422,json={'detail':detail}))) as generator:
            with TestClient(create_app(FakeProvider(),tmp_path/'r.db',generator_client=generator)) as client:
                response=client.post('/generate',json={'text':'gat'})
                assert response.status_code==422 and response.json()=={'detail':detail}
    asyncio.run(run())
