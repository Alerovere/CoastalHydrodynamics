"""Smooth spacing from an integrated node density, including short domains."""
import numpy as np
from .sampling import require


def cross_axis(length,fine,deep,fine_start=0.,max_nodes=400000):
    # h increases linearly offshore: integral(1/h) and its inverse are analytic.
    start=float(np.clip(fine_start,0,length));growth=.09
    transition=min(start,(deep-fine)/growth)
    qfine=(length-start)/fine
    qtransition=np.log1p(growth*transition/fine)/growth
    total=qfine+qtransition+(start-transition)/deep
    cells=max(1,int(np.ceil(total)))
    require(cells+1<=max_nodes,"Troppi nodi lungo l'asse: aumenta il passo.")
    q=np.linspace(0,total,cells+1)
    t=np.minimum(q,qfine)*fine
    qt=np.clip(q-qfine,0,qtransition)
    t+=fine*np.expm1(growth*qt)/growth
    t+=np.maximum(0,q-qfine-qtransition)*deep
    s=(length-t)[::-1];s[0]=0.;s[-1]=length
    return s
