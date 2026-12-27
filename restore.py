"""Mask-limited local reconstruction for still images."""
import threading
from engine import np, cv, hp, fine, localize
from functools import lru_cache

_guard=threading.Lock()

@lru_cache(maxsize=1)
def network():
    from download_model import valid, MODEL
    if not valid(MODEL):
        raise RuntimeError('Image repair needs the LaMa model. Run python download_model.py in the Clearframe folder, then retry.')
    import onnxruntime as ort
    ort.disable_telemetry_events()
    opts=ort.SessionOptions()
    opts.intra_op_num_threads=4
    opts.inter_op_num_threads=1
    opts.log_severity_level=3
    return ort.InferenceSession(str(MODEL),sess_options=opts,providers=['CPUExecutionProvider'])

def predict(rgb,mask):
    with _guard:
        model=network()
        image=rgb.transpose(2,0,1)[None].astype(np.float32)/255
        fill=(mask[None,None]>0).astype(np.float32)
        data={p.name:(fill if p.shape[1]==1 else image) for p in model.get_inputs()}
        result=model.run(None,data)[0][0].transpose(1,2,0)
        if result.dtype.kind=='f' and result.max()<=1.1:result=result*255
        return np.clip(np.rint(result),0,255).astype(np.uint8)

def nested(patch):
    n=len(patch)
    if n<44:return None
    gray=cv.convertScaleAbs(cv.cvtColor(patch,cv.COLOR_RGB2GRAY),alpha=219/255,beta=16)
    factor=max(1,n/205)
    small=cv.resize(gray,(round(n/factor),)*2,interpolation=cv.INTER_AREA)
    sigma=max(1.25,len(small)*.014)
    response=hp(small,sigma)
    best=None
    for size in range(max(15,round(len(small)*.31)),round(len(small)*.78),max(1,round(len(small)/86))):
        # Absolute response works when a second sparkle overlaps a background edge.
        z=cv.matchTemplate(response,fine(size,sigma),cv.TM_CCORR)
        value,(x,y)=cv.minMaxLoc(z)[1::2]
        if best is None or value>best[0]:
            best=(value,(x+size*.5)*factor-.5,(y+size*.5)*factor-.5,size*factor)
    if not best or best[0]<50:return None
    score,x,y,size=best
    scale=max(1.3,size/60)
    inner=localize(gray,scale,x,y,size/scale)
    if not inner:return None
    x,y,m,alpha,q=inner
    if q<.48 or x+len(m)>n or y+len(m)>n:return None
    p=gray[y:y+len(m),x:x+len(m)].astype('f')
    a=estimate(p,m,235)
    if a is None or a<.12:return None
    if abs(a-.30)<.05:a=.30
    return x,y,m,a,q

def estimate(p,m,white):
    # Estimate the jump across each side of the contour. A median keeps a
    # crossing line or smaller overlapping watermark from biasing opacity.
    s=max(1.6,len(m)/55)
    def side(v):
        z=v.astype('f')
        wt=cv.GaussianBlur(z,(0,0),s)
        return cv.GaussianBlur(p*z,(0,0),s)/np.maximum(.00001,wt),wt
    a,u=side(m>.96);b,v=side(m<.04)
    use=(m>.08)&(m<.92)&(u>.065)&(v>.065)&(b<white-28)
    if use.sum()<14:return None
    ratios=((a-b)/np.maximum(white-b,1))[use]
    med=float(np.median(ratios))
    if np.mean(abs(ratios-med)<.105)<.46:return None
    return med if .06<med<.93 else None

def flat_fill(src,m):
    # Exact solid colors and smooth gradients need no invented texture.
    ring=(cv.dilate(m,np.ones((11,11),np.uint8))>0)&(m==0)
    y,x=np.where(ring)
    if len(x)<24:return False
    basis=np.column_stack([x,y,np.ones(len(x))])
    coeff=np.linalg.lstsq(basis,src[ring],rcond=None)[0]
    if np.percentile(abs(basis@coeff-src[ring]),99.5)>1.6:return False
    y,x=np.where(m>0)
    for i in range(3):
        src[y,x,i]=np.rint(coeff[0,i]*x+coeff[1,i]*y+coeff[2,i]).clip(0,255).astype(np.uint8)
    return True

