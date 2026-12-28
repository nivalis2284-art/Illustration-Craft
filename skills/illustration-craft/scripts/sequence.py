"""Order authored stroke candidates and regroup deposits without dropping paint."""
import numpy as np


def order(actions, origin, scale, group_cost, brush_cost):
    """Return IDs, without reversing pressure or changing the compositing stack.
    Input order breaks ties. Dependencies encode all required precedence.
    """
    actions=list(actions)
    rows={a['id']:a for a in actions}
    if len(rows)!=len(actions) or scale<=0 or min(group_cost,brush_cost)<0:
        raise ValueError("Need unique IDs, positive local scale, nonnegative penalties")
    needs={k:set(a.get('requires',())) for k,a in rows.items()}
    children={k:[] for k in rows}
    for k,parents in needs.items():
        for p in parents:
            if p not in rows:
                raise ValueError(f"Missing dependency {p}")
            children[p].append(k)
    rank={k:i for i,k in enumerate(rows)}
    ready={k for k in rows if not needs[k]}
    prev=None
    tip=np.asarray(origin,float)
    result=[]
    def cost(k):
        a=rows[k]
        distance=np.linalg.norm(np.asarray(a['start'],float)-tip)/scale
        if prev is not None:
            distance+=group_cost*(a.get('group')!=prev.get('group'))
            distance+=brush_cost*(a.get('brush')!=prev.get('brush'))
        return distance,rank[k]
    while ready:
        k=min(ready,key=cost)
        ready.remove(k)
        result.append(k)
        prev=rows[k]
        tip=np.asarray(prev['end'],float)
        for child in children[k]:
            needs[child].remove(k)
            if not needs[child]:
                ready.add(child)
    if len(result)!=len(rows):
        raise ValueError("Cyclic dependencies. Split overlapping objects or events")
    return result


def retime(frames, weights, count):
    """Allocate count frames across one uninterrupted stroke. Preserve every dab.
    Use positive time weights, one per input frame. Handle lifts separately.
    """
    weights=np.asarray(weights,float)
    if (not isinstance(count,(int,np.integer)) or count<1 or not len(frames)
            or weights.shape!=(len(frames),) or not np.isfinite(weights).all()
            or min(weights)<=0 or any(len(f)==0 for f in frames)):
        raise ValueError("Need positive intervals and nonempty frames from one stroke")
    total=np.cumsum(np.r_[0.,weights])
    ends=np.cumsum(np.r_[0,[len(f) for f in frames]])
    if count>ends[-1]:
        raise ValueError("Oversample the original stroke before slowing down")
    cuts=np.rint(np.interp(np.linspace(0,total[-1],count+1),total,ends)).astype(int)
    # Enforce at least one deposit per frame and reserve room for later frames.
    indices=np.arange(count+1)
    cuts=indices+np.clip(np.maximum.accumulate(cuts-indices),0,ends[-1]-count)
    return np.split(np.concatenate(frames), cuts[1:-1])
