"""Desktop interaction regressions, exercised only with --self-test."""
from pathlib import Path
import tempfile
import time
import tkinter as tk
import unittest
from types import SimpleNamespace
import h5py
import numpy as np
from viewer import Viewer


class Interface(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/"run.h5"
        self.data=np.arange(7*5*11,dtype=float).reshape(7,5,11)
        with h5py.File(self.path,"w") as f:
            f["field"]=self.data;f["profile"]=self.data[:,0,:];f["signal"]=self.data[1,0,:]
        self.root=tk.Tk()
        self.errors=[]
        self.root.report_callback_exception=lambda *err:self.errors.append(err)
        self.ui=Viewer(self.root)
        self.ui.config_file=Path(self.tmp.name)/"settings.json"
        self.root.update()
        self.assertIsNone(self.ui.file)
        self.ui.open(self.path);self.root.update()

    def select(self,name):
        u=self.ui
        node=next(i for i,path in u.items.items() if path=="/"+name)
        u.tree.selection_set(node);self.root.update()
        self.wait(lambda:u.result is not None)

    def wait(self,condition):
        end=time.monotonic()+12
        while not condition() and not self.errors and time.monotonic()<end:
            self.root.update();time.sleep(.01)
        self.assertFalse(self.errors,self.errors)
        self.assertTrue(condition(),self.ui.status.get())
        self.root.update()

    def tearDown(self):
        self.ui.close();self.tmp.cleanup()

    def click(self,x):
        self.ui.click_line(SimpleNamespace(inaxes=self.ui.line.ax,button=1,xdata=x))

    def test_map_grid_and_time_picker(self):
        u=self.ui;self.select("field")
        u.lo.set("2");u.hi.set("6");u.compute()
        self.wait(lambda:u.result[2].end==6)
        expected=self.data[:,:,2:7].mean(-1).T
        np.testing.assert_allclose(u.result[0],expected)
        u.lines.set("4");u.log.set(True);u.draw_map();self.root.update()
        self.assertIsNotNone(u.map.ax)
        self.assertEqual(len(u.map.fig.axes),2)
        u.tabs.select(u.line);self.root.update()
        np.testing.assert_allclose(u.line_data()[1],expected[0])
        u.kind.set("Time trace");u.change_kind()
        self.click(8);self.click(3)
        self.wait(lambda:u.result[2].end==8)
        self.assertEqual(u.result[2].start,3)
        u.tabs.select(u.grid);self.root.update()
        grid=u.grid
        grid.origin.set("0,0,2");grid.render()
        self.assertEqual(float(grid.data[3][2]),self.data[2,1,2])
        grid.transpose()
        self.assertEqual(float(grid.data[2][3]),self.data[2,1,2])
        grid.cvar.set(grid.labels[2]);grid.origin.set("1,0,0");grid.render()
        self.assertEqual(float(grid.data[2][4]),self.data[1,1,3])
        self.assertFalse(self.errors,self.errors)

    def test_profiles(self):
        u=self.ui;self.select("profile");u.lo.set("1");u.hi.set("5");u.compute()
        self.wait(lambda:u.result[2].end==5)
        np.testing.assert_allclose(u.line_data()[1],self.data[:,0,1:6].mean(-1))
        self.click(2);self.click(4)
        self.assertEqual(u.spatial_range,(2,4))
        self.select("signal");self.click(2);self.click(7)
        self.wait(lambda:u.result[2].end==7)
        self.assertAlmostEqual(u.scalar_mean,self.data[1,0,2:8].mean())
