"""Full-resolution stills, reversible overlays and user-drawn repair masks."""
from io import BytesIO
import math
import restore
from engine import np, cv, stars, BASE
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_PIXELS = 32_000_000

def read_image(path):
    try:
        with Image.open(path, formats=['JPEG','PNG','WEBP']) as im:
            if im.width*im.height>MAX_PIXELS or max(im.size)>16384:
                raise RuntimeError('Choose an image up to 32 megapixels and 16,384 pixels per side.')
            if getattr(im,'is_animated',False):
                raise RuntimeError('Please choose a still image. Animated images are not supported.')
            fmt=im.format
            profile=im.info.get('icc_profile') if im.mode in ('RGB','RGBA') else None
            alpha='A' in im.getbands() or 'transparency' in im.info
            oriented=ImageOps.exif_transpose(im)
            raw=np.array(oriented.convert('RGBA' if alpha else 'RGB'))
        return raw,profile,fmt
    except (UnidentifiedImageError,Image.DecompressionBombError,OSError,ValueError,OverflowError) as e:
        raise RuntimeError('Unable to open the image. Try a valid JPG, PNG or WebP file.') from e

def encode_png(raw,profile):
    if profile:
        stream=BytesIO()
        Image.fromarray(raw).save(stream,'PNG',compress_level=2,icc_profile=profile)
        return stream.getvalue()
    bgr=cv.cvtColor(raw,cv.COLOR_RGBA2BGRA if raw.shape[2]==4 else cv.COLOR_RGB2BGR)
    return cv.imencode('.png',bgr,[cv.IMWRITE_PNG_COMPRESSION,2])[1].tobytes()

def detect(raw):
    h,w=raw.shape[:2]
    if min(h,w)<64:return []
    gray=cv.cvtColor(raw,cv.COLOR_RGB2GRAY)
    y=cv.convertScaleAbs(gray,alpha=219/255,beta=16)
    found=[]
    for vert in (False,True):
        for horiz in (False,True):
            view=y[::-1 if vert else 1,::-1 if horiz else 1]
            candidates=stars(view)
            # Small corner marks can be lost when a high-resolution image
            # is reduced for detection. Also scan an unscaled corner crop.
            if min(h,w)>830:
                for x,t,m,a,q in stars(view[-760:,-760:]):
                    candidates.append((x+w-760,t+h-760,m,a,q))
            for x,t,m,a,q in sorted(candidates,key=lambda e:-e[4]):
                n=len(m)
                if q<.53 or x+n>w or t+n>h or not (.085<a<=1.15):continue
                if horiz:x=w-x-n;m=m[:,::-1]
                if vert:t=h-t-n;m=m[::-1,:]
                if any(math.hypot(x+n/2-u-len(z)/2,t+n/2-v-len(z)/2)<max(n,len(z))*.58 for u,v,z,_,_ in found):continue
                if raw.shape[2]==4 and np.median(raw[t:t+n,x:x+n,3])<200:continue
                lum=gray[t:t+n,x:x+n]
                if np.median(lum[m>.98])>241 and np.median(lum[m<.01])<206:
                    a=1.0
                found.append((x,t,m.copy(),a,q))
    return sorted(found,key=lambda e:-e[4])[:8]

def reverse_white(rgb,mask,alpha):
    # Fit opacity using near-edge pixels to minimize residual contrast.
    p=rgb.astype('f')
    # On a smooth sky or backdrop, the surrounding pixels predict the
    # unmarked surface accurately. Use this to calibrate opacity directly.
    n=len(mask)
    yy,xx=np.mgrid[-1:1:complex(n),-1:1:complex(n)]
    surface=np.stack((np.ones_like(xx),xx,yy,xx*yy,xx*xx,yy*yy),-1).astype('f')
    outside=mask<.005
    coeff=np.linalg.lstsq(surface[outside],p[outside],rcond=None)[0]
    baseline=surface@coeff
    smooth=np.median(np.abs(p[outside]-baseline[outside]))<3.0
    if smooth:
        inner=mask>.98
        measured=np.median(((p-baseline)/np.maximum(255-baseline,12))[inner])
        if .04<measured<1.05 and abs(alpha-measured)<.20 and measured<.79:
            alpha=float(measured)
            alt=cv.resize(BASE,(n,n),interpolation=cv.INTER_AREA)
            def error(m):
                return float(np.mean(abs(p-baseline-(255-baseline)*m[:,:,None]*alpha)))
            if error(alt)<error(mask):mask=alt
            if error(mask)<3.0:
                # Avoid amplifying compression noise around soft edges.
                region=mask>.001
                amount=mask[:,:,None]*alpha
                residual=(p-baseline-(255-baseline)*amount)/np.maximum(1-amount,.18)
                estimate=baseline+np.clip(residual,-4,4)*np.square(1-amount)
                rgb[region]=np.clip(np.rint(estimate[region]),0,255).astype('uint8')
                return
    edge=(mask>.10)&(mask<.90)
    if edge.sum()>20 and alpha<.7:
        sigma=max(1.2,len(mask)/35)
        y=cv.cvtColor(p,cv.COLOR_RGB2GRAY)
        trial=[]
        for a in np.linspace(max(.03,alpha-.075),min(.76,alpha+.075),11):
            v=(y-255*a*mask)/(1-a*mask)
            diff=v-cv.GaussianBlur(v,(0,0),sigma)
            trial.append((float(np.mean(np.abs(diff[edge])))+32*(a-alpha)**2,a))
        estimate=min(trial)[1]
        alpha=.25*estimate+.75*alpha
    if .285<alpha<.315:alpha=.30
    if .48<alpha<.52:alpha=.50
    amount=mask[:,:,None]*alpha
    corrected=np.clip((p-255*amount)/(1-amount),0,255)
    band=4*mask*(1-mask)
    use=mask>.001
    rgb[use]=np.rint(corrected[use]).astype('uint8')

