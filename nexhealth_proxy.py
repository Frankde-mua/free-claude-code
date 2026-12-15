"""Synthetic-only edge; FCC remains on loopback. No admin routes exposed."""
import os, subprocess, json, hmac, urllib.request, urllib.error, threading, re, socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
TOKEN=os.environ.get('FCC_API_KEY','')
MODEL=os.environ.get('MODEL','')
PROMPT='Synthetic connectivity test. Reply with OK only. No real records are involved.'
CODING='Synthetic coding exercise only. Fictional test patient reports cough for three days. Select a symptom code from R05 (cough), or abstain. Return only R05 or ABSTAIN.'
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
    def failure(self,status,code):
        print('FCC synthetic test: '+code,flush=True)
        return self.reply(status,{'error':code})
    def do_GET(self):
        self.reply(200 if self.path=='/health' and child.poll() is None else 404,{'service':'fcc-edge'})
    def do_POST(self):
        if self.path!='/v1/chat/completions': return self.reply(404,{})
        if not hmac.compare_digest(self.headers.get('Authorization','').encode(),('Bearer '+TOKEN).encode()): return self.reply(401,{})
        try:
            n=int(self.headers.get('Content-Length','0')); assert 0<n<=4096
            self.connection.settimeout(10); data=json.loads(self.rfile.read(n))
            if isinstance(data,dict) and data.get('model')!=MODEL: return self.reply(400,{'error':'model_mismatch'})
            assert any(data=={'model':MODEL,'messages':[{'role':'user','content':p}],'stream':False,'max_tokens':n} for p in (PROMPT,CODING) for n in (32,1024))
        except Exception: return self.reply(400,{'error':'synthetic_only'})
        if not lock.acquire(False): return self.reply(429,{})
        try:
            headers={'Content-Type':'application/json'}
            if os.environ.get('FCC_UPSTREAM_TOKEN'): headers['Authorization']='Bearer '+os.environ['FCC_UPSTREAM_TOKEN']
            req=urllib.request.Request('http://127.0.0.1:8082/v1/chat/completions',data=json.dumps(data).encode(),headers=headers)
            with opener.open(req,timeout=55) as r: result=json.loads(r.read(1048577))
            choice=result['choices'][0]
            if choice.get('finish_reason')=='length': return self.failure(502,'token_limit')
            content=choice['message']['content']
            match=re.fullmatch(r'(?:\*\*([A-Z0-9]+)\*\*|`([A-Z0-9]+)`|([A-Z0-9]+))\.?',content.strip()) if isinstance(content,str) and len(content)<=128 else None
            answer=next((x for x in match.groups() if x),None) if match else None
            allowed=('R05','ABSTAIN') if data['messages'][0]['content']==CODING else ('OK',)
            if answer not in allowed: return self.failure(502,'invalid_response')
            self.reply(200,{'choices':[{'message':{'content':answer}}]})
        except urllib.error.HTTPError as e:
            self.failure(502,{401:'upstream_auth',403:'upstream_auth',429:'upstream_rate_limit',400:'upstream_rejected',404:'upstream_rejected'}.get(e.code,'upstream_unavailable'))
        except (TimeoutError,socket.timeout): self.failure(504,'upstream_timeout')
        except urllib.error.URLError as e:
            self.failure(504,'upstream_timeout') if isinstance(e.reason,TimeoutError) else self.failure(502,'upstream_unavailable')
        except Exception: self.failure(502,'invalid_response')
        finally: lock.release()
try:
    ThreadingHTTPServer(('0.0.0.0',int(os.environ.get('EDGE_PORT','10000'))),Handler).serve_forever()
finally: child.terminate()
