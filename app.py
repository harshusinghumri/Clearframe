"""Clearframe local image and video editor. Run with python app.py."""
from engine import *
import photo
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit
import threading, tempfile, mimetypes, time, webbrowser, secrets, base64, shutil, traceback, re, http.client

WEB=ROOT
PUBLIC_ASSETS={
    '/index.html', '/app.js', '/style.css', '/photo.js', '/photo.css',
    '/icon.svg', '/upload.svg', '/balloons.png', '/coast.jpg', '/coast.mp4',
    '/hills.jpg', '/hills.mp4', '/lake.jpg', '/lake.mp4',
}
CACHE=ROOT/'.sessions'
CACHE.mkdir(exist_ok=True)
JOBS={}
LOCK=threading.Lock()
RENDER=threading.Semaphore(1)
POOL=ThreadPoolExecutor(max_workers=3)
class Job:
    def __init__(self):
        self.id=secrets.token_hex(16)
        self.dir=Path(tempfile.mkdtemp(prefix='clearframe-',dir=CACHE))
        self.src=self.dir/'input.video'
        self.out=self.dir/'clean.mp4'
        self.cancel=False
        self.closed=False
        self.is_photo=False
        self.masks={}
        self.references=[]
        self.touch=time.time()
        self.lock=threading.Lock()
        self.set('scan',0)
    def set(self,state,progress,**kwargs):
        self.status=dict(state=state,progress=round(float(progress),3),**kwargs)
    def fail(self,e):
        traceback.print_exc()
        self.set('error',0,error=str(e) if isinstance(e,RuntimeError) else 'Video processing failed. Check your file and available disk space.')
    def scan(self):
        with self.lock:
            try:
                if self.is_photo:
                    self.raw,self.profile,fmt=photo.read_image(self.src)
                    h,w=self.raw.shape[:2]
                    self.info=dict(w=w,h=h,format=fmt,photo=True)
                    self.set('scan',.4)
                    self.marks=photo.detect(self.raw)
                    self.set('ready',1,info=self.info,marks=[[x,y,len(m)] for x,y,m,a,q in self.marks])
                    return
                self.info=info=probe(self.src)
                self.moment=0
                self.raw=None
                samples=[];sparkles=[];best=-1
                w,h=info['w'],info['h']
                scale=min(1,960/max(h,w))
                def sample(f):
                    if self.closed:return
                    t=float(f*info['duration'])
                    raw=frame(self.src,info,t)
                    y=raw[:h]
                    return t,raw,cv.resize(y,(round(w*scale),round(h*scale)),interpolation=cv.INTER_AREA),stars(y)
                fractions=[.19,.52,.83,.06,.32,.44,.67,.94]
                with ThreadPoolExecutor(max_workers=2) as readers:
                    for i,future in enumerate(readers.map(sample,fractions)):
                        if self.closed:return
                        t,raw,small,marks=future
                        samples.append(small)
                        if i in (1,3,7):self.references.append(split(raw))
                        sparkles.extend([((x+len(m)/2)/w,(y+len(m)/2)/h) for x,y,m,_,_ in marks])
                        score=len(marks)+sum(c for *_,c in marks)
                        if score>best:self.moment=t;self.raw=raw;best=score
                        self.set('scan',(i+1)/9)
                boxes=[b for b in static_logos(samples) if not any(b[0]<=x<=b[0]+b[2] and b[1]<=y<=b[1]+b[3] for x,y in sparkles)]
                self.masks=ink_masks(samples,boxes)
                self.set('ready',1,info=info,time=self.moment,boxes=boxes,track=bool(sparkles))
            except Exception as e:self.fail(e)
    def picture(self,args=None):
        with self.lock:
            if not self.is_photo or self.status['state']!='ready':raise ValueError()
            data=self.raw if args is None else photo.process(self.raw,self.marks,args)
            return photo.encode_png(data,self.profile)
    def preview(self,args):
        with self.lock:
            t=max(0,min(float(args['time']),self.info['duration']-.001))
            if abs(t-self.moment)>.001:
                self.raw=frame(self.src,self.info,t)
                self.moment=t
            b=self.raw.copy()
            boxes,track=settings(args,self)
            hits=clean(b,boxes,track)
            def enc(a):return base64.b64encode(jpg(a)).decode()
            return dict(original=enc(self.raw),clean=enc(b),hits=hits)
    def export(self,boxes,track):
        with self.lock:
            try:
                while not RENDER.acquire(timeout=.3):
                    if self.cancel:self.set('canceled',0);return
                try:
                    if self.cancel:self.set('canceled',0);return
                    self.raw=None;self.moment=-2
                    render(self,boxes,track)
                finally:RENDER.release()
            except Exception as e:self.fail(e)
            finally:
                if self.cancel:self.set('canceled',0)
                if self.status['state']!='done':self.out.unlink(missing_ok=True)

