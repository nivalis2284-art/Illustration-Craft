"""Synthetic regression checks. No artwork, video or network required."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image
from shapely.geometry import box

import art_check as check
import curves as pen
import pigment as paint
import relight
import sequence


class Craft(unittest.TestCase):
    def test_timing(self):
        def move(k,x,group,*deps):
            return dict(id=k,start=[x,0],end=[x+1,0],group=group,requires=deps)
        work=[move('detail',0,1,'edge'),move('edge',2,1),move('other',3,2)]
        self.assertEqual(sequence.order(work,[0,0],10,1,0),['edge','detail','other'])
        with self.assertRaisesRegex(ValueError,'Cyclic'):
            sequence.order([move('x',1,1,'y'),move('y',2,2,'x')],[0,0],1,0,0)
        src=paint.timed([[0,2,2,1],[40,2,2,1]],20,40)
        dst=sequence.retime(src,np.arange(1,len(src)+1),7)
        self.assertTrue(len(dst)==7 and all(len(f) for f in dst))
        np.testing.assert_array_equal(np.concatenate(src),np.concatenate(dst))
        np.testing.assert_array_equal(paint.coverage((8,48),src),paint.coverage((8,48),dst))

    def test_material(self):
        orig=np.array([[[4,61,127],[255,240,230],[132,115,124]]],np.uint8)
        base=np.array([124,124,124])
        parts=relight.split(orig,base,[.2126,.7152,.0722],12)
        np.testing.assert_allclose(relight.render(base,parts),orig)
        np.testing.assert_allclose(relight.render(base,parts,0,0),np.full(orig.shape,124))
        self.assertLess(parts[0][0,0,0],0)
        self.assertGreater(parts[1][0,1,1],0)

    def test_geometry(self):
        a,b=pen.svg_runs("M0 5 L10 5 M10 5 Q12 7 14 4")
        self.assertEqual(len(a),1)
        np.testing.assert_allclose(pen.sample(a,1,[(0,0),(.5,1),(1,0)])[::5,2],[0,1,0])
        q=pen.sample(b,.1)
        self.assertLessEqual(np.linalg.norm(np.diff(q[:,:2],axis=0),axis=1).max(),.101)
        np.testing.assert_allclose(pen.ribbon(pen.sample(a,1),2)[:,1],7)
        pieces=pen.clip_runs(a,2,cover=box(4,-2,6,9))
        np.testing.assert_allclose([u for _,u in pieces],[[0,.4],[.6,1]])
        np.testing.assert_allclose([pieces[0][0][-1][-1],pieces[1][0][0][0]],[[4,5],[6,5]])
        parts,phase=pen.dashes(a,.3,3,.5)
        self.assertEqual(len(parts),4)
        self.assertAlmostEqual(phase,1)
        resumed,_=pen.dashes(b,.01,3,.5,phase)
        self.assertAlmostEqual(pen.table(resumed[0],.01)[0][-1],.5,places=3)

    def test_path(self):
        m=np.zeros((30,42),bool)
        m[3:23,4:9]=m[18:23,4:38]=1
        path=paint.medial(m,5,start=(5,4))
        x,y=path[:,:2].astype(int).T
        self.assertTrue(m[y,x].all())
        self.assertTrue(y[0]<10 and x[-1]>30)
        m[0,0]=1
        with self.assertRaises(ValueError):
            paint.medial(m,5)

    def test_motion(self):
        m=np.zeros((20,64),bool)
        m[8:13,4:60]=1
        a=np.full((*m.shape,3),244,np.uint8)
        b=a.copy()
        b[m]=[100,180,216]
        frames=paint.timed([[1,10,5,1],[62,10,5,1]],24,48,lift=.1)
        images=[i.copy() for i in paint.replay(a,b,m,frames)]
        np.testing.assert_array_equal(images[-1],b)
        self.assertTrue(all(np.array_equal(i[~m],a[~m]) for i in images))
        mid=check.progress(a,images[len(images)//2],b)
        self.assertGreater(min(mid['untouched'],mid['finished']),.1)
        fade=check.progress(a,(a.astype(float)+b)/2,b)
        self.assertEqual(fade['q10_q50_q90'],[.5]*3)
        with self.assertRaisesRegex(ValueError,'uncovered'):
            list(paint.replay(a,b,m,frames[:3]))
        with self.assertRaisesRegex(ValueError,'outside'):
            list(paint.replay(a,b,~m,frames))

    def test_diff_ink(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'area.png'
            Image.fromarray(np.array([[255,0,0]],np.uint8)).save(path)
            a=np.zeros((1,3,4),np.uint8)
            b=np.array([[[0,0,0,127],[255,255,255,255],[255,0,0,0]]],np.uint8)
            d,_=check.diff(a,b,path)
            self.assertEqual(d['outside']['count'],2)
            self.assertEqual(d['hidden_rgb_only']['count'],1)
            data,_=check.ink(b,0,path)
            self.assertEqual(data['opaque_white']['count'],1)
            self.assertEqual(data['ink_in_forbidden_region']['count'],1)
            self.assertEqual(data['coloured']['count'],0)


if __name__=='__main__':
    unittest.main(verbosity=2)
