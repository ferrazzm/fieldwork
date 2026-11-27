"""Regression checks for time reductions and bounded HDF5 reads."""
import itertools
import tempfile
import unittest
from pathlib import Path

import h5py
import numpy as np

from fields import Selection, axis_info, field


class Reductions(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.file = h5py.File(Path(self.temp.name)/"test.h5","w")

    def tearDown(self):
        self.file.close()
        self.temp.cleanup()

    def test_axis_orders_and_profiles(self):
        a = np.arange(13*7*19).reshape(13,7,19).astype(float)
        a[2,3,4] = np.nan
        for perm in itertools.permutations(range(3)):
            d = self.file.create_dataset(str(perm),data=a.transpose(perm),chunks=True,compression="gzip")
            z,r,t = (perm.index(i) for i in range(3))
            for method,fn in (("Step mean",np.nanmean),("Step deviation",np.nanstd)):
                s = Selection(z,r,t,3,14,(0,0,0),2,method)
                out,xy = field(d,s,axis_info(d))
                np.testing.assert_allclose(out,fn(a[::2,::2,3:15],axis=-1).T)
                self.assertEqual([len(v) for v in xy],[4,7])
            fixed = [0]*3
            fixed[r] = 3
            line,_ = field(d,Selection(z,None,t,3,14,tuple(fixed)),axis_info(d))
            np.testing.assert_allclose(line,np.nanmean(a[:,3,3:15],axis=-1))
            with self.assertRaises(InterruptedError):
                field(d,s,axis_info(d),cancelled=lambda:True)

    def test_irregular_intervals_and_batch_boundaries(self):
        time = np.linspace(.2,8,2100)**2
        a = np.array([2*time+1,time*.3])
        a[0,1023] = np.nan
        d = self.file.create_dataset("v",data=a)
        t = self.file.create_dataset("time",data=time)
        t.make_scale("time")
        d.dims[1].attach_scale(t)
        s = Selection(0,None,1,7,2098,(0,0),1,"Time-weighted mean")
        out,_ = field(d,s,axis_info(d))
        signals = a[:,7:2099]
        mid = .5*(signals[:,1:]+signals[:,:-1])
        dt = np.diff(time[7:2099])
        expected = np.nansum(mid*dt,axis=1)/np.sum(np.isfinite(mid)*dt,axis=1)
        np.testing.assert_allclose(out,expected)
        s = Selection(0,None,1,7,2098,(0,0),1,"Step deviation")
        out,_ = field(d,s,axis_info(d))
        np.testing.assert_allclose(out,np.nanstd(signals,axis=1))

    def test_large_sparse_shape_and_invalid_range(self):
        d = self.file.create_dataset("large",shape=(40000,40000,1000),chunks=(64,64,1),dtype="f4",fillvalue=7)
        s = Selection(0,None,2,480,481,(0,81,0),50)
        line,_ = field(d,s,axis_info(d))
        np.testing.assert_array_equal(line,np.full(800,7))
        with self.assertRaisesRegex(ValueError,"stride"):
            field(d,Selection(0,1,2,0,0,(0,0,0)),axis_info(d))
        with self.assertRaisesRegex(ValueError,"Time indices"):
            field(d,Selection(0,None,2,4,3,(0,0,0)),axis_info(d))

    def test_complex_member_and_single_step(self):
        values = np.zeros((4,3),dtype=[("E","c16"),("i","i4")])
        values["E"] = 3+4j
        d = self.file.create_dataset("complex",data=values)
        s = Selection(0,None,1,1,1,(0,0),member="E")
        line,_ = field(d,s,axis_info(d))
        np.testing.assert_allclose(line,5)


if __name__=="__main__":
    unittest.main()
