"""Local brush replay for one isolated, pre-composited pigment or lighting pass.
XY = pixel centres. Path rows = x, y, radius, load. No whole-frame fade or tail patch.
"""
import heapq
import numpy as np


def medial(mask, max_radius, start=None):
    """Approximate a path inside ONE narrow curved component. Review branched results.
    Returns an Nx4 track. Use a cropped, binary mask. start is an optional (x,y).
    """
    from scipy.ndimage import distance_transform_edt, label
    m = np.asarray(mask, bool)
    if m.ndim != 2 or max_radius <= 0 or label(m)[1] != 1:
        raise ValueError("Provide one 4-connected shape and positive radius")
    d = distance_transform_edt(np.pad(m, 1)).astype(float)
    w = d.shape[1]
    d = d.ravel()
    def trace(seed):
        cost = np.full(d.size, np.inf)
        prev = np.full(d.size, -1, int)
        dist = np.zeros(d.size)
        cost[seed] = 0
        pq = [(0., seed)]
        while pq:
            value, a = heapq.heappop(pq)
            if value > cost[a]:
                continue
            for off in (-w, w, -1, 1, -w-1, -w+1, w-1, w+1):
                b = a+off
                if not d[b]:
                    continue
                diagonal = abs(off) not in (1, w)
                if diagonal:
                    dy = w if off > 0 else -w
                    if not d[a+dy] or not d[a+off-dy]:
                        continue
                step = 2**.5 if diagonal else 1.
                candidate = value+step*(.25+2/(d[a]+d[b]))
                if candidate < cost[b]:
                    cost[b], prev[b], dist[b] = candidate, a, dist[a]+step
                    heapq.heappush(pq, (candidate, b))
        return int(dist.argmax()) if dist.max() else seed, prev
    first, _ = trace(int(d.argmax()))
    node, prev = trace(first)
    indices = []
    while node != -1:
        indices.append(node)
        node = prev[node]
    y, x = np.divmod(indices, w)
    track = np.column_stack((x-1, y-1, np.minimum(max_radius, 1.3*d[indices]), np.ones(len(x))))
    if start is not None and np.linalg.norm(track[0,:2]-start) > np.linalg.norm(track[-1,:2]-start):
        track = track[::-1].copy()
    return track


def timed(points, fps, speed, lift=0, seconds=None):
    """One stroke. Speed in px/s. lift is the following pause, in seconds."""
    p = np.asarray(points, float)
    if (p.ndim != 2 or p.shape[1] != 4 or not len(p) or not np.isfinite(p).all()
            or np.min(p[:, 2:]) <= 0 or fps <= 0 or speed <= 0 or lift < 0):
        raise ValueError("Need finite x,y,positive radius,positive load per point")
    s = np.r_[0., np.cumsum(np.linalg.norm(np.diff(p[:,:2], axis=0), axis=1))]
    if len(p)>1 and (np.diff(s) <= 0).any():
        raise ValueError("Split a lift or remove duplicate consecutive points")
    duration = (s[-1]/speed if seconds is None else float(seconds))
    if duration < 0:
        raise ValueError("Invalid duration")
    n = max(1, round(fps*duration))
    def interp(t):
        return np.stack([np.interp(t, s, c) for c in p.T], axis=-1)
    t = np.linspace(0, 1, n+1)
    # Slow ends, continuous advancing centre, enough dabs for each curved subarc.
    t = s[-1]*(.42*t+.58*t*t*(3-2*t))
    frames = []
    for a, b in zip(t, t[1:]):
        if len(p) == 1:
            dab = p.copy()
            dab[:,3] /= n
            frames.append(dab)
            continue
        cuts = np.r_[a, s[np.searchsorted(s, a, 'right'):np.searchsorted(s, b)], b]
        tips = interp(cuts)
        ns = np.maximum(1, np.ceil(np.diff(cuts)/(.32*np.minimum(tips[:-1,2], tips[1:,2]))).astype(int))
        lengths = np.repeat(np.diff(cuts)/ns, ns)
        pos = a+np.cumsum(lengths)-.5*lengths
        tips = interp(pos)
        tips[:,3] *= lengths/tips[:,2]
        frames.append(tips)
    frames.extend([np.empty((0,4))]*round(lift*fps))
    return frames


def deposit(field, dabs):
    """Splat a soft, finite brush into field. Return the touched rectangle."""
    h, w = field.shape
    x0,y0,x1,y1 = w,h,0,0
    for x,y,r,load in dabs:
        l,t = max(0,int(np.floor(x-r))),max(0,int(np.floor(y-r)))
        u,b = min(w,int(np.ceil(x+r))+1),min(h,int(np.ceil(y+r))+1)
        if t>=b or l>=u:
            continue
        yy,xx = np.ogrid[t:b,l:u]
        z = np.maximum(0.,1.-((xx-x)**2+(yy-y)**2)/r**2)
        field[t:b,l:u] += load*z*z*(2.45-1.45*z)
        x0,y0,x1,y1 = min(x0,l),min(y0,t),max(x1,u),max(y1,b)
    if x1>x0:
        return np.s_[y0:y1,x0:x1]
    return None


def coverage(shape, frames):
    dry = np.zeros(shape, 'f')
    for dabs in frames:
        deposit(dry, dabs)
    return dry


def replay(before, after, mask, frames, *, minimum=1e-5):
    """8-bit composited RGB. 'after' contains only this pass, already clipped.
    frames must be re-iterable. Strict coverage preflight before the first yield.
    Reuses the frame buffer. Copy it when keeping frames.
    """
    a, b = np.asarray(before), np.asarray(after)
    allow = np.asarray(mask, bool)
    if (a.shape != b.shape or a.shape != (*allow.shape, 3) or allow.ndim != 2
            or a.dtype != np.uint8 or b.dtype != np.uint8):
        raise ValueError("Expected same sized 8-bit RGB plates and a 2D mask")
    if minimum <= 0 or iter(frames) is frames:
        raise ValueError("Need positive minimum and a reusable sequence of dab arrays")
    change = np.any(a!=b, axis=2)
    if (change & ~allow).any():
        raise ValueError("Isolate this pass. Changes outside the allowed mask")
    total = coverage(allow.shape, frames)
    gap = change & (total < minimum)
    if gap.any():
        y,x = np.nonzero(gap)
        raise ValueError(f"{len(y)} uncovered pixels, first at ({x[0]}, {y[0]}). Add local strokes")
    wet = np.zeros_like(total)
    target = total/(1+total)
    image = a.copy()
    for dabs in frames:
        box = deposit(wet, dabs)
        if box:
            amount = wet[box]/(1+wet[box])
            np.divide(amount, target[box], where=target[box]>0, out=amount)
            u = np.minimum(1.,amount)[:,:,None]
            image[box] = np.rint((1-u)*a[box]+u*b[box]).astype('uint8')
        yield image
    if not np.array_equal(image, b):
        raise RuntimeError("Final pass differs. Inspect coverage before encoding")