def texture(src,out,m):
    # Match fine grain to adjacent intact pixels. Limit its strength so
    # neighboring edges cannot leave recognizable echoes inside the repair.
    ring=(cv.dilate(m,np.ones((25,25),np.uint8))>0)&(m==0)
    edge=cv.dilate(m,np.ones((7,7),np.uint8))>0
    ring &= ~edge
    if ring.sum()<100:return out
    lum=cv.cvtColor(src,cv.COLOR_RGB2GRAY)
    detail=hp(lum,.95)
    target=float(np.median(np.abs(detail[ring])))
    if target<.65:return out
    inside=cv.erode(m,np.ones((5,5),np.uint8))>0
    if not inside.any():return out
    existing=np.median(np.abs(hp(cv.cvtColor(out,cv.COLOR_RGB2GRAY),.95)[inside]))
    strength=min(3.4,float(np.sqrt(max(0.,target**2-existing**2))))
    if strength<.35:return out
    noise=np.random.default_rng(121).standard_normal(m.shape,dtype=np.float32)
    noise=cv.GaussianBlur(noise,(3,3),.55)
    grain=hp(noise,1.3)*strength*2.7
    return np.clip(np.rint(out+grain[:,:,None]),0,255).astype('uint8')

def reconstruct(rgb,mask):
    # Process separated marks independently, using native pixel scale for
    # small marks, with a margin to continue edges across the missing region.
    h,w=mask.shape
    dilated=cv.dilate(mask,np.ones((33,33),np.uint8))
    boxes=[cv.boundingRect(c) for c in cv.findContours(dilated,cv.RETR_EXTERNAL,cv.CHAIN_APPROX_SIMPLE)[0]]
    if len(boxes)>12:boxes=[cv.boundingRect(mask)]
    covered=np.zeros_like(mask)
    for x,y,b,d in sorted(boxes,key=lambda box:-box[2]*box[3]):
        if not np.any(mask[y:y+d,x:x+b]>covered[y:y+d,x:x+b]):continue
        side=max(512,round(max(b,d)*1.32))
        l=max(0,min(w-side,x+b//2-side//2));t=max(0,min(h-side,y+d//2-side//2))
        roi=np.s_[t:t+side,l:l+side]
        src=rgb[roi];m=mask[roi].copy()
        m[covered[roi]>0]=0
        if not m.any():continue
        # Never process only a slice of an adjacent independent mark.
        keep=np.zeros_like(m)
        keep[y-t:y-t+d,x-l:x-l+b]=255
        for xx,yy,bb,dd in boxes:
            if l<=xx and t<=yy and xx+bb<=l+side and yy+dd<=t+side:
                keep[yy-t:yy-t+dd,xx-l:xx-l+bb]=255
        m[keep==0]=0
        covered[roi][m>0]=255
        if flat_fill(src,m):continue
        mh,mw=m.shape
        # Pad after rescaling to avoid allocating huge squares on panoramas.
        scale=512/side
        size=max(1,round(mw*scale)),max(1,round(mh*scale))
        def resize(a):
            return cv.copyMakeBorder(cv.resize(a,size,interpolation=cv.INTER_AREA),0,512-size[1],0,512-size[0],cv.BORDER_REFLECT)
        small=resize(src);mm=resize(m)
        mm=cv.dilate(mm,np.ones((3,3),np.uint8))
        out=predict(small,mm)[:size[1],:size[0]]
        if side>512:out=cv.resize(out,(mw,mh),interpolation=cv.INTER_CUBIC)
        use=m>0
        src[use]=texture(src,out,m)[use]
