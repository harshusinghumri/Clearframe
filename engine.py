"""Frame processing in source-sized 8-bit YUV 4:2:0."""
import sys, os, subprocess as sp, json, math, functools
from pathlib import Path
from fractions import Fraction
ROOT=Path(__file__).resolve().parent
for dep in [ROOT/'lib']:
    if dep.is_dir(): sys.path.insert(0,str(dep))
import cv2 as cv
import numpy as np
cv.setNumThreads(1)
BASE=cv.imdecode(np.frombuffer((ROOT/'star.png').read_bytes(),np.uint8),0).astype('f')/255
BASE[BASE<.025]=0
BASE[BASE>.97]=1
def run(args,timeout=60):
    return sp.run(args,stdout=sp.PIPE,stderr=sp.PIPE,timeout=timeout,check=True).stdout
def probe(path):
    try:
        data=json.loads(run(['ffprobe','-v','error','-protocol_whitelist','file,pipe','-show_streams','-show_format','-of','json',path],25))
        v=next(s for s in data['streams'] if s['codec_type']=='video' and not s['disposition']['attached_pic'])
        w,h=v['width'],v['height']
        if any(abs(a.get('rotation',0))%180==90 for a in v.get('side_data_list',[])):w,h=h,w
        rate=Fraction(v['avg_frame_rate'] if v['avg_frame_rate']!='0/0' else v['r_frame_rate']).limit_denominator(100000)
        duration=float(v.get('duration',data['format'].get('duration',0)))
        if not (0<duration<86401 and 0<float(rate)<=240 and min(w,h)>=64 and w*h<=34000000):raise ValueError()
        if v.get('color_transfer') in ['smpte2084','arib-std-b67']:raise RuntimeError('Convert HDR footage to SDR first to keep its colors accurate.')
        return dict(w=w+w%2,h=h+h%2,duration=duration,rate=str(rate),audio=[s['codec_name'] for s in data['streams'] if s['codec_type']=='audio'])
    except (ValueError,StopIteration,KeyError,ZeroDivisionError,sp.SubprocessError):
        raise RuntimeError('Could not read this video. Try a standard MP4, WebM, MKV or MOV file.')
def decoder(path,info,t=None):
    a=['ffmpeg','-nostdin','-v','error','-threads','4','-protocol_whitelist','file,pipe']
    if t is not None:a+=['-ss',str(t)]
    filters='pad=ceil(iw/2)*2:ceil(ih/2)*2'
    if t is None:
        count=max(1,round(info['duration']*float(Fraction(info['rate']))))
        filters+=',fps='+info['rate']+':start_time=0,trim=end_frame='+str(count)
    a+=['-i',path,'-map','0:V:0','-an','-sn','-dn','-vf',filters]
    if t is not None:a+=['-frames:v','1']
    return a+['-pix_fmt','yuv420p','-f','rawvideo','-']
def frame(path,info,t):
    n=info['w']*info['h']*3//2
    b=run(decoder(path,info,t))
    if len(b)!=n:b=run(decoder(path,info,max(0,t-.5)))
    if len(b)!=n:raise RuntimeError('Cannot decode this frame. Try another position or an H.264 file.')
    return np.frombuffer(b,np.uint8).copy().reshape(-1,info['w'])
def hp(a,s):
    a=a.astype('f')
    return a-cv.GaussianBlur(a,(0,0),s)
@functools.lru_cache(maxsize=256)
def template(size):
    a=cv.resize(BASE,(size,size),interpolation=cv.INTER_AREA)
    b=hp(a,1.35)
    return b/np.linalg.norm(b)
@functools.lru_cache(maxsize=256)
def fine(size,sigma):
    m=cv.resize(BASE,(size,size),interpolation=cv.INTER_AREA)
    b=hp(m,sigma)
    return b/np.linalg.norm(b)
