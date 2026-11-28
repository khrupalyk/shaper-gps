/* Versioning applies to successes and failures; stale results never replace a placement. */
(function(root){
  class RouteState {
    constructor(onResult,onError,onBusy,delay=750){Object.assign(this,{onResult,onError,onBusy,delay,version:0,timer:null,controller:null});}
    invalidate(){this.version++;clearTimeout(this.timer);this.controller?.abort();}
    schedule(payload,enabled=true){
      this.invalidate();const version=this.version;
      if(!enabled) return;
      this.timer=setTimeout(()=>this.run(payload,version),this.delay);
    }
    async run(payload,version=this.version){
      const controller=new AbortController();this.controller=controller;this.onBusy();
      try{
        const response=await fetch('/fit-route',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload),signal:controller.signal});
        const data=await response.json();
        if(version!==this.version) return;
        if(!response.ok) throw Error((data.detail||'Route calculation failed.')+(response.headers.get('Retry-After')?` Retry in ${response.headers.get('Retry-After')} s.`:''));
        this.onResult(data);
      }catch(e){if(version===this.version&&e.name!=='AbortError')this.onError(e.message);}
    }
  }
  root.RouteState=RouteState;
})(globalThis);
