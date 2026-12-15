"""Synthetic-only edge; FCC remains on loopback. No admin routes exposed."""
import os, subprocess, json, hmac, urllib.request, urllib.error, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
TOKEN=os.environ.get('FCC_API_KEY','')
MODEL=os.environ.get('MODEL','')
PROMPT='Synthetic connectivity test. Reply with OK only. No real records are involved.'
if len(TOKEN)<32 or not MODEL: raise SystemExit('Set FCC_API_KEY (32+ characters) and MODEL')
child=subprocess.Popen(['fcc-server'],env={**os.environ,'PORT':'8082'})
lock=threading.Lock()
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None
opener=urllib.request.build_opener(NoRedirect(),urllib.request.ProxyHandler({}))
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def reply(self,status,data):
        body=json.dumps(data).encode(); self.send_response(status); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        self.reply(200 if self.path=='/health' and child.poll() is None else 404,{'service':'fcc-edge'})
    def do_POST(self):
        if self.path!='/v1/chat/completions': return self.reply(404,{})
        if not hmac.compare_digest(self.headers.get('Authorization','').encode(),('Bearer '+TOKEN).encode()): return self.reply(401,{})
        try:
            n=int(self.headers.get('Content-Length','0')); assert 0<n<=4096
            self.connection.settimeout(10); data=json.loads(self.rfile.read(n))
            assert data=={'model':MODEL,'messages':[{'role':'user','content':PROMPT}],'stream':False,'max_tokens':32}
        except Exception: return self.reply(400,{'error':'Only fixed synthetic test allowed'})
        if not lock.acquire(False): return self.reply(429,{})
        try:
            headers={'Content-Type':'application/json'}
            if os.environ.get('FCC_UPSTREAM_TOKEN'): headers['Authorization']='Bearer '+os.environ['FCC_UPSTREAM_TOKEN']
            req=urllib.request.Request('http://127.0.0.1:8082/v1/chat/completions',data=json.dumps(data).encode(),headers=headers)
            with opener.open(req,timeout=25) as r: result=json.loads(r.read(1048576))
            content=result['choices'][0]['message']['content']; self.reply(200,{'choices':[{'message':{'content':'OK' if isinstance(content,str) and content.strip() else ''}}]})
        except Exception: self.reply(502,{'error':'FCC upstream unavailable'})
        finally: lock.release()
try:
    ThreadingHTTPServer(('0.0.0.0',int(os.environ.get('EDGE_PORT','10000'))),Handler).serve_forever()
finally: child.terminate()