def localize(y,scale,x,y0,sz):
    # Subpixel peak fit on the full-resolution edge response
    h,w=y.shape
    r=round(sz*scale)
    margin=max(6,round(scale*2.7))
    side=r+2*margin
    l=round(x-side/2+.5);t=round(y0-side/2+.5)
    patch=cv.getRectSubPix(y,(side,side),(l+(side-1)/2,t+(side-1)/2)).astype('f')
    a=hp(patch,max(1.2,scale*.82))
    best=None
    step=max(1,round(scale*.45))
    for size in range(max(10,r-round(scale*2.45)),r+round(scale*2.45)+1,step):
        z=cv.matchTemplate(a,fine(size,max(1.2,scale*.82)),cv.TM_CCORR)
        val,(i,j)=cv.minMaxLoc(z)[1::2]
        if best is None or val>best[0]:best=val,i,j,size,z
    val,i,j,size,z=best
    def sub(a,b):return float(.5*(a-b)/(a+b-2*val-1e-5))
    dx=sub(z[j,i-1],z[j,i+1]) if 0<i<z.shape[1]-1 else 0
    dy=sub(z[j-1,i],z[j+1,i]) if 0<j<z.shape[0]-1 else 0
    u=l+i;v=t+j
    m=cv.warpAffine(BASE,np.array([[size/192,0,dx+.5*size/192-.5],[0,size/192,dy+.5*size/192-.5]],'f'),(size,size))
    p=patch[j:j+size,i:i+size]
    filt=max(1.3,size*.027)
    dm=hp(m,filt); dp=hp(p,filt)
    use=np.abs(dm)>.035
    if u+size>w:use[:,max(0,w-u):]=False
    if v+size>h:use[max(0,h-v):]=False
    a=dm[use];b=dp[use];c=(235-p[use])*a
    strength=float(np.sum(a*b)/(np.sum(a*a)+1e-6))
    conf=float(np.sum(a*b)/(np.linalg.norm(a)*np.linalg.norm(b)+1e-6))
    alpha=float(np.sum(b*c)/(np.sum(c*c)+.5*np.sum(b*c)+1e-6))
    if strength<9 or conf<.45 or alpha<.07 or alpha>1.18 or u<0 or v<0:return None
    if alpha<.8:
        for _ in range(2):
            bg=(p-235*alpha*m)/np.maximum(.15,1-alpha*m)
            pred=hp((235-bg)*m,filt)[use]
            alpha+=float(np.sum(hp(bg,filt)[use]*pred)/(np.sum(pred*pred)+1e-5))*(1-.5*alpha)
        if not .08<alpha<.95:return None
    # The same signature appears in different renders at 30% and 50% opacity.
    for level in (.30,.50):
        if abs(alpha-level)<.032:alpha=level
    # Smooth regions give a better estimate of opacity than compressed edges.
    if conf>.78 and alpha<.75 and u+size<=w and v+size<=h:
        bg=p[m<.008];fg=p[m>.99]
        if len(bg) and len(fg) and bg.std()<16 and fg.std()<10:
            low=float(np.median(bg));high=float(np.median(fg))
            measured=(high-low)/max(235-low,1)
            if abs(measured-alpha)<.095:alpha=measured
    return (u,v,m,alpha,conf)
def stars(y):
    h,w=y.shape
    s=max(1,min(h,w)/300)
    cw=min(w,int(s*max(132,min(196,w/s*.36))));ch=min(h,int(s*137))
    reg=cv.resize(y[h-ch:,w-cw:],(round(cw/s),round(ch/s)),interpolation=cv.INTER_AREA)
    a=cv.copyMakeBorder(hp(reg,1.35),0,24,0,24,cv.BORDER_CONSTANT)
    energy=cv.integral(a*a)
    cand=[]
    for n in (14,17,20,23,26,29,32,36,40,45,50):
        if n>min(a.shape):continue
        z=cv.matchTemplate(a,template(n),cv.TM_CCORR)
        mag=energy[n:,n:]+energy[:-n,:-n]-energy[n:,:-n]-energy[:-n,n:]
        norm=z/np.sqrt(np.maximum(mag,0)+10000)
        for _ in range(2):
            score,(i,j)=cv.minMaxLoc(norm)[1::2]
            if score<.182:break
            x=w-cw+(i+n/2)*cw/reg.shape[1]-.5
            yy=h-ch+(j+n/2)*ch/reg.shape[0]-.5
            if x<w and yy<h:cand.append((score,x,yy,n))
            norm[max(0,j-9):j+10,max(0,i-9):i+10]=0
    found=[];seen=[]
    for score,x,yy,n in sorted(cand,reverse=True):
        if any(math.hypot(x-i,yy-j)<s*9 for i,j in seen):continue
        seen.append((x,yy))
        hit=localize(y,s,x,yy,n)
        if hit:found.append(hit)
        if len(found)>=3 or len(seen)>=4:break
    return found
