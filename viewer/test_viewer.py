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
        self.root.update_idletasks();self.ui.close();self.tmp.cleanup()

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
        np.testing.assert_allclose(u.line_data()[1],expected[:,0])
        u.kind.set("Time trace");u.change_kind()
        np.testing.assert_array_equal(u.line_data()[1],self.data[0,0,:])
        self.click(8);self.click(3)
        self.assertEqual(u.selection_text.get(),"Indices 3–8 · Average = 5.5")
        self.assertEqual(u.result[2].end,6)
        u.time_controls[2].invoke()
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

    def test_mask_upper_left_and_strided_trace(self):
        u=self.ui
        u.file.close();u.file=None
        with h5py.File(self.path,"a") as f:
            ds=f["field"]
            ds[4:,:2,:]=0
        u.open(self.path);self.root.update();self.select("field")
        self.assertTrue((u.result[0][:2,4:]==0).all())
        self.assertGreater(u.result[0][-1,0],0)
        u.map.canvas.draw()
        pixels=np.asarray(u.map.canvas.buffer_rgba())
        px,py=u.map.ax.transData.transform((.5,5)).astype(int)
        np.testing.assert_array_equal(pixels[-1-py,px,:3],[255,255,255])
        self.assertEqual(u.map.ax.get_xlim(),(0,4))
        self.assertEqual(u.map.ax.get_ylim(),(0,6))
        u.stride.set("3");u.compute();self.wait(lambda:u.result[2].stride==3)
        u.click_map(SimpleNamespace(inaxes=u.map.ax,button=1,xdata=3,ydata=6))
        u.kind.set("Time trace");u.change_kind()
        np.testing.assert_array_equal(u.line_data()[1],self.data[6,3,:])

    def test_compass_rows_columns_and_cuts(self):
        u=self.ui;u.file.close();u.file=None
        z,r,t=np.ogrid[:100,:77,:3]
        values=1000*z+10*r+t
        values[40:,:17,:]=0
        with h5py.File(self.path,"a") as f:f["Te"]=values
        u.open(self.path);self.root.update();self.select("Te")
        self.assertEqual(u.map.ax.get_xlim(),(0,76))
        self.assertEqual(u.map.ax.get_ylim(),(0,99))
        u.map.canvas.draw()
        pixels=np.asarray(u.map.canvas.buffer_rgba())
        for col,row,white in [(8,70,True),(40,70,False),(8,20,False)]:
            px,py=u.map.ax.transData.transform((col,row)).astype(int)
            self.assertEqual(bool(np.all(pixels[-1-py,px,:3]==255)),white)
        u.click_map(SimpleNamespace(inaxes=u.map.ax,button=1,xdata=22,ydata=67))
        for mode,expected in [("Axial profile",values[67,:,-1]),("Radial profile",values[:,22,-1]),
                              ("Time trace",values[67,22,:])]:
            u.kind.set(mode);u.change_kind()
            np.testing.assert_array_equal(u.line_data()[1],expected)

    def test_centered_contour_and_trace_controls(self):
        u=self.ui
        self.assertNotIn("/",[u.tree.item(n,"text") for n in u.tree.get_children("")])
        self.root.geometry("1620x720");self.root.update()
        self.select("field");u.map.canvas.draw()
        axes=u.map.fig.axes
        left=axes[0].get_tightbbox(u.map.canvas.get_renderer()).x0
        right=axes[1].get_tightbbox(u.map.canvas.get_renderer()).x1
        self.assertAlmostEqual((left+right)/2,u.map.fig.bbox.width/2,delta=.07*u.map.fig.bbox.width)
        u.tabs.select(u.line);self.root.update();u.mode_buttons["Time trace"].invoke()
        self.assertTrue(u.z_controls.winfo_manager())
        u.trace_z.set("4");u.cut.set("2")
        self.wait(lambda:(u.z,u.r)==(4,2))
        np.testing.assert_array_equal(u.line_data()[1],self.data[4,2,:])

    def test_counter_repeats_until_release(self):
        u=self.ui;self.select("field")
        box=u.time_controls[0]
        minus=next(w for w in box.winfo_children() if isinstance(w,tk.Button) and w.cget("text")=="−")
        minus.event_generate("<Enter>");minus.event_generate("<ButtonPress-1>",x=4,y=4)
        self.wait(lambda:int(u.lo.get())<=8)
        minus.event_generate("<ButtonRelease-1>",x=4,y=4)
        value=u.lo.get()
        self.root.after(220,lambda:self.root.setvar("repeat_done","1"))
        self.root.wait_variable("repeat_done")
        self.assertEqual(value,u.lo.get())
        self.assertEqual(u.result[2].start,10)

    def test_prefix_search_readout_and_profile_steps(self):
        u=self.ui;self.select("field")
        previous=u.result
        u.query.set("PRO");self.wait(lambda:bool(u.search_matches))
        self.assertEqual(u.search_matches,["/profile"])
        self.assertIs(u.result,previous)
        u.query.set("")
        expected=self.data[4,2,-1]
        self.assertIn(f"field = {expected:.7g}",u.map.ax.format_coord(2,4))
        u.click_map(SimpleNamespace(inaxes=u.map.ax,button=1,xdata=2,ydata=4))
        self.assertIn(f"field = {expected:.7g}",u.status.get())
        u.tabs.select(u.line);self.root.update();u.mode_buttons["Time trace"].invoke()
        for widget in (u.z_step,u.cut_entry):
            next(c for c in widget.winfo_children() if isinstance(c,tk.Button) and c.cget("text")=="+").invoke()
        np.testing.assert_array_equal(u.line_data()[1],self.data[5,3,:])
        u.query.set("pro");u.open_match();self.root.update()
        self.wait(lambda:u.ds.name=="/profile" and u.result is not None)

    def test_decimated_trace_means_include_hidden_samples(self):
        u=self.ui;u.file.close();u.file=None
        with h5py.File(self.path,"a") as f:
            d=f.create_dataset("long",shape=(2,2,150001),chunks=(1,1,128),dtype="f8")
            d[0,0,1:4]=[4,np.nan,8]
        u.open(self.path);self.root.update();self.select("long")
        u.tabs.select(u.line);self.root.update();u.mode_buttons["Time trace"].invoke()
        self.click(3);self.click(1)
        self.wait(lambda:u.selection_text.get()=="Indices 1–3 · Average = 6")
        self.assertEqual(u.result[2].start,3)
        self.click(0);self.click(1)
        self.wait(lambda:u.selection_text.get()=="Indices 0–1 · Average = 2")

    def test_trailing_empty_frames(self):
        u=self.ui;u.file.close();u.file=None
        with h5py.File(self.path,"a") as f:
            a=f.create_dataset("crash",shape=(510,510,8),dtype="f8",chunks=(32,32,1))
            a[1,3,4]=-1e-30
            a[0,0,6]=np.nan
            a[0,0,7]=np.inf
            f.create_dataset("empty",shape=(2,2,5),dtype="f8")
        u.open(self.path);self.root.update();self.select("crash")
        self.assertGreater(u.result[2].stride,1)
        self.assertEqual((u.lo.get(),u.hi.get(),u.grid.time.get()),("4","4","4"))
        u.lo.set("5");u.hi.set("5");u.compute()
        self.wait(lambda:u.result[2].start==5)
        self.select("empty");self.assertEqual(u.result[2].end,4)
        self.assertIn("No finite nonzero",u.status.get())

    def test_movie_speed_and_hold_frame(self):
        u=self.ui;self.select("field")
        # Give the GUI time to paint before inspecting the pending frame timer.
        from unittest.mock import patch
        after=self.root.after
        def allow_paint(delay,callback=None,*args):
            if callback==u.read_frame:delay+=1000
            return after(delay,callback,*args)
        timer=patch.object(self.root,"after",allow_paint)
        timer.start()
        self.addCleanup(timer.stop)
        u.lo.set("2");u.hi.set("4");u.play_button.invoke()
        self.wait(lambda:u.frame_label.get()=="t = 2")
        np.testing.assert_array_equal(u.result[0],self.data[:,:,2].T)
        self.wait(lambda:u.frame_label.get()=="t = 3")
        previous_job=u.movie_job
        slider=u.map.speed_slider
        x,y=slider.coords()
        slider.event_generate("<ButtonPress-1>",x=x,y=y)
        slider.event_generate("<B1-Motion>",x=0,y=y)
        slider.event_generate("<ButtonRelease-1>",x=0,y=y)
        self.assertEqual(u.line.speed_slider.get(),-2)
        self.assertEqual(u.speed_label.get(),"0.25×")
        self.assertNotEqual(u.movie_job,previous_job)
        rendered=u.result
        axes=u.map.ax
        u.play_button.invoke()
        self.assertIs(u.result,rendered)
        self.assertIs(u.map.ax,axes)
        self.assertEqual((u.lo.get(),u.hi.get()),("2","4"))
        self.assertEqual(u.frame_label.get(),"t = 3")
        u.play_button.invoke();u.tabs.select(u.line);self.root.update()
        self.assertIsNone(u.movie_saved)
        self.assertIs(u.result,rendered)

    def test_volume_slice_and_full_grid_scroll(self):
        u=self.ui;u.file.close();u.file=None
        data=np.arange(82*47*3*4,dtype=float).reshape(82,47,3,4)
        with h5py.File(self.path,"a") as f:f["volume"]=data
        u.open(self.path);self.root.update();self.select("volume")
        self.assertEqual(u.roles,[0,1,3])
        u.lo.set("1");u.hi.set("2");u.compute()
        self.wait(lambda:u.result[2].end==2)
        u.slice_value.set("2");u.apply_slice()
        self.wait(lambda:u.result[2].fixed[2]==2)
        np.testing.assert_array_equal(u.result[0],data[:,:,2,1:3].mean(-1).T)
        for cmap in ("twilight","twilight_shifted","hsv"):
            u.palette.set(cmap);u.draw_map()
            self.assertEqual(u.map.ax.collections[0].cmap.name,cmap)
        u.kind.set("Time trace");u.change_kind()
        np.testing.assert_array_equal(u.line_data()[1],data[0,0,2,:])
        u.tabs.select(u.grid);self.root.update()
        g=u.grid;g.scroll(0,"moveto",1);g.scroll(1,"moveto",1)
        self.assertEqual(g.data[-1][0],"81");self.assertEqual(g.data[0][-1],"46")
        self.assertEqual(float(g.data[-1][-1]),data[-1,-1,2,3])
        g.transpose();g.scroll(0,"moveto",1);g.scroll(1,"moveto",1)
        self.assertEqual(g.data[-1][0],"46");self.assertEqual(g.data[0][-1],"81")
        g.scroll(0,"moveto",0);g.scroll(1,"moveto",0)
        self.assertEqual(float(g.data[1][1]),data[0,0,2,3])

    def test_profile_movie_and_log_magnitudes(self):
        u=self.ui;u.file.close();u.file=None
        signed=-self.data-1
        with h5py.File(self.path,"a") as f:
            f["field"][...]=signed
            f["profile"][...]=signed[:,0,:]
        u.open(self.path);self.root.update();self.select("field")
        u.log.set(True);u.draw_map()
        self.assertEqual(u.map.ax.collections[0].norm.vmin,abs(signed[0,0,-1]))
        self.select("profile")
        original=u.result
        u.line_log.set(True);u.draw_line()
        u.lo.set("1");u.hi.set("3");u.profile_play.invoke()
        self.wait(lambda:u.frame_label.get()=="t = 2")
        np.testing.assert_array_equal(u.line.ax.lines[0].get_ydata(),abs(signed[:,0,2]))
        np.testing.assert_array_equal(u.line_data()[1],signed[:,0,2])
        u.profile_play.invoke()
        self.assertEqual(u.frame_label.get(),"t = 2")
        np.testing.assert_allclose(u.line.ax.lines[0].get_ydata(),abs(signed[:,0,2]))

    def test_percentile_movie_scale(self):
        u=self.ui;self.select("field")
        position=(u.play_button.winfo_rootx(),u.play_button.winfo_rooty())
        u.lo.set("2");u.hi.set("4");u.play_button.invoke()
        limits=np.percentile(self.data[:,:,2:5],[1,99])
        for frame in (2,3):
            self.wait(lambda:u.frame_label.get()==f"t = {frame}" and u.movie_scales[0] is not None)
            norm=u.map.ax.collections[0].norm
            np.testing.assert_allclose([norm.vmin,norm.vmax],limits)
        u.play_button.invoke()
        u.tabs.select(u.line);self.root.update()
        self.assertEqual((u.profile_play.winfo_rootx(),u.profile_play.winfo_rooty()),position)
        u.profile_play.invoke()
        for frame in (2,3):
            self.wait(lambda:u.frame_label.get()==f"t = {frame}" and u.movie_scales[0] is not None)
            np.testing.assert_allclose(u.line.ax.get_ylim(),np.percentile(self.data[0,:,2:5],[1,99]))
        u.profile_play.invoke()

    def test_movie_face_cuts_and_trace(self):
        u=self.ui;self.select("field")
        u.tabs.select(u.line);self.root.update()
        for mode,expected in (("Axial profile",self.data[0,:,:]),("Radial profile",self.data[:,0,:])):
            u.mode_buttons[mode].invoke()
            u.lo.set("2");u.hi.set("3");u.profile_play.invoke()
            for step in (2,3,2):
                self.wait(lambda:u.frame_label.get()==f"t = {step}")
                np.testing.assert_array_equal(u.line.ax.lines[0].get_ydata(),expected[:,step])
            u.profile_play.invoke()
        for dataset in ("field","signal"):
            self.select(dataset);u.tabs.select(u.line);self.root.update()
            u.mode_buttons["Time trace"].invoke()
            u.lo.set("1");u.hi.set("3");u.profile_play.invoke()
            self.wait(lambda:u.frame_label.get()=="t = 2")
            self.assertEqual(list(u.trace_marker.get_xdata()),[2,2])
            u.profile_play.invoke();self.assertIsNone(u.movie_saved)
            self.assertIn(u.trace_marker,u.line.ax.lines)
            self.assertEqual(list(u.trace_marker.get_xdata()),[2,2])

    def test_saved_dimension_label(self):
        import json
        u=self.ui;self.select("field");u.settings()
        dialog=next(w for w in self.root.winfo_children() if isinstance(w,tk.Toplevel))
        panel=dialog.winfo_children()[0]
        names=sorted((w for w in panel.winfo_children() if w.winfo_class()=="TEntry"
                      and int(w.grid_info()["column"])==3),key=lambda w:int(w.grid_info()["row"]))
        names[1].insert(0,"radius")
        next(w for w in panel.winfo_children() if w.winfo_class()=="TButton").invoke()
        self.assertEqual(json.loads(u.config_file.read_text())["group_axes"]["/"]["3"]["names"][1],"radius")
        self.assertIn("radius",u.map.ax.get_xlabel())
        self.select("profile");self.select("field")
        self.assertIn("radius",u.grid.labels[1])
        self.assertIn("radius =",u.field_readout(1,1))

    def test_time_first_group_profile(self):
        u=self.ui;u.file.close();u.file=None
        values=np.arange(21).reshape(3,7)
        with h5py.File(self.path,"a") as f:
            f["eFldM_data/E"]=values
            f["other_data/E"]=values
        u.open(self.path);self.root.update()
        for group in ("eFldM_data","other_data"):
            node=next(i for i,path in u.items.items() if path=="/"+group)
            u.populate(node)
        self.select("eFldM_data/E")
        self.assertEqual(u.roles,[1,None,0])
        np.testing.assert_array_equal(u.line_data()[1],values[-1])
        u.profile_play.invoke()
        self.wait(lambda:u.frame_label.get()=="t = 1")
        np.testing.assert_array_equal(u.line.ax.lines[0].get_ydata(),values[1,:])
        u.profile_play.invoke()
        u.lo.set("0");u.hi.set("1");u.compute()
        self.wait(lambda:(u.result[2].start,u.result[2].end)==(0,1))
        np.testing.assert_array_equal(u.line_data()[1],values[:2].mean(0))
        self.select("other_data/E");self.assertEqual(u.roles,[0,None,1])
        u.settings()
        dialog=next(w for w in self.root.winfo_children() if isinstance(w,tk.Toplevel))
        panel=dialog.winfo_children()[0]
        boxes=sorted((w for w in panel.winfo_children() if w.winfo_class()=="TCombobox"
                      and int(w.grid_info()["column"])==4),key=lambda w:int(w.grid_info()["row"]))
        boxes[0].set("Coordinate 4");boxes[1].set("Coordinate 1")
        next(w for w in panel.winfo_children() if w.winfo_class()=="TButton").invoke()
        self.wait(lambda:u.result is not None)
        self.select("profile");self.assertEqual(u.roles,[0,None,1])
        self.select("other_data/E");self.assertEqual(u.roles,[1,None,0])
        np.testing.assert_array_equal(u.line_data()[1],values[-1])

    def test_nested_face_movie_starts_while_scale_pending(self):
        from unittest.mock import patch
        import threading
        import viewer
        u=self.ui;u.file.close();u.file=None
        values=np.zeros((4,256))
        values[:,17]=[10,20,30,40]
        with h5py.File(self.path,"a") as f:
            f.create_dataset("efldM/wall/J",data=values,chunks=(1,256))
        u.open(self.path);self.root.update()
        for path in ("/efldM","/efldM/wall"):
            u.populate(next(i for i,name in u.items.items() if name==path))
        self.select("efldM/wall/J")
        self.assertEqual(u.roles,[1,None,0])
        self.assertFalse(u.profile_play.instate(["disabled"]))
        gate=threading.Event()
        original=viewer.movie_limits
        def delayed(*args):
            gate.wait(5)
            return original(*args)
        with patch.object(viewer,"movie_limits",delayed):
            try:
                u.profile_play.invoke()
                self.wait(lambda:u.frame_label.get()=="t = 1")
                np.testing.assert_array_equal(u.line.ax.lines[0].get_ydata(),values[1])
            finally:gate.set()
            self.wait(lambda:u.movie_scales[0] is not None)
            self.assertGreater(u.movie_scales[0][1],30)
            u.profile_play.invoke()

    def test_table_opens_at_display_origin(self):
        u=self.ui;self.select("field");g=u.grid
        u.tabs.select(g);self.root.update()
        g.transpose();g.origin.set("3, 2, 6");g.render()
        u.tabs.select(u.map);self.root.update()
        u.tabs.select(g);self.root.update()
        self.assertEqual(g.axes(),[1,0])
        self.assertEqual(g.indices(),[0,0,6])
        self.assertEqual(float(g.data[1][1]),self.data[0,0,6])
        self.select("profile")
        u.tabs.select(g);self.root.update()
        self.assertEqual(g.indices(),[0,0])
        self.assertEqual(g.data[0][1],"0")

    def test_profiles(self):
        u=self.ui;self.select("profile");u.lo.set("1");u.hi.set("5");u.compute()
        self.wait(lambda:u.result[2].end==5)
        np.testing.assert_allclose(u.line_data()[1],self.data[:,0,1:6].mean(-1))
        self.click(2);self.click(4)
        self.assertEqual(u.spatial_range,(2,4))
        self.select("signal");self.click(2);self.click(7)
        self.wait(lambda:u.result[2].end==7)
        self.assertAlmostEqual(u.scalar_mean,self.data[1,0,2:8].mean())

    def test_descending_grid_corner_registration(self):
        u=self.ui;u.file.close();u.file=None
        with h5py.File(self.path,"a") as f:
            ds=f["field"]
            for i,(name,v) in enumerate((("z",np.arange(7)[::-1]),("r",np.arange(5)[::-1]))):
                coord=f.create_dataset(name,data=v);coord.make_scale(name);ds.dims[i].attach_scale(coord)
            ds[2:5,1:4,-1]=0
        u.open(self.path);self.root.update();self.select("field")
        self.assertEqual((u.lo.get(),u.hi.get()),("10","10"))
        a,coords,s=u.result
        for z in (0,6):
            for r in (0,4):
                self.assertEqual(a[r,z],self.data[z,r,-1])
                pos=u.map.ax.transData.transform((coords[0][r],coords[1][z]))
                bounds=u.map.ax.bbox
                np.testing.assert_allclose(pos,[bounds.x0 if r else bounds.x1,bounds.y0 if z else bounds.y1])
        self.root.update();u.map.canvas.draw()
        pixels=np.asarray(u.map.canvas.buffer_rgba())
        px,py=u.map.ax.transData.transform((coords[0][2],coords[1][3])).astype(int)
        np.testing.assert_array_equal(pixels[pixels.shape[0]-1-py,px,:3],[255,255,255])

    def test_wheel_grid_time_and_live_cut(self):
        u=self.ui;self.select("field")
        self.assertEqual(u.grid.time.get(),"10")
        u.tabs.select(u.grid);self.root.update()
        u.grid.timebox.event_generate("<Button-4>");self.root.update()
        self.assertEqual(u.grid.time.get(),"0")
        self.assertEqual(float(u.grid.data[1][1]),self.data[0,0,0])
        u.grid.transpose();u.grid.timebox.event_generate("<Button-5>");self.root.update()
        self.assertEqual(u.grid.time.get(),"10")
        self.assertEqual(float(u.grid.data[2][3]),self.data[2,1,10])
        u.time_controls[1].event_generate("<MouseWheel>",delta=120)
        self.root.update()
        self.assertEqual(u.result[2].end,10)
        u.time_controls[2].invoke()
        self.wait(lambda:u.result[2].end==0)
        self.assertEqual(u.lo.get(),"0")
        u.tabs.select(u.line);self.root.update()
        u.mode_buttons["Axial profile"].invoke()
        u.cut.set("3");self.wait(lambda:u.z==3)
        np.testing.assert_allclose(u.line_data()[1],self.data[3,:,0])
        self.select("signal");self.assertEqual("Indices 0–10 · Average = 60",u.selection_text.get())