def settings(args,job):
    boxes=args['boxes']
    if not isinstance(boxes,list) or len(boxes)>12:raise ValueError()
    for b in boxes:
        if len(b)!=4 or not all(type(z) in (float,int) and 0<=z<=1 for z in b):raise ValueError()
        x,y,w,h=b
        if not (0<w and 0<h and x+w<=1.000001 and y+h<=1.000001 and w*h<=.18):raise ValueError()
    return [b+[job.masks.get(tuple(b)),job.references] for b in boxes],bool(args['track'])

@functools.lru_cache
def gpu():
    try:
        run(['ffmpeg','-v','error','-f','lavfi','-i','color=size=256x256','-frames:v','1','-c:v','h264_nvenc','-f','null','-'],12)
        return True
    except sp.SubprocessError:return False

def render(job,boxes,track):
    job.set('render',0)
    info=job.info
    w,h=info['w'],info['h']
    total=max(1,round(info['duration']*float(Fraction(info['rate']))))
    hw=gpu() and max(w,h)<=4096 and min(w,h)>=160
    video=['-c:v','h264_nvenc','-preset','p4','-rc','vbr','-cq','18','-b:v','0'] if hw else ['-c:v','libx264','-preset','veryfast','-crf','17','-threads','6']
    cmd=['ffmpeg','-nostdin','-v','error','-y','-f','rawvideo','-pix_fmt','yuv420p','-s',f'{w}x{h}','-framerate',info['rate'],'-i','-','-protocol_whitelist','file,pipe','-i',job.src,'-map','0:v','-map','1:a?']+video
    for idx,codec in enumerate(info['audio']):
        cmd+=[f'-c:a:{idx}','copy' if codec in ('aac','mp3','ac3','eac3','alac') else 'aac']
    cmd+=['-movflags','+faststart',job.out]
    n=0;detected=0;size=w*h*3//2
    def process(buf):
        raw=np.frombuffer(buf,np.uint8).reshape(-1,w)
        hits=clean(raw,boxes,track)
        return buf,len(hits)
    with (job.dir/'encode.log').open('wb') as log:
        dec=sp.Popen(decoder(job.src,info),stdout=sp.PIPE,stderr=log)
        enc=None
        try:
            enc=sp.Popen(cmd,stdin=sp.PIPE,stderr=log)
            pending=[]
            eof=False
            while not job.cancel and (not eof or pending):
                while not eof and len(pending)<4 and not job.cancel:
                    buf=bytearray(size)
                    count=dec.stdout.readinto(buf)
                    if not count:eof=True;break
                    if count!=size:raise RuntimeError('The video ended during a frame. Try a different file.')
                    pending.append(POOL.submit(process,buf))
                if not pending or job.cancel:break
                buf,k=pending.pop(0).result()
                detected+=int(k>0)
                enc.stdin.write(buf)
                n+=1
                job.set('render',min(.988,n/total),frames=n,hits=detected)
            if job.cancel:return
            enc.stdin.close()
            if dec.wait()!=0 or enc.wait()!=0 or n<1 or (total>100 and n<total*.95):
                raise RuntimeError('The export stopped early. Check the source file and free disk space.')
            if not detected and not boxes:raise RuntimeError('No sparkles found. Draw a box around the logo to remove it.')
            result=probe(job.out)
            if len(result['audio'])!=len(info['audio']):raise RuntimeError('Audio verification failed. Try another source format.')
            job.set('done',1,frames=n,hits=detected,bytes=job.out.stat().st_size)
        finally:
            for p in (dec,enc):
                if p and p.poll() is None:p.kill();p.wait()
            dec.stdout.close()
            if enc and not enc.stdin.closed:
                try:enc.stdin.close()
                except OSError:pass

