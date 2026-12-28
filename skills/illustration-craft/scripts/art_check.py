"""8-bit comparison, transparent ink checks and local stroke progress. Read-only by default."""
import argparse
import json
from pathlib import Path
import numpy as np
from PIL import Image, ImageOps


def read(path):
    with Image.open(path) as im:
        return np.array(ImageOps.exif_transpose(im).convert("RGBA"))


def matte(path, shape):
    if path is None:
        return np.ones(shape, bool)
    with Image.open(path) as im:
        m = np.array(ImageOps.exif_transpose(im).convert('L'))
    if m.shape != shape:
        raise ValueError("Mask dimensions differ. Use an aligned greyscale mask")
    return m>0


def zone(mask):
    y,x = np.nonzero(mask)
    return dict(count=len(x), xyxy=None if not len(x) else
                [int(x.min()),int(y.min()),int(x.max()+1),int(y.max()+1)])


def save(path, arr):
    if path:
        with Path(path).open('xb') as f:
            Image.fromarray(arr).save(f, format="PNG")


def diff(a,b,permit=None,tol=0):
    if a.shape!=b.shape:
        raise ValueError("Canvas mismatch. Register explicitly before comparison")
    if not 0<=tol<=255:
        raise ValueError("Invalid tolerance")
    delta=np.abs(a.astype(np.int16)-b)
    high=delta.max(axis=2)
    change=high>tol
    permitted=matte(permit,high.shape) if permit else np.zeros_like(change)
    visible=change & ((a[:,:,3]>0)|(b[:,:,3]>0))
    heat=np.zeros_like(a[:,:,:3])
    heat[change & permitted]=[64,190,255]
    heat[change & ~permitted]=[255,65,50]
    res=dict(raw_rgba_equal=bool(not high.any()), max_delta=int(high.max()),
             mean_absolute=float(delta.mean()), changed=zone(change),
             outside=zone(change & ~permitted), alpha=zone(delta[:,:,3]>tol),
             hidden_rgb_only=zone(change & ~visible))
    return res,heat


def ink(a,tol,region=None):
    rgb=a[:,:,:3].astype(np.int16)
    alpha=a[:,:,3]
    on=alpha>0
    coloured=on & (np.ptp(rgb,axis=2)>tol)
    light=on & (np.min(rgb,axis=2)>=255-tol)
    res=dict(transparent=int(np.sum(~on)),total=int(on.size),visible=zone(on),
             partial=int(np.sum(on & (alpha<255))),coloured=zone(coloured),
             light_pixels=zone(light),opaque_white=zone(light & (alpha==255)))
    if region:
        blocked=matte(region,on.shape)
        res["ink_in_forbidden_region"]=zone(on & blocked)
    heat=np.zeros_like(a[:,:,:3])
    heat[on]=[72,72,72]
    heat[coloured]=[245,100,39]
    heat[light]=[255,46,190]
    if region:
        heat[blocked & on]=[255,242,58]
    return res,heat


def progress(before,mid,end,threshold=0,roi=None):
    """Project changes onto the endpoint direction. Single isolated pass only."""
    if before.shape!=end.shape or mid.shape!=end.shape or threshold<0:
        raise ValueError("Check spatial registration and threshold")
    a=before.astype(np.float32)
    d=end-a
    m=mid-a
    use=np.max(np.abs(d),axis=2)>threshold
    if roi is not None:
        use &= roi
    if not use.any():
        raise ValueError("No measurable endpoint change in this region")
    vec=d[use]
    p=np.sum(m[use]*vec,axis=1)/np.sum(vec*vec,axis=1)
    err=np.linalg.norm(m[use]-p[:,None]*vec,axis=1)
    return dict(n=int(use.sum()),q10_q50_q90=np.percentile(p,[10,50,90]).round(4).tolist(),
                untouched=float((p<.15).mean()),finished=float((p>.85).mean()),
                median_off_axis=float(np.median(err)))


def report(data):
    print(json.dumps(data,ensure_ascii=False,indent=2))


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    modes=ap.add_subparsers(required=True,dest='mode')
    for k,args in [('diff',['a','b']),('ink',['a']),('motion',['a','mid','b'])]:
        p=modes.add_parser(k)
        for arg in args:
            p.add_argument(arg)
        p.add_argument('--tol',type=int,default=0,choices=range(256),metavar="0..255")
        if k!='motion':
            p.add_argument('--map',help="New diagnostic PNG")
            p.add_argument('--strict',action='store_true')
        p.add_argument({'diff':'--allow','ink':'--forbid','motion':'--roi'}[k],dest='mask')
    a=ap.parse_args()
    x=read(a.a)
    if a.mode=='motion':
        report(progress(x,read(a.mid),read(a.b),a.tol,matte(a.mask,x.shape[:2])))
        return
    if a.mode=='diff':
        data,heat=diff(x,read(a.b),a.mask,a.tol)
        fail=data['outside']['count']>0
    else:
        data,heat=ink(x,a.tol,a.mask)
        fail=(not data['transparent'] or not data['visible']['count'] or
              data['coloured']['count'] or data['light_pixels']['count'] or
              data.get('ink_in_forbidden_region',{}).get('count',0))
    report(data)
    save(a.map,heat)
    if a.strict and fail:
        raise SystemExit(1)


if __name__=='__main__':
    main()