def text_mask(region):
    # Contrast against a local background estimate suppresses broad gradients.
    gray=cv.cvtColor(region,cv.COLOR_RGB2GRAY)
    short=min(gray.shape)
    if short<5:raise RuntimeError('Give the text a few pixels of space on all sides.')
    radius=max(3,min(40,round(short*.18)))
    k=cv.getStructuringElement(cv.MORPH_ELLIPSE,(2*radius+1,2*radius+1))
    bright=cv.morphologyEx(gray,cv.MORPH_TOPHAT,k)
    dark=cv.morphologyEx(gray,cv.MORPH_BLACKHAT,k)
    contrast=max((bright,dark),key=lambda p:np.percentile(p,96))
    peak=np.percentile(contrast,98)
    threshold=max(7,min(peak*.48,cv.threshold(contrast,0,255,cv.THRESH_OTSU)[0]*.85))
    candidate=(contrast>threshold).astype('uint8')
    if candidate.mean()<.003 or candidate.mean()>.56:
        raise RuntimeError('No clear lettering found. Undo the selection and try a solid box or the brush.')
    pad=max(1,min(5,round(short*.03)))
    return cv.dilate(candidate,cv.getStructuringElement(cv.MORPH_ELLIPSE,(2*pad+1,)*2))

def as_mask(rgb,strokes):
    h,w=rgb.shape[:2]
    mask=np.zeros((h,w),np.uint8)
    if not isinstance(strokes,list) or len(strokes)>150:raise ValueError()
    for op in strokes:
        kind=op.get('tool')
        pts=np.asarray(op.get('points'),dtype='f')
        if pts.ndim!=2 or pts.shape[1]!=2 or not 1<=len(pts)<=12000 or not np.all((pts>=0)&(pts<=1)):
            raise ValueError()
        pts=np.rint(pts*[w-1,h-1]).astype(np.int32)
        if kind in ('rect','text') and len(pts)==2:
            if kind=='text':
                (x,y),(r,b)=np.sort(pts,axis=0)
                roi=np.s_[y:b+1,x:r+1]
                if mask[roi].size>4_000_000:raise RuntimeError('Tighten the text box to cover fewer than four million pixels.')
                mask[roi][text_mask(rgb[roi])>0]=255
            else:cv.rectangle(mask,tuple(pts[0]),tuple(pts[1]),255,-1)
        elif kind in ('paint','erase'):
            diameter=int(op['width'])
            if not 1<=diameter<=max(64,min(h,w)//3):raise ValueError()
            c=255 if kind=='paint' else 0
            cv.polylines(mask,[pts],False,c,diameter)
            cv.circle(mask,tuple(pts[0]),diameter//2,c,-1)
        else:raise ValueError()
    if cv.countNonZero(mask)>.30*w*h:raise RuntimeError('Select less than 30% of the image for a more natural repair.')
    return mask

def process(raw,hits,args):
    img=raw.copy()
    rgb=img[:,:,:3]
    mask=as_mask(rgb,args.get('strokes',[]))
    selected=args.get('selected',[])
    if not isinstance(selected,list) or len(selected)>len(hits):raise ValueError()
    force=args.get('rebuild',False)
    for i in set(selected):
        if type(i)!=int or not 0<=i<len(hits):raise ValueError()
        x,y,m,a,q=hits[i]
        box=np.s_[y:y+len(m),x:x+len(m)]
        patch=rgb[box]
        # Undo translucent white first to keep the original picture detail.
        # If another contour survives, reconstruct the combined silhouette.
        full=force or a>.70
        inner=None
        if not full:
            reverse_white(patch,m,a)
            inner=restore.nested(patch)
            jump=restore.estimate(cv.cvtColor(patch,cv.COLOR_RGB2GRAY).astype('f'),m,255)
            full=inner is not None or jump is not None
        if full:
            patch[:]=raw[box][:,:,:3]
            shape=(m>.014).astype('uint8')
            if inner is not None:
                u,v,g,_,_=inner
                shape[v:v+len(g),u:u+len(g)][g>.014]=1
            pad=max(2,min(6,round(len(m)/65)))
            mask[box][cv.dilate(shape,np.ones((2*pad+1,)*2,np.uint8))>0]=255
    if not selected and not cv.countNonZero(mask):
        raise RuntimeError('Draw over a watermark or select a detected sparkle first.')
    if cv.countNonZero(mask):
        try:restore.reconstruct(rgb,mask)
        except (ImportError,OSError) as e:
            raise RuntimeError('The local repair model could not load. Check the bundled model and ONNX Runtime.') from e
    return img
