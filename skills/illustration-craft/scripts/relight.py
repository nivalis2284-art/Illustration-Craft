"""One known continuous RGB material, before alpha/masks. No implicit clipping or gamma.
Supply unassociated floating point colour in the same working space throughout.
"""
import numpy as np


def split(original, base, weights, softness):
    """Return (shadow_delta, light_delta), each signed. softness is in luma units."""
    t=np.asarray(original,dtype=np.float64)
    b=np.broadcast_to(np.asarray(base,dtype=np.float64),t.shape)
    w=np.asarray(weights,dtype=np.float64)
    if (t.ndim<1 or t.shape[-1]!=3 or w.shape!=(3,) or not np.all(w>=0)
            or not np.isclose(w.sum(),1) or not np.isfinite(softness) or softness<=0
            or not np.isfinite(t).all() or not np.isfinite(b).all()):
        raise ValueError("Expected finite RGB, three normalized luma weights, positive softness")
    delta=t-b
    u=np.clip(.5+(delta@w)/(2*softness),0.,1.)[...,None]
    mix=u*u*(3-2*u)
    light=delta*mix
    return delta-light,light


def render(base, parts, shadow=1., light=1.):
    """Supply scalar strengths or an HxW map per control, with a scalar per pixel."""
    dark,bright=parts
    return (np.asarray(base,float)+dark*np.asarray(shadow,float)[...,None]
            +bright*np.asarray(light,float)[...,None])