def static_logos(samples):
    # Look for persistent signed edges in changing footage, away from subtitles.
    h,w=samples[0].shape
    result=[]
    if len(samples)<4:return []
    for x,y in [(0,0),(w*2//3,0),(0,h*3//4),(w*2//3,h*3//4)]:
        stack=np.array([a[y:y+h//4,x:x+w//3] for a in samples])
        if np.mean(stack.std(0))<5:continue
        edges=np.array([hp(a,1.6) for a in stack])
        pos=np.maximum((edges>6).mean(0),(edges< -6).mean(0))
        core=((pos>=.87)&(np.abs(edges.mean(0))>14)&(edges.std(0)<np.abs(edges.mean(0))*.44+2)).astype('uint8')
        # Camera-locked scenes give many consistent edges, even on the background.
        if core.mean()>.12:continue
        linked=cv.dilate(core,np.ones((5,max(7,w//72)),np.uint8))
        for c in cv.findContours(linked,cv.RETR_EXTERNAL,cv.CHAIN_APPROX_SIMPLE)[0]:
            u,v,b,d=cv.boundingRect(c)
            if b<15 or d<9 or b>w*.28 or d>h*.15:continue
            g=core[v:v+d,u:u+b]
            if g.sum()<max(35,.09*b*d):continue
            yy,xx=np.where(g)
            l=max(0,int(xx.min())+u-4);t=max(0,int(yy.min())+v-4)
            r=min(stack.shape[2],int(xx.max())+u+5);bot=min(stack.shape[1],int(yy.max())+v+5)
            if l>stack.shape[2]*.5 and x==0 or x and r<stack.shape[2]*.5:continue
            neigh=stack[:,max(0,t-16):bot+16,max(0,l-16):r+16]
            if neigh.std(0).mean()<5:continue
            # Require a consistent bright or dark ink color across the clip.
            vals=stack[:,v:v+d,u:u+b][:,g>0]
            if np.mean((vals.min(0)>176)|(vals.max(0)<65))<.20:continue
            result.append((int(g.sum()),[(x+l)/w,(y+t)/h,(r-l)/w,(bot-t)/h]))
    return [box for _,box in sorted(result,reverse=True)[:4]]
def ink_masks(samples,boxes):
    h,w=samples[0].shape
    masks={}
    for box in boxes:
        x,y,b,d=box
        l,t=round(w*x),round(h*y)
        patches=np.array([f[t:t+round(h*d),l:l+round(w*b)] for f in samples])
        light=patches.min(0)>197
        dark=patches.max(0)<46
        ink=light if light.sum()>=dark.sum() else dark
        if .04<ink.mean()<.50:
            masks[tuple(box)]=cv.dilate(ink.astype('uint8'),cv.getStructuringElement(cv.MORPH_ELLIPSE,(5,5)))
    return masks

def split(raw):
    h=raw.shape[0]*2//3
    return [raw[:h],*raw[h:].reshape(2,h//2,raw.shape[1]//2)]

def restore_motion(planes,x,y,mask,references):
    # Find a translated view of the same background in another sampled frame.
    # Transfer pixels only when the visible neighborhood agrees closely.
    h,w=planes[0].shape
    bh,bw=mask.shape
    pad=min(260,max(128,bh*3))
    l=max(0,x-pad);t=max(0,y-pad)
    r=min(w,x+bw+pad);b=min(h,y+bh+pad)
    if min(r-l,b-t)<48 or max(bw,bh)>900:return mask
    current=planes[0][t:b,l:r]
    region=np.s_[y-t:y-t+bh,x-l:x-l+bw]
    valid=np.ones_like(current)
    valid[region]=0
    inner=cv.dilate(1-valid,np.ones((41,41),np.uint8)) & valid
    def features(a):
        f=hp(a,2.5)
        f[region]=0
        return f
    target=features(current)
    if target.std()<2:return mask
    choices=[]
    for ref in references:
        src=ref[0][t:b,l:r]
        (du,dv),score=cv.phaseCorrelate(features(src),target)
        if not math.isfinite(du+dv) or score<.065:continue
        u,v=round(du),round(dv)
        if abs(u)<3 and abs(v)<3:continue
        if max(abs(u),abs(v))>pad:continue
        mat=np.float32([[1,0,u],[0,1,v]])
        visible=cv.warpAffine(valid,mat,valid.shape[::-1],flags=cv.INTER_NEAREST)
        common=visible & inner
        if common.sum()<inner.sum()*.28:continue
        aligned=cv.warpAffine(src,mat,valid.shape[::-1],flags=cv.INTER_NEAREST)
        diff=cv.absdiff(aligned,current)
        if cv.mean(diff,mask=common)[0]>4:continue
        coverage=visible[region]
        choices.append((int(coverage.sum()),u,v,ref,coverage))
    for _,u,v,ref,coverage in sorted(choices,key=lambda a:-a[0]):
        use=coverage & mask
        if not use.any():continue
        for i,p in enumerate(planes):
            k=1 if i==0 else 2
            xx=x//k;yy=y//k
            patch=p[yy:math.ceil((y+bh)/k),xx:math.ceil((x+bw)/k)]
            trans=np.float32([[1,0,xx-u/k],[0,1,yy-v/k]])
            source=cv.warpAffine(ref[i],trans,patch.shape[::-1],flags=cv.INTER_LINEAR|cv.WARP_INVERSE_MAP)
            take=use if not i else cv.resize(use,patch.shape[::-1],interpolation=cv.INTER_NEAREST)
            cv.copyTo(source,take,patch)
        mask=mask-use
    return mask

def fixstar(planes,hit):
    x,y,m,alpha,conf=hit
    if alpha>.77:
        inpaint(planes,x,y,(m>.055).astype('uint8'))
        return
    # Invert white alpha compositing, softening only the uncertain contour.
    size=len(m)
    l=x//2*2;t=y//2*2
    mask=cv.copyMakeBorder(m,y-t,(y+size)%2,x-l,(x+size)%2,cv.BORDER_CONSTANT)
    blur=max(1.05,size/55)
    edge=np.clip(cv.GaussianBlur(4*mask*(1-mask),(0,0),blur)*3.5,0,1)
    for j,p in enumerate(planes):
        if j==1:
            l//=2;t//=2
            mask=cv.resize(cv.GaussianBlur(mask,(0,0),max(.65,size/140)),None,fx=.5,fy=.5,interpolation=cv.INTER_AREA)
            edge=cv.resize(edge,None,fx=.5,fy=.5,interpolation=cv.INTER_AREA)
            blur/=2
        a=p[t:t+len(mask),l:l+mask.shape[1]]
        sl=np.s_[:a.shape[0],:a.shape[1]]
        al=mask[sl]*alpha
        v=(a-(128 if j else 235)*al)/(1-al)
        a[:]=np.clip(np.rint(v+(cv.GaussianBlur(v,(0,0),blur)-v)*edge[sl]),0,255).astype('uint8')
def inpaint(planes,x,y,mask):
    h,w=planes[0].shape
    l=max(0,x-20)//2*2;t=max(0,y-20)//2*2
    r=min(w,x+mask.shape[1]+21)//2*2;b=min(h,y+mask.shape[0]+21)//2*2
    m=np.zeros((b-t,r-l),np.uint8)
    roi=m[y-t:y-t+len(mask),x-l:x-l+mask.shape[1]]
    roi[:]=mask[:roi.shape[0],:roi.shape[1]]
    for i,p in enumerate(planes):
        if i==1:
            l//=2;t//=2;b//=2;r//=2
            m=cv.dilate(cv.resize(m*255,None,fx=.5,fy=.5,interpolation=cv.INTER_AREA),np.ones((3,3),np.uint8))
        patch=p[t:b,l:r]
        if not patch.size:continue
        patch[:]=cv.inpaint(patch,m,3,cv.INPAINT_NS)
def clean(raw,boxes,track=True):
    h=raw.shape[0]*2//3;w=raw.shape[1]
    planes=split(raw)
    hits=stars(planes[0]) if track else []
    for hit in hits:fixstar(planes,hit)
    for box in boxes:
        x,y,b,d=box[:4]
        l=int(w*x);t=int(h*y)
        mask=np.ones((min(h-t,math.ceil(d*h)),min(w-l,math.ceil(b*w))),np.uint8)
        if len(box)>4 and box[4] is not None:
            mask=cv.resize(box[4],mask.shape[::-1],interpolation=cv.INTER_NEAREST)
        if len(box)>5:mask=restore_motion(planes,l,t,mask,box[5])
        if mask.any():inpaint(planes,l,t,mask)
    return [[int(x),int(y),len(m)] for x,y,m,a,c in hits]
def jpg(raw):
    bgr=cv.cvtColor(raw,cv.COLOR_YUV2BGR_I420)
    return cv.imencode('.jpg',bgr,[cv.IMWRITE_JPEG_QUALITY,95])[1].tobytes()