def launch(fn,*args):
    threading.Thread(target=fn,args=args,daemon=True).start()
def discard(j):
    j.closed=True;j.cancel=True
    with LOCK:JOBS.pop(j.id,None)
    with j.lock:
        j.raw=None
        shutil.rmtree(j.dir,ignore_errors=True)
def collect():
    while True:
        time.sleep(180)
        for j in list(JOBS.values()):
            if time.time()-j.touch>7200 and not j.lock.locked():discard(j)

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def respond(self,status,content,kind='application/json',extra={}):
        if isinstance(content,dict):content=json.dumps(content).encode()
        self.send_response(status)
        self.send_header('Content-Type',kind)
        self.send_header('Content-Length',str(len(content)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'")
        for k,v in extra.items():self.send_header(k,v)
        self.end_headers()
        self.wfile.write(content)
    def handle_request(self,post):
        host='127.0.0.1:'+str(self.server.server_port)
        if self.headers.get('Host')!=host or self.headers.get('Origin','http://'+host)!='http://'+host or (post and self.headers.get('X-Clearframe')!='1'):
            return self.respond(403,dict(error='Local requests only.'))
        path=urlsplit(self.path).path
        if not post and path=='/health':return self.respond(200,dict(name='Clearframe',ready=True,repair=2))
        length=int(self.headers.get('Content-Length',0))
        if path in ('/upload','/photo') and post:
            if path=='/photo' and length>100*1024*1024:
                return self.respond(400,dict(error='Choose an image smaller than 100 MB.'))
            if length<1 or length>shutil.disk_usage(CACHE).free-300000000:
                return self.respond(400,dict(error='Choose a non-empty file that fits on your disk.'))
            j=Job()
            j.is_photo=path=='/photo'
            if j.is_photo:j.src=j.dir/'input.image'
            try:
                with j.src.open('wb') as f:
                    while length>0:
                        b=self.rfile.read(min(length,1024*1024))
                        if not b:raise ValueError()
                        f.write(b);length-=len(b)
                with LOCK:JOBS[j.id]=j
                launch(j.scan)
                return self.respond(200,dict(id=j.id))
            except Exception:
                discard(j);raise
        match=re.fullmatch('/([0-9a-f]{32})/(status|preview|export|cancel|result|close|original|repair)',path)
        if match:
            key,action=match.groups()
            j=JOBS.get(key)
            if not j:return self.respond(404,dict(error='Session expired. Please choose the file again.'))
            j.touch=time.time()
            if action=='status' and not post:return self.respond(200,j.status)
            if j.is_photo:
                if action=='original' and not post:return self.respond(200,j.picture(),'image/png')
                if action=='repair' and post and 0<length<=2_000_000:
                    return self.respond(200,j.picture(json.loads(self.rfile.read(length))),'image/png')
                if action!='close':raise ValueError()
            if action=='result' and not post and j.status['state']=='done':return self.media(j.out,True)
            if not post or not 0<=length<65536:raise ValueError()
            args=json.loads(self.rfile.read(length) or '{}')
            if action=='close':launch(discard,j)
            elif action=='cancel':j.cancel=True
            elif action=='preview':return self.respond(200,j.preview(args))
            elif action=='export':
                boxes,track=settings(args,j)
                if not boxes and not track:raise ValueError()
                with LOCK:
                    if j.status['state'] not in ('ready','done','error','canceled') or not hasattr(j,'info'):raise ValueError()
                    j.cancel=False
                    j.set('queue',0)
                launch(j.export,boxes,track)
            else:raise ValueError()
            return self.respond(200,dict(ok=True))
        if path=='/':path='/index.html'
        if not post and path in PUBLIC_ASSETS and (WEB/path[1:]).is_file():
            return self.media(WEB/path[1:])
        return self.respond(404,dict(error='Page not found.'))
    def media(self,p,result=False):
        size=p.stat().st_size
        start,end=0,size-1
        r=re.fullmatch(r'bytes=(\d+)-(\d*)',self.headers.get('Range',''))
        if r:
            start=int(r[1]);end=min(end,int(r[2] or end))
            if start>end:return self.respond(416,b'')
        self.send_response(206 if r else 200)
        self.send_header('Accept-Ranges','bytes')
        if r:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
        self.send_header('Content-Length',str(end-start+1))
        self.send_header('Content-Type', {'.js':'text/javascript','.css':'text/css','.mp4':'video/mp4'}.get(p.suffix,mimetypes.guess_type(p.name)[0] or 'application/octet-stream'))
        self.send_header('Cache-Control','no-store' if result or p.suffix in ('.html','.js','.css') else 'private, max-age=600')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        self.send_header('Content-Security-Policy',"default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'")
        self.end_headers()
        with p.open('rb') as f:
            f.seek(start)
            while start<=end:
                b=f.read(min(1024*512,end-start+1))
                if not b:break
                self.wfile.write(b);start+=len(b)
    def do_GET(self):
        try:self.handle_request(self.command=='POST')
        except (ConnectionError,TimeoutError):pass
        except Exception as e:
            traceback.print_exc()
            try:self.respond(400,dict(error=str(e) if isinstance(e,RuntimeError) else 'Could not complete that action. Try a smaller area or another file.'))
            except OSError:pass
    do_POST=do_GET

PORT_FILE=CACHE/'clearframe.port'
def running(port):
    conn=http.client.HTTPConnection('127.0.0.1',port,timeout=1)
    try:
        conn.request('GET','/health')
        response=conn.getresponse()
        return response.status==200 and json.loads(response.read(1024))==dict(name='Clearframe',ready=True,repair=2)
    except (OSError,ValueError,http.client.HTTPException):
        return False
    finally:
        conn.close()

def start_server():
    # Prefer a stable port below the Windows dynamic port range.
    ports=[27812,17426,4173]
    try:
        last=int(PORT_FILE.read_text(encoding='ascii'))
        if 1024<=last<=65535 and last not in ports:ports.append(last)
    except (OSError,ValueError):pass
    for port in ports:
        if running(port):
            url=f'http://127.0.0.1:{port}/'
            print('Clearframe is already running at '+url,flush=True)
            if '--no-browser' not in sys.argv:webbrowser.open(url)
            sys.exit(0)
    for port in [27812,17426,4173,0]:
        try:return ThreadingHTTPServer(('127.0.0.1',port),Handler)
        except OSError:
            if not port:raise

if __name__=='__main__':
    server=start_server()
    PORT_FILE.write_text(str(server.server_port),encoding='ascii')
    url='http://127.0.0.1:'+str(server.server_port)+'/'
    print('Clearframe is ready at '+url+'  |  Press Ctrl+C to stop.',flush=True)
    for folder in CACHE.glob('clearframe-*'):
        if folder.is_dir() and time.time()-folder.stat().st_mtime>86400:shutil.rmtree(folder,ignore_errors=True)
    launch(collect)
    if '--no-browser' not in sys.argv:webbrowser.open(url)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:
        for j in list(JOBS.values()):discard(j)
        server.server_close()
