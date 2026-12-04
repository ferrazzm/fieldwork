"""fieldwork desktop HDF5 viewer."""
import csv
import json
import math
import os
import queue
import re
import sys
import threading
from dataclasses import asdict, replace
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import h5py
import numpy as np
import matplotlib as mpl
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.colors import Normalize, LogNorm
from matplotlib.figure import Figure
from PIL import Image, ImageTk, ImageDraw

from fields import Selection, axis_info, field, last_useful_step, movie_limits, string
from grid import ArrayGrid, index_spinbox

ASSETS=Path(__file__).resolve().parent
from appearance import INK, MUTED, TEAL as ACCENT, MIST as PALE, NAVY, PANEL, MINT, theme, header_pattern, interface_font
PALETTES=("jet","viridis","plasma","magma","cividis","turbo","coolwarm","gray","twilight","twilight_shifted","hsv")
mpl.rcParams.update({"font.family":"DejaVu Sans","mathtext.fontset":"dejavusans","mathtext.fallback":None,"axes.formatter.use_mathtext":True,"axes.spines.top":False,
                     "axes.spines.right":False,"axes.edgecolor":"#bac3d3","axes.labelcolor":INK,
                     "xtick.color":MUTED,"ytick.color":MUTED,"axes.labelsize":13,"axes.labelpad":6,
                     "figure.facecolor":"white","savefig.bbox":"tight"})


def is_face_history(ds):
    return ds.ndim==2 and any(part.casefold() in ("efldm","efldm_data")
                              for part in ds.parent.name.split("/"))


def math_label(name,unit="",magnitude=False):
    # Keep HDF5 names literal inside math text; handle conventional subscripts separately.
    symbols={"z":"z","r":"r","t":"t","time":"t","n_e":r"n_{e}","T_e":r"T_{e}","J_z":r"J_{z}"}
    def literal(value):
        # MathText supports a smaller alphabet than LaTeX; avoid interpreting input as commands.
        text=re.sub(r"[^\w .+−/%°⁰¹²³⁴⁵⁶⁷⁸⁹⁻-]"," ",str(value),flags=re.UNICODE)
        return r"\mathrm{"+text.replace("_",r"\_").replace(" ",r"\,").replace("%",r"\%")+"}"
    body=symbols[name] if name in symbols else literal(name)
    if name not in symbols and re.fullmatch(r"[A-Za-z]_[a-zA-Z0-9]+",name):
        base,sub=name.split("_",1)
        body=base+"_{"+literal(sub)+"}"
    if magnitude:body=r"\left|"+body+r"\right|"
    if unit:
        supers=str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺","0123456789-+")
        parts=re.split(r"(?:\^\{?([+-]?\d+)\}?|([⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+))",unit)
        unit_tex=""
        for i,part in enumerate(parts):
            if not part:continue
            unit_tex+=literal(part) if i%3==0 else "^{"+part.translate(supers)+"}"
        body+=r"\;["+unit_tex+"]"
    return "$"+body+"$"


class PlotPanel(ttk.Frame):
    def __init__(self,parent):
        super().__init__(parent,padding=(10,8))
        self.controls=ttk.Frame(self);self.controls.pack(fill="x",pady=(1,9))
        self.fig=Figure(figsize=(6.4,4.2),layout="constrained")
        self.canvas=FigureCanvasTkAgg(self.fig,self)
        self.toolbar=NavigationToolbar2Tk(self.canvas,self,pack_toolbar=False)
        self.toolbar.configure(bg="#edf3f3",borderwidth=0)
        for item in self.toolbar.winfo_children():
            options=item.keys()
            if "background" in options:item.configure(background="#edf3f3")
            if "activebackground" in options:item.configure(activebackground="#c9e6de")
            if "highlightthickness" in options:item.configure(highlightthickness=0)
            if "relief" in options:item.configure(relief="flat")
        self.toolbar.pack(side="bottom",fill="x")
        widget=self.canvas.get_tk_widget()
        widget.pack(fill="both",expand=True)
        widget.bind("<Map>",lambda e:self.after_idle(self.fit),add="+")
        self.ax=None

    def fit(self):
        w=self.canvas.get_tk_widget()
        if w.winfo_width()>1 and w.winfo_height()>1:
            self.fig.set_size_inches(w.winfo_width()/self.fig.dpi,w.winfo_height()/self.fig.dpi,forward=False)
            self.canvas.draw_idle()

    def reset(self):
        self.fig.clear();self.ax=None
        self.toolbar.update()

    def note(self,text):
        self.reset()
        self.fig.text(.5,.5,text,ha="center",va="center",color=MUTED,wrap=True)
        self.canvas.draw_idle()


class Viewer:
    def __init__(self,root):
        self.root=root
        root.title("fieldwork")
        scale=max(1,root.winfo_fpixels("1i")/96)
        width=min(round(1200*scale),int(root.winfo_screenwidth()*.96))
        height=min(round(790*scale),int(root.winfo_screenheight()*.90))
        root.geometry(f"{width}x{height}");root.minsize(min(width,round(900*scale)),min(height,round(600*scale)))
        self.file=self.ds=self.result=self.cancel=None
        self.items={};self.serial=0;self.queue=queue.Queue()
        self.axes=[];self.roles=[];self.fixed=[];self.member="";self.scalar_mean=None
        self.pending=None;self.spatial_range=None;self.trace_cache=None
        self.trace_window=None;self.mean_key=None;self.mean_cancel=None;self.mean_value=None
        self.movie_saved=None;self.movie_job=None;self.movie_bounds=None
        self.config_file=Path(os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME") or (Path.home()/".config"))/"Fieldwork"/"display.json"
        try:config=json.loads(self.config_file.read_text())
        except (OSError,ValueError):config={}
        if not isinstance(config,dict):config={}
        self.group_axes=config.get("group_axes",{})
        if not isinstance(self.group_axes,dict):self.group_axes={}
        palette=config.get("palette","jet")
        self.axis_names=config.get("axis_names",{})
        if not isinstance(self.axis_names,dict):self.axis_names={}
        self.palette=tk.StringVar(value=palette if palette in PALETTES else "jet")
        self.lo=tk.StringVar(value="0");self.hi=tk.StringVar(value="0")
        self.lines=tk.StringVar(value="0");self.stride=tk.StringVar(value="1")
        self.kind=tk.StringVar(value="Axial profile");self.cut=tk.StringVar(value="0")
        self.log=tk.BooleanVar();self.line_log=tk.BooleanVar();self.x_log=tk.BooleanVar()
        self.status=tk.StringVar(value="Ready")
        self.title=tk.StringVar(value="Open an HDF5 file")
        self.details=tk.StringVar();self.filename=tk.StringVar(value="No file open")
        self.selection_text=tk.StringVar()
        self.style()
        dpi=max(1,root.winfo_fpixels("1i")/96)
        mark=Image.open(ASSETS/"mark256.png")
        self.icon=ImageTk.PhotoImage(mark.resize((int(38*dpi),int(38*dpi)),Image.Resampling.LANCZOS))
        root.iconphoto(True,tk.PhotoImage(master=root,file=str(ASSETS/"mark128.png")))
        top=tk.Frame(root,bg=NAVY);top.pack(fill="x")
        header_pattern(top)
        top.columnconfigure((0,2),weight=1,uniform="header")
        brand=tk.Frame(top,bg=NAVY);brand.grid(row=0,column=1,pady=11)
        tk.Label(brand,image=self.icon,bg=NAVY).pack(side="left",padx=(0,8))
        tk.Label(brand,text="fieldwork",fg="white",bg=NAVY,font=(self.font,19,"bold")).pack(side="left")
        ttk.Button(top,text="Open file…",command=self.open_dialog,style="Header.TButton").grid(row=0,column=2,sticky="e",padx=18,pady=9)
        ttk.Label(root,textvariable=self.status,style="Status.TLabel",padding=(16,5)).pack(side="bottom",fill="x")
        body=ttk.Panedwindow(root,orient="horizontal");body.pack(fill="both",expand=True)
        side=ttk.Frame(body,padding=(12,17),style="Sidebar.TFrame");body.add(side,weight=0)
        ttk.Label(side,text="File browser",style="SidebarTitle.TLabel").pack(anchor="w")
        ttk.Label(side,textvariable=self.filename,style="Sidebar.TLabel",wraplength=200).pack(anchor="w",pady=(2,10))
        self.query=tk.StringVar()
        self.search_index=None;self.search_cancel=None;self.search_matches=[]
        ttk.Label(side,text="Search fields",style="Sidebar.TLabel").pack(anchor="w")
        self.search_entry=ttk.Entry(side,textvariable=self.query)
        self.search_entry.pack(fill="x",pady=(2,6))
        self.search_box=ttk.Frame(side)
        self.matches=tk.Listbox(self.search_box,bg=PANEL,fg="white",selectbackground="#304e60",selectforeground=MINT,exportselection=False,borderwidth=0,
                                highlightthickness=0,activestyle="dotbox")
        scroll=ttk.Scrollbar(self.search_box,orient="vertical",command=self.matches.yview)
        scroll.pack(side="right",fill="y");self.matches.configure(yscrollcommand=scroll.set)
        self.matches.pack(fill="both",expand=True)
        self.search_entry.bind("<Return>",self.open_match)
        self.matches.bind("<ButtonRelease-1>",self.open_match)
        self.matches.bind("<Return>",self.open_match)
        self.search_entry.bind("<Down>",self.focus_matches)
        self.search_entry.bind("<Escape>",lambda e:self.query.set(""))
        self.matches.bind("<Escape>",lambda e:self.query.set(""))
        self.query.trace_add("write",self.filter_fields)
        box=self.browser_box=ttk.Frame(side);box.pack(fill="both",expand=True)
        self.tree=ttk.Treeview(box,show="tree",selectmode="browse",style="File.Treeview")
        self.tree.column("#0",width=int(190*dpi),minwidth=int(115*dpi))
        for orient,side_,dim,method in (("vertical","right","y",self.tree.yview),("horizontal","bottom","x",self.tree.xview)):
            s=ttk.Scrollbar(box,orient=orient,command=method);s.pack(side=side_,fill=dim)
            self.tree.configure(**{dim+"scrollcommand":s.set})
        self.tree.pack(fill="both",expand=True)
        self.tree.bind("<KeyPress>",self.type_prefix)
        self.tree.bind("<<TreeviewOpen>>",self.expand);self.tree.bind("<<TreeviewSelect>>",self.select)
        main=ttk.Frame(body,padding=(16,15));body.add(main,weight=1)
        hdr=ttk.Frame(main);hdr.pack(fill="x")
        ttk.Label(hdr,textvariable=self.title,style="Title.TLabel").pack(side="left")
        ttk.Button(hdr,text="Settings…",command=self.settings).pack(side="right")
        ttk.Label(main,textvariable=self.details,style="Muted.TLabel").pack(anchor="w",pady=(1,10))
        self.empty=ttk.Frame(main,padding=35);self.empty.pack(fill="both",expand=True)
        center=ttk.Frame(self.empty);center.place(relx=.5,rely=.46,anchor="center")
        self.hero=ImageTk.PhotoImage(mark.resize((int(76*dpi),int(76*dpi)),Image.Resampling.LANCZOS))
        ttk.Label(center,image=self.hero).pack()
        ttk.Label(center,text="Choose a file to explore",style="Title.TLabel").pack(pady=(14,8))
        ttk.Button(center,text="Browse HDF5 files…",command=self.open_dialog,style="Primary.TButton").pack()
        self.workspace=ttk.Frame(main)
        timebar=ttk.Frame(self.workspace,padding=(6,7),style="Bar.TFrame");timebar.pack(fill="x",pady=(0,10))
        ttk.Label(timebar,text="Time average",style="Section.TLabel").pack(side="left",padx=(4,8))
        self.time_controls=[]
        for label,var in (("First index",self.lo),("Last index",self.hi)):
            ttk.Label(timebar,text=label).pack(side="left",padx=(8,3))
            w=index_spinbox(timebar,var,lambda v=var:self.step_window(v))
            w.pack(side="left")
            w.bind("<Return>",lambda e:self.compute())
            self.time_controls.append(w)
        w=ttk.Button(timebar,text="Apply",style="Primary.TButton",command=self.compute)
        w.pack(side="left",padx=8);self.time_controls.append(w)
        ttk.Button(timebar,text="Cancel",command=self.stop).pack(side="left")
        self.time_info=tk.StringVar()
        ttk.Label(timebar,textvariable=self.time_info,style="Muted.TLabel").pack(side="left",padx=9)
        self.slice_bar=ttk.Frame(self.workspace)
        self.slice_label=ttk.Label(self.slice_bar);self.slice_label.pack(side="left",padx=(8,4))
        self.slice_value=tk.StringVar(value="0");self.slice_dim=None
        self.slice_box=index_spinbox(self.slice_bar,self.slice_value,self.apply_slice)
        self.slice_box.pack(side="left")
        self.slice_box.bind("<Return>",lambda e:self.apply_slice())
        self.tabs=ttk.Notebook(self.workspace);self.tabs.pack(fill="both",expand=True)
        self.map=PlotPanel(self.tabs);self.line=PlotPanel(self.tabs)
        self.map.fig.set_layout_engine("compressed",w_pad=.035,h_pad=.035)
        self.grid=ArrayGrid(self.tabs,self.status.set)
        for panel,name in ((self.map,"Contour"),(self.line,"Profile"),(self.grid,"Array table")):
            self.tabs.add(panel,text=name)
        self.frame_label=tk.StringVar()
        self.movie_speed=tk.DoubleVar(value=0)
        self.speed_label=tk.StringVar(value="1×")
        def movie_toolbar(panel,export_label,export):
            row=panel.controls
            leading=ttk.Frame(row);leading.grid(row=0,column=0,sticky="w")
            play=ttk.Button(row,text="Play movie",command=self.toggle_movie,state="disabled")
            play.grid(row=0,column=1,padx=10)
            speed=ttk.Frame(row)
            speed.grid(row=0,column=2,sticky="w")
            ttk.Label(speed,text="Speed").pack(side="left")
            panel.speed_slider=ttk.Scale(speed,style="Movie.Horizontal.TScale",from_=-2,to=2,
                      length=self.speed_track.width(),variable=self.movie_speed,
                      command=self.change_movie_speed)
            panel.speed_slider.pack(side="left",padx=4)
            ttk.Label(speed,textvariable=self.speed_label,width=5,anchor="center",style="Speed.TLabel").pack(side="left")
            ttk.Label(row,textvariable=self.frame_label,style="Muted.TLabel").grid(row=0,column=3,sticky="w")
            row.columnconfigure(3,weight=1)
            ttk.Button(row,text=export_label,command=export).grid(row=0,column=4,sticky="e")
            return leading,play

        c,self.play_button=movie_toolbar(self.map,"Export field…",self.export_field)
        ttk.Checkbutton(c,text="Log contour",variable=self.log,command=self.draw_map).pack(side="left")
        ttk.Label(c,text="Contour lines").pack(side="left",padx=(15,4))
        w=index_spinbox(c,self.lines,self.draw_map,width=4);w.configure(to=100);w.pack(side="left")
        w.bind("<Return>",lambda e:self.draw_map())
        modes,self.profile_play=movie_toolbar(self.line,"Export CSV…",self.export_line)
        self.mode_buttons={}
        for name,caption in (("Axial profile","Axial"),("Radial profile","Radial"),("Time trace","Time trace")):
            button=ttk.Radiobutton(modes,text=caption,value=name,variable=self.kind,command=self.change_kind,style="Mode.TRadiobutton")
            button.pack(side="left",padx=1)
            self.mode_buttons[name]=button
        root.update_idletasks()
        leading_width=max(c.winfo_reqwidth(),modes.winfo_reqwidth())
        header_height=max(c.winfo_reqheight(),modes.winfo_reqheight(),self.play_button.winfo_reqheight())
        for panel in (self.map,self.line):
            panel.controls.columnconfigure(0,minsize=leading_width)
            panel.controls.rowconfigure(0,minsize=header_height)
        c=ttk.Frame(self.line.controls)
        c.grid(row=1,column=0,columnspan=4,sticky="w",pady=(4,0))
        self.cut_label=ttk.Label(c,text="Cut index");self.cut_label.pack(side="left",padx=(10,3))
        self.cut_entry=index_spinbox(c,self.cut,self.apply_cut,width=4)
        self.cut_entry.pack(side="left")
        self.trace_z=tk.StringVar(value="0")
        self.z_controls=ttk.Frame(c)
        self.z_caption=ttk.Label(self.z_controls,text="z index");self.z_caption.pack(side="left",padx=(8,3))
        self.z_step=index_spinbox(self.z_controls,self.trace_z,self.apply_cut,width=4)
        self.z_step.pack(side="left")
        self.trace_z.trace_add("write",self.queue_cut)
        self.cut_job=None
        self.cut.trace_add("write",self.queue_cut)
        ttk.Checkbutton(c,text="Log X",variable=self.x_log,command=self.draw_line).pack(side="left",padx=(8,0))
        ttk.Checkbutton(c,text="Log Y",variable=self.line_log,command=self.draw_line).pack(side="left",padx=8)
        ttk.Label(self.line,textvariable=self.selection_text,style="Muted.TLabel").pack(side="bottom",before=self.line.toolbar,fill="x",pady=3)
        self.map.canvas.mpl_connect("button_press_event",self.click_map)
        self.line.canvas.mpl_connect("button_press_event",self.click_line)
        self.tabs.bind("<<NotebookTabChanged>>",lambda e:self.active_tab())
        root.bind("<Control-o>",lambda e:self.open_dialog())
        root.protocol("WM_DELETE_WINDOW",self.close)
        self.timer=root.after(80,self.poll)

    def style(self):
        s=ttk.Style();s.theme_use("clam")
        self.font=interface_font(self.root)
        s.configure(".",background="white",foreground=INK,font=(self.font,10))
        s.configure("TFrame",background="white");s.configure("Bar.TFrame",background="white")
        s.configure("TButton",background="#edf0fa",borderwidth=0,padding=(10,6))
        s.map("TButton",background=[("active","#dce2f5")])
        s.configure("Primary.TButton",background=ACCENT,foreground="white",font=(self.font,10,"bold"))
        s.map("Primary.TButton",background=[("active","#343798"),("disabled","#a1a5ba")])
        self.style_speed_slider(s)
        for edge, side in (("Vertical","top"),("Horizontal","left")):
            name=edge+".TScrollbar"
            s.layout(name,[(edge+".Scrollbar.trough",{"sticky":"nswe","children":[
                (edge+".Scrollbar.thumb",{"side":side,"expand":True,"sticky":"nswe"})]})])
            s.configure(name,background="#a4b2cd",troughcolor="#f1f4f9",bordercolor="#f1f4f9",
                        lightcolor="#a4b2cd",darkcolor="#a4b2cd",arrowsize=11,gripcount=0)
            s.map(name,background=[("active","#7283a6")])
        s.configure("TCombobox",padding=4,arrowsize=12,arrowcolor=ACCENT,bordercolor="#cbd3e5",
                    lightcolor="white",darkcolor="white",fieldbackground="white")
        s.configure("Step.TButton",padding=(4,2),width=2,background="#e9edf9",foreground=ACCENT)
        s.configure("TNotebook.Tab",padding=(16,7),background=PALE)
        s.map("TNotebook.Tab",background=[("selected",ACCENT)],foreground=[("selected","white")])
        s.layout("Mode.TRadiobutton",s.layout("TButton"))
        s.configure("Mode.TRadiobutton",padding=(8,5),background=PALE)
        s.map("Mode.TRadiobutton",background=[("selected",ACCENT)],foreground=[("selected","white"),("disabled",MUTED)])
        s.configure("Title.TLabel",font=(self.font,18,"bold"));s.configure("Section.TLabel",font=(self.font,11,"bold"))
        s.configure("Muted.TLabel",foreground=MUTED);s.configure("Status.TLabel",background=PALE,foreground=INK)
        h=int(self.root.winfo_fpixels("1i")*.29)
        s.configure("Treeview",background="white",fieldbackground="white",rowheight=h,borderwidth=0)
        size=max(14,round(self.root.winfo_fpixels("1i")*.16))
        self.chevrons=[]
        for points in (((6,3),(10,7),(6,11)),((3,5),(7,9),(11,5)),()):
            icon=Image.new("RGBA",(56,56))
            if points:
                ImageDraw.Draw(icon).line([(4*x,4*y) for x,y in points],fill="#a9c1cf",width=7)
            self.chevrons.append(ImageTk.PhotoImage(icon.resize((size,size),Image.Resampling.LANCZOS)))
        closed,opened,leaf=self.chevrons
        s.element_create("FileTree.indicator","image",closed,("user2",leaf),("user1",opened),sticky="w")
        s.layout("File.Treeview.Item",[("Treeitem.padding",{"sticky":"nswe","children":[
            ("FileTree.indicator",{"side":"left"}),("Treeitem.image",{"side":"left"}),
            ("Treeitem.text",{"side":"left","sticky":"nswe"})]})])
        s.configure("Data.Treeview",font=("Consolas" if sys.platform=="win32" else "DejaVu Sans Mono",10))
        s.configure("Treeview.Heading",background="#e5e9f4",padding=4)
        s.map("Treeview",background=[("selected","#dce3ff")],foreground=[("selected","#121645")])

        theme(self,s)

    def style_speed_slider(self,style):
        dpi=self.root.winfo_fpixels("1i")/96
        width,height=round(96*dpi),round(24*dpi)
        self.speed_track=ImageTk.PhotoImage(Image.new("RGBA",(width,height)))
        self.paint_speed_track(0)
        self.speed_thumbs=[]
        for halo in (None,"#d6f3eb","#b6e4d7"):
            thumb=Image.new("RGBA",(96,96))
            draw=ImageDraw.Draw(thumb)
            if halo:draw.ellipse((4,4,91,91),fill=halo)
            draw.ellipse((19,19,76,76),fill=ACCENT)
            draw.ellipse((33,33,62,62),fill="white")
            self.speed_thumbs.append(ImageTk.PhotoImage(thumb.resize((height,height),Image.Resampling.LANCZOS)))
        normal,hover,focus=self.speed_thumbs
        style.element_create("Movie.trough","image",self.speed_track)
        style.element_create("Movie.slider","image",normal,("pressed",focus),("focus",focus),("active",hover))
        style.layout("Movie.Horizontal.TScale",[("Movie.trough",{"sticky":"ew","children":[
            ("Movie.slider",{"side":"left","sticky":""})]})])
        style.configure("Speed.TLabel",foreground=ACCENT,background="#e3f3ed",padding=(2,2),
                        font=(self.font,9,"bold"))

    def paint_speed_track(self,value):
        width,height=self.speed_track.width(),self.speed_track.height()
        rail=Image.new("RGBA",(4*width,4*height))
        draw=ImageDraw.Draw(rail)
        left,right=2*height,4*width-2*height
        center=2*height
        radius=max(4,round(height/3))
        end=round(left+(right-left)*(value+2)/4)
        draw.rounded_rectangle((left-radius,center-radius,right+radius,center+radius),
                               radius=radius,fill="#dce1ed")
        draw.rounded_rectangle((left-radius,center-radius,end+radius,center+radius),
                               radius=radius,fill=ACCENT)
        self.speed_track.paste(rail.resize((width,height),Image.Resampling.LANCZOS))

    def open_dialog(self):
        path=filedialog.askopenfilename(filetypes=[("HDF5 files","*.h5 *.hdf5 *.hdf *.he5"),("All files","*")])
        if path:self.open(path)

    def open(self,path):
        try:f=h5py.File(path,"r")
        except (OSError,ValueError) as exc:return messagebox.showerror("Open file",str(exc))
        self.invalidate()
        if self.search_cancel:self.search_cancel.set()
        if self.file:self.file.close()
        self.search_index=self.search_cancel=None;self.query.set("")
        self.file=f;self.ds=None;self.filename.set(Path(path).name)
        self.tree.delete(*self.tree.get_children());self.items.clear()
        self.add_children("",f,"/")
        self.empty.pack_forget();self.workspace.pack(fill="both",expand=True)
        self.select(overview=True)
    def type_prefix(self,event):
        if event.char and event.char.isprintable() and not event.state & 0x0c:
            self.search_entry.focus_set()
            self.query.set(event.char);self.search_entry.icursor("end")
            return "break"

    def focus_matches(self,event):
        if self.search_matches:self.matches.focus_set()
        return "break"

    def filter_fields(self,*args):
        prefix=self.query.get().strip().casefold()
        self.search_matches=[]
        if not prefix or self.file is None:
            self.search_box.pack_forget();self.browser_box.pack(fill="both",expand=True)
            return
        self.browser_box.pack_forget();self.search_box.pack(fill="both",expand=True)
        self.matches.delete(0,"end")
        if self.search_index is None:
            self.matches.insert("end","Searching…")
            if self.search_cancel is not None:return
            stop=self.search_cancel=threading.Event()
            filename=self.file.filename
            def scan():
                paths=[]
                def visit(path,obj):
                    if stop.is_set():return True
                    if isinstance(obj,h5py.Dataset):paths.append("/"+path)
                try:
                    with h5py.File(filename,"r") as f:f.visititems(visit)
                    self.queue.put((stop,"search",paths))
                except (OSError,RuntimeError) as exc:self.queue.put((stop,"search_error",str(exc)))
            threading.Thread(target=scan,daemon=True).start()
            return
        self.search_matches=[p for p in self.search_index if p.rsplit("/",1)[-1].casefold().startswith(prefix)]
        if self.search_matches:
            self.matches.insert("end",*(p.rsplit("/",1)[-1]+"   "+p.rsplit("/",1)[0] for p in self.search_matches))
            self.matches.selection_set(0);self.matches.activate(0)
        else:self.matches.insert("end","No matching fields")

    def open_match(self,event=None):
        selection=self.matches.curselection()
        if not selection or not self.search_matches:return "break"
        path=self.search_matches[selection[0]]
        self.query.set("")
        parent=""
        for name in path.strip("/").split("/"):
            if parent:self.populate(parent)
            node=next((n for n in self.tree.get_children(parent) if self.tree.item(n,"text")==name),None)
            if node is None:return "break"
            parent=node
        self.tree.see(node);self.tree.focus(node);self.tree.selection_set(node);self.tree.focus_set()
        return "break"

    def add(self,parent,name,obj):
        node = self.tree.insert(parent,"end",text=name)
        self.items[node] = obj.name
        if isinstance(obj,h5py.Group) and len(obj):
            self.tree.insert(node,"end",text="…")
        return node

    def populate(self,node):
        kids = self.tree.get_children(node)
        if not kids or kids[0] in self.items:
            return
        self.tree.delete(*kids)
        path=self.items[node]
        self.add_children(node,self.file[path],path)

    def add_children(self,node,group,path):
        for name in group:
            try:
                obj = group[name]
                child = self.add(node,name,obj)
                # Preserve the access path for links, including external links.
                self.items[child] = path.rstrip("/")+"/"+name
            except (KeyError,OSError,RuntimeError):
                self.tree.insert(node,"end",text=name+"  (unavailable)")

    def expand(self,event):
        node = self.tree.focus()
        if node in self.items:
            self.populate(node)


    def invalidate(self):
        self.reset_trace_window();self.play_button.configure(state="disabled");self.profile_play.configure(state="disabled")
        self.stop();self.serial+=1;self.result=None;self.pending=None
        self.spatial_range=None;self.trace_cache=None
        self.clear_cut_job()
        self.z=self.r=0
        self.trace_z.set("0")

    def select(self,event=None,overview=False):
        selected=self.tree.selection()
        if not overview and (not selected or selected[0] not in self.items):return
        obj=self.file if overview else self.file[self.items[selected[0]]]
        self.invalidate()
        self.ds=obj if isinstance(obj,h5py.Dataset) else None
        self.slice_bar.pack_forget();self.slice_dim=None
        self.roles=[];self.axes=axis_info(obj) if self.ds is not None and obj.shape is not None else []
        self.title.set(obj.name.split("/")[-1] or "File overview")
        self.details.set(obj.name+(f"    ·    {obj.shape}    ·    {obj.dtype}" if self.ds is not None else ""))
        if self.ds is None or not self.axes or 0 in obj.shape or obj.dtype.kind not in "fiucb":self.grid.reset(self.ds,self.axes)
        self.map.note("Select a field in the file browser.");self.line.note("Select a field in the file browser.")
        for w in self.time_controls:w.configure(state="disabled")
        self.time_info.set("");self.selection_text.set("")
        if self.ds is None:
            self.status.set("Choose a dataset in the file browser.");return
        self.member=next((n for n in obj.dtype.names or () if obj.dtype[n].kind in "fiucb"),"")
        if not self.axes or 0 in obj.shape or (obj.dtype.kind not in "fiucb" and not self.member):
            self.tabs.select(self.grid);self.status.set("Raw dataset values");return
        labels=[a[0].lower() for a in self.axes]
        if obj.ndim==4:
            t=next((d for d,label in enumerate(labels) if label in ("t","time","times","timestep")),3)
            spatial=[d for d in range(4) if d!=t]
            x,y=spatial[:2]
        elif obj.ndim>=3:
            x,y,t=0,1,2
        elif obj.ndim==2:
            static=labels[1] in ("r","radial","radius","y")
            x,y,t=0,1 if static else None,None if static else 1
        else:x,y,t=0,None,None
        face_history=is_face_history(obj)
        if obj.ndim==2:
            if face_history or labels[0] in ("t","time","times","timestep"):x,y,t=1,None,0
        saved=self.group_layout().get("roles")
        if isinstance(saved,list) and len(saved)==3 and type(saved[0]) is int:
            used=[d for d in saved if d is not None]
            if all(type(d) is int and 0<=d<obj.ndim for d in used) and len(used)==len(set(used)):
                x,y,t=saved
        self.roles=[x,y,t];self.fixed=[0]*obj.ndim
        self.axes=self.default_axis_labels(self.axes,self.roles)
        self.grid.reset(obj,self.display_axes())
        last=obj.shape[t]-1 if t is not None else 0
        self.lo.set(str(last) if y is not None or t==0 else "0")
        self.hi.set(str(last if obj.ndim>1 else obj.shape[0]-1));self.cut.set("0")
        self.stride.set(str(max(1,math.ceil((math.prod(obj.shape[d] for d in (x,y) if d is not None)/240000)**(1/(2 if y is not None else 1))))))
        self.prepare_roles()
        self.tabs.select(self.map if y is not None else self.line)
        self.compute(find_latest=y is not None and t is not None)

    def prepare_roles(self):
        x,y,t=self.roles
        self.slice_bar.pack_forget()
        self.slice_dim=next((d for d in range(4) if d not in self.roles),None) if self.ds.ndim==4 and None not in self.roles else None
        if self.slice_dim is not None:
            d=self.slice_dim
            self.slice_label.configure(text=f"{self.axis_name(d)} slice index")
            self.slice_value.set(str(self.fixed[d]));self.slice_box.configure(to=self.ds.shape[d]-1)
            self.slice_bar.pack(before=self.tabs,fill="x",pady=(0,6))
        time=t is not None or self.ds.ndim==1 and self.axes[0][0].lower() in ("time","times","t","index")
        for w in self.time_controls:w.configure(state="normal" if time else "disabled")
        n=self.ds.shape[t if t is not None else 0]
        self.time_info.set(f"0–{n-1} inclusive" if time else "Static field")
        kinds=(["Axial profile","Radial profile"] if y is not None else ["Axial profile"])+(["Time trace"] if t is not None else [])
        if time and self.ds.ndim==1:kinds=["Time trace"]
        for name,button in self.mode_buttons.items():
            button.configure(state="normal" if name in kinds else "disabled")
        if y is None:
            self.mode_buttons["Axial profile"].configure(text="Profile")
        else:
            self.mode_buttons["Axial profile"].configure(text="Axial")
        self.kind.set(kinds[0])
        for w in self.time_controls[:2]:w.configure(to=n-1)
        self.grid.configure_time(t,int(self.hi.get()) if t is not None else 0)
        self.tabs.tab(self.map,state="normal" if y is not None else "disabled")

    def apply_slice(self):
        d=self.slice_dim
        if d is None:return
        try:index=int(self.slice_value.get())
        except ValueError:index=-1
        if not 0<=index<self.ds.shape[d]:
            self.status.set(f"Use a slice index from 0 to {self.ds.shape[d]-1}.");return
        self.stop()
        self.fixed[d]=index;self.trace_cache=None;self.reset_trace_window()
        if d not in self.grid.axes():
            idx=self.grid.indices();idx[d]=index
            self.grid.origin.set(", ".join(map(str,idx)));self.grid.render()
        if self.result:self.read_selection(replace(self.result[2],fixed=tuple(self.fixed)))
        else:self.compute()

    def step_window(self,var):
        try:
            if int(self.lo.get())>int(self.hi.get()):
                (self.hi if var is self.lo else self.lo).set(var.get())
        except ValueError:return
        if self.roles[1] is None:
            self.compute()
        else:
            self.status.set("Time window edited. Press Apply to update the field.")

    def clear_cut_job(self):
        if self.cut_job is not None:
            self.root.after_cancel(self.cut_job);self.cut_job=None

    def queue_cut(self,*args):
        self.clear_cut_job()
        if self.result and self.cut.get().strip():
            self.cut_job=self.root.after(200,self.change_cut)

    def reset_trace_window(self):
        if self.mean_cancel:self.mean_cancel.set()
        self.trace_window=self.mean_key=self.mean_value=self.mean_cancel=None

    def toggle_movie(self):
        if self.movie_saved is not None:
            self.stop(keep_frame=True)
            return
        if not self.result:return
        s=self.result[2]
        self.movie_tab=self.tabs.select()
        trace=self.movie_tab==str(self.line) and self.kind.get()=="Time trace"
        if s.t is None and not (trace and self.trace_only()):return
        n=self.ds.shape[s.t if s.t is not None else s.x]
        if n<2:return
        try:first,last=int(self.lo.get()),int(self.hi.get())
        except ValueError:first,last=-1,-1
        if not 0<=first<=last<n:
            self.status.set(f"Use 0 ≤ first ≤ last ≤ {n-1}.");return
        self.movie_bounds=(first,last) if first!=last else (0,n-1)
        self.frame_label.set("")
        self.movie_saved=self.result
        self.movie_scale_cancel=None
        self.movie_scales=(None,None)
        self.trace_marker=None
        self.play_button.configure(text="Stop movie");self.profile_play.configure(text="Stop movie")
        if trace:
            self.read_frame(self.movie_bounds[0])
            return
        contour=self.movie_tab==str(self.map)
        dimensions=[s.x,s.y] if contour else [s.y if s.y is not None and self.kind.get()=="Axial profile" else s.x]
        fixed=list(s.fixed)
        fixed[s.x]=self.z*s.stride
        if s.y is not None:fixed[s.y]=self.r*s.stride
        src,path=self.ds.file.filename,self.ds.name
        bounds=self.movie_bounds
        if self.cancel:self.cancel.set()
        evt=self.movie_scale_cancel=threading.Event()
        def prepare():
            try:
                with h5py.File(src,"r") as f:
                    scales=movie_limits(f[path],s,bounds,dimensions,fixed,contour,evt.is_set)
                if not evt.is_set():self.queue.put((evt,"movie_scale",scales))
            except InterruptedError:pass
            except Exception as exc:self.queue.put((evt,"scale_error",str(exc)))
        self.read_frame(bounds[0])
        threading.Thread(target=prepare,daemon=True).start()

    def read_frame(self,index):
        self.movie_job=None
        if self.movie_saved is not None:
            if self.movie_tab==str(self.line) and self.kind.get()=="Time trace":
                ax=self.line.ax
                if ax is None:
                    self.stop();return
                if self.trace_marker is None or self.trace_marker.axes is not ax:
                    self.trace_marker=ax.axvline(index,color=ACCENT,ls="--",lw=2)
                else:self.trace_marker.set_xdata([index,index])
                self.frame_label.set(f"t = {index}")
                self.line.canvas.draw_idle()
                first,last=self.movie_bounds
                following=first if index==last else index+1
                self.schedule_frame(following)
                return
            self.read_selection(replace(self.movie_saved[2],start=index,end=index))

    def schedule_frame(self,index):
        self.next_frame=index
        delay=round(120 / (2 ** self.movie_speed.get()))
        self.movie_job=self.root.after(delay,self.read_frame,index)

    def change_movie_speed(self,value):
        self.paint_speed_track(float(value))
        self.speed_label.set(f"{2 ** float(value):.2g}×")
        if self.movie_job is not None:
            self.root.after_cancel(self.movie_job)
            self.schedule_frame(self.next_frame)

    def stop(self,keep_frame=False):
        if self.cancel:self.cancel.set()
        if self.movie_saved is not None:
            if self.movie_scale_cancel:self.movie_scale_cancel.set()
            self.movie_scale_cancel=None
            if self.movie_job is not None:self.root.after_cancel(self.movie_job)
            self.serial+=1
            if not keep_frame:self.result=self.movie_saved
            self.movie_saved=self.movie_job=None
            self.play_button.configure(text="Play movie");self.profile_play.configure(text="Play movie")
            if keep_frame:
                label=self.frame_label.get()
                self.status.set("Stopped · "+label if label else self.summary())
                return
            if self.tabs.select()==str(self.map):self.draw_map()
        self.frame_label.set("")

    def compute(self,find_latest=False):
        if not self.roles:return
        x,y,t=self.roles
        try:
            s=Selection(x,y,t,int(self.lo.get()),int(self.hi.get()),tuple(self.fixed),int(self.stride.get()),member=self.member)
            n=self.ds.shape[t if t is not None else 0]
            if not 0<=s.start<=s.end<n:raise ValueError(f"Use 0 ≤ first ≤ last ≤ {n-1}.")
            if s.stride<1:raise ValueError("Spatial stride must be positive.")
        except ValueError as exc:self.status.set(str(exc));return
        self.stop();self.reset_trace_window()
        self.read_selection(s,find_latest)

    def read_selection(self,s,find_latest=False):
        if self.cancel:self.cancel.set()
        self.serial+=1;serial=self.serial
        evt=self.cancel=threading.Event();self.status.set("Reading field…")
        src,path=self.ds.file.filename,self.ds.name
        axes=list(self.axes);single_trace=self.trace_only()
        self.pending=None
        if find_latest:self.status.set("Finding the last nonzero timestep…")
        def work(s=s):
            last=-1
            def progress(p):
                nonlocal last
                n=int(100*p)
                if n!=last:self.queue.put((serial,"progress",n));last=n
            try:
                scalar_mean=None
                with h5py.File(src,"r") as f:
                    obj=f[path]
                    if find_latest:
                        latest=last_useful_step(obj,s,evt.is_set)
                        if latest is not None:s=replace(s,start=latest,end=latest)
                    if single_trace:
                        n=obj.shape[0]
                        display_step=max(1,math.ceil(n/150000))
                        source=obj.fields(s.member) if s.member else obj
                        a=source[::display_step]
                        if np.iscomplexobj(a):a=np.abs(a)
                        coords=[np.arange(0,n,display_step)]
                        total=0.;count=0
                        for k in range(s.start,s.end+1,65536):
                            if evt.is_set():raise InterruptedError
                            end=min(s.end+1,k+65536)
                            block=source[k:end]
                            if np.iscomplexobj(block):block=np.abs(block)
                            finite=block[np.isfinite(block)]
                            total+=finite.sum(dtype=float);count+=finite.size
                            progress((end-s.start)/(s.end-s.start+1))
                        scalar_mean=total/count if count else np.nan
                    else:
                        a,coords=field(obj,s,axes,evt.is_set,progress)
                if evt.is_set():raise InterruptedError
                self.queue.put((serial,"result",((a,coords,s),scalar_mean,find_latest,find_latest and latest is None)))
            except InterruptedError:self.queue.put((serial,"error","Cancelled"))
            except Exception as exc:self.queue.put((serial,"error",str(exc)))
        threading.Thread(target=work,daemon=True).start()

    def poll(self):
        try:
            while True:
                serial,kind,value=self.queue.get_nowait()
                if kind in ("search","search_error"):
                    if serial is self.search_cancel:
                        self.search_cancel=None
                        if kind=="search":
                            self.search_index=value;self.filter_fields()
                        else:
                            self.matches.delete(0,"end");self.matches.insert("end","Search failed: "+value)
                    continue
                if kind=="trace_mean":
                    if serial is self.mean_cancel:
                        self.mean_value=value
                        if self.result and self.tabs.select()==str(self.line):self.draw_line()
                    continue
                if kind in ("movie_scale","scale_error"):
                    if self.movie_saved is not None and serial is self.movie_scale_cancel:
                        if kind=="movie_scale":
                            self.movie_scales=value
                            if self.frame_label.get():self.active_tab()
                        else:self.status.set("Movie scale unavailable: "+value)
                    continue
                if serial!=self.serial:continue
                if kind=="progress":self.status.set(f"Reading field   {value}%")
                elif kind=="error":
                    self.stop();self.status.set(value)
                else:
                    self.result,self.scalar_mean,initial,empty=value
                    if initial:
                        chosen=self.result[2]
                        final=self.ds.shape[chosen.t]-1
                        if (self.lo.get(),self.hi.get())==(str(final),str(final)):
                            self.lo.set(str(chosen.start));self.hi.set(str(chosen.end))
                        if chosen.t not in self.grid.axes() and self.grid.time.get()==str(final):
                            self.grid.time.set(str(chosen.end));self.grid.set_time()
                    self.status.set(self.summary())
                    s=self.result[2]
                    can_play=s.y is not None and s.t is not None and self.ds.shape[s.t]>1
                    self.play_button.configure(state="normal" if can_play else "disabled")
                    self.active_tab()
                    if empty:self.status.set("No finite nonzero data in any timestep of this plane. Showing the final timestep.")
                    if self.movie_saved is not None:
                        first,last=self.movie_bounds
                        self.frame_label.set(f"t = {s.start}")
                        following=first if s.start==last else s.start+1
                        self.schedule_frame(following)
        except queue.Empty:pass
        self.timer=self.root.after(80,self.poll)

    def summary(self):
        _,_,s=self.result
        if self.movie_saved is not None:return f"Movie · timestep {s.start}"+(" · 1st–99th percentile scale" if self.movie_tab==str(self.map) else "")
        msg=f"Time mean · indices {s.start}–{s.end} inclusive · {s.end-s.start+1} sample{'s' if s.start!=s.end else ''}" if s.t is not None or self.trace_only() else "Static field"
        if s.stride>1:msg+=f"    ·    spatial stride {s.stride}"
        return msg

    def trace_only(self):
        return self.ds is not None and self.ds.ndim==1 and self.kind.get()=="Time trace"

    def default_axis_labels(self,axes,roles):
        axes=list(axes)
        face_history=is_face_history(self.ds)
        labels=("r","z","t") if roles[1] is not None else ("face" if face_history else "z","r","t")
        for dim,label in zip(roles,labels):
            if dim is not None and axes[dim][0].startswith("dim "):
                axes[dim]=(label if self.ds.ndim>1 else "index",*axes[dim][1:])
        return axes

    def group_layout(self):
        group=self.group_axes.get(self.ds.parent.name,{})
        layout=group.get(str(self.ds.ndim),{}) if isinstance(group,dict) else {}
        return layout if isinstance(layout,dict) else {}

    def saved_names(self):
        return self.group_layout().get("names",self.axis_names.get(str(len(self.axes)),[]))

    def axis_name(self,d):
        names=self.saved_names()
        if isinstance(names,list) and d<len(names) and isinstance(names[d],str) and names[d]:
            return names[d]
        return self.axes[d][0]

    def display_axes(self):
        return [(self.axis_name(i),path,unit) for i,(_,path,unit) in enumerate(self.axes)]

    def axis_label(self,d):
        name,path,unit=self.axes[d]
        name=self.axis_name(d)
        return math_label(name,unit or ("index" if not path and name!="index" else ""))

    def value_label(self,magnitude=False):
        return math_label(self.member or self.ds.name.rsplit("/",1)[-1],string(self.ds.attrs.get("units","")),magnitude)

    def active_tab(self):
        if not self.result:return
        tab=self.tabs.select()
        if self.movie_saved is None and tab!=getattr(self,"movie_tab",None):self.frame_label.set("")
        if self.movie_saved is not None and tab!=self.movie_tab:self.stop()
        if tab==str(self.map):self.draw_map()
        elif tab==str(self.line):self.draw_line()

    def draw_map(self):
        p=self.map
        if not self.result:return
        a,coords,s=self.result
        if a.ndim!=2:return p.note("This dataset has one spatial dimension. Open Profile.")
        # The reduction stores (r,z) for profile cuts. Contours use HDF5 rows (z) and columns (r).
        a=a.T
        r,z=coords
        try:
            count=int(self.lines.get())
            if not 0<=count<=100:raise ValueError("Choose 0–100 contour lines.")
            ok=np.isfinite(a) & (a!=0)
            if self.log.get():a=np.abs(a.astype(float,copy=False))
            if not ok.any() and np.all(a==0):
                p.reset();ax=p.ax=p.fig.add_subplot()
                ax.set_facecolor("white")
                ax.plot(r[self.r],z[self.z],marker="+",color=ACCENT,clip_on=False)
                self.orient_map(ax,coords,s)
                p.fit();p.canvas.draw_idle();self.status.set(self.summary()+"    ·    All values are zero (masked white).")
                return
            if not ok.any():raise ValueError("No positive finite values for a log contour." if self.log.get() else "No finite values in this selection.")
            low,high=float(a[ok].min()),float(a[ok].max())
            if self.movie_saved is not None and self.movie_tab==str(self.map):
                low,high=self.movie_scales[int(self.log.get())] or (low,high)
            if low==high:
                delta=abs(low)*.01 or 1.;low-=delta;high+=delta
            norm=LogNorm(low,high) if self.log.get() else Normalize(low,high)
            levels=norm.inverse(np.linspace(0,1,81))
            arr=np.ma.array(a,mask=~ok)
            cmap=mpl.colormaps[self.palette.get()].with_extremes(bad="white")
            p.reset();ax=p.ax=p.fig.add_subplot()
            if min(a.shape)>1:
                artist=ax.contourf(r,z,arr,levels=levels,cmap=cmap,norm=norm,extend="both" if self.movie_saved is not None else "neither")
                if count and np.ptp(a[ok])>0:ax.contour(r,z,arr,levels=norm.inverse(np.linspace(0,1,count+2)[1:-1]),colors=INK,linewidths=.55,alpha=.75)
            else:artist=ax.pcolormesh(r,z,arr,cmap=cmap,norm=norm,shading="nearest")
            ticks=norm.inverse(np.linspace(0,1,6))
            bar=p.fig.colorbar(artist,ax=ax,pad=.025,ticks=ticks)
            def tick_label(v):
                number=f"{v:.3g}"
                if "e" in number:
                    coeff,power=number.split("e")
                    return "$"+coeff+r"\times 10^{"+str(int(power))+"}$"
                return "$"+number+"$"
            bar.ax.set_yticklabels([tick_label(v) for v in ticks])
            bar.set_label(self.value_label(self.log.get()))
            self.orient_map(ax,coords,s)
            ax.plot(r[min(self.r,len(r)-1)],z[min(self.z,len(z)-1)],marker="+",ms=10,mew=1.5,color="white",clip_on=False)
            p.fit();p.canvas.draw_idle()
            extra=f"    ·    {np.sum(np.isfinite(a)&(a<=0))} zero values masked" if self.log.get() else ""
            self.status.set(self.summary()+extra)
        except (ValueError,TypeError,IndexError) as exc:p.note(str(exc));self.status.set(str(exc))

    def orient_map(self,ax,coords,s):
        # Physical coordinates increase rightward and upward regardless of storage order.
        x,y=coords
        for values,set_limits in ((x,ax.set_xlim),(y,ax.set_ylim)):
            if len(values)==1:set_limits(values[0]-.5,values[0]+.5)
            else:set_limits(min(values[0],values[-1]),max(values[0],values[-1]))
        if not self.axes[s.x][1] and not self.axes[s.y][1]:
            ax.set_aspect("equal",adjustable="box")
        ax.format_coord=self.field_readout
        ax.set(xlabel=self.axis_label(s.y),ylabel=self.axis_label(s.x))

    def field_readout(self,x,y):
        a,(r,z),selection=self.result
        ri=int(np.argmin(abs(r-x)));zi=int(np.argmin(abs(z-y)))
        name=self.member or self.ds.name.rsplit("/",1)[-1]
        units=string(self.ds.attrs.get("units",""))
        return f"{self.axis_name(selection.x)} = {z[zi]:.7g}   {self.axis_name(selection.y)} = {r[ri]:.7g}   {name} = {a[ri,zi]:.7g} {units}".rstrip()

    def click_map(self,e):
        if not self.result or self.map.toolbar.mode or e.inaxes is None or e.inaxes!=self.map.ax or e.button!=1:return
        x,y=self.result[1]
        self.r=int(np.argmin(abs(x-e.xdata)));self.z=int(np.argmin(abs(y-e.ydata)))
        self.pending=None;self.spatial_range=None;self.trace_cache=None
        self.sync_cuts()
        self.draw_map()
        self.status.set(self.summary()+"    ·    "+self.field_readout(e.xdata,e.ydata))

    def change_kind(self):
        self.frame_label.set("")
        if self.movie_saved is not None:self.stop()
        self.pending=None;self.spatial_range=None
        self.sync_cuts()
        self.draw_line()

    def cut_dimension(self,s):
        if self.kind.get()=="Time trace":
            return s.y if s.y is not None else s.x
        if s.y is None:return None
        return s.x if self.kind.get()=="Axial profile" else s.y

    def sync_cuts(self):
        if not self.result:return
        s=self.result[2]
        fixed_row=self.cut_dimension(s)==s.x
        self.cut.set(str((self.z if fixed_row else self.r)*s.stride))
        self.trace_z.set(str(self.z*s.stride))
        self.clear_cut_job()

    def apply_cut(self):
        self.clear_cut_job();self.change_cut()

    def change_cut(self):
        self.cut_job=None
        if not self.result:return
        try:
            s=self.result[2]
            axis=self.cut_dimension(s)
            def index(value,dim):
                i=int(value.get())
                if not 0<=i<self.ds.shape[dim]:raise ValueError("Cut index is outside the dataset.")
                if i%s.stride:raise ValueError(f"Use a multiple of the displayed spatial stride ({s.stride}).")
                return i//s.stride
            if axis is not None:
                primary=index(self.cut,axis)
                if self.kind.get()=="Time trace" and s.y is not None:
                    self.z=index(self.trace_z,s.x)
                if axis==s.x:self.z=primary
                else:self.r=primary
            self.trace_cache=None;self.draw_line()
        except ValueError as exc:self.status.set(str(exc))

    def line_data(self):
        a,coords,s=self.result
        k=self.kind.get()
        if k=="Time trace":
            if self.trace_only():
                return coords[0],a,math_label(self.axis_name(0) if any(self.saved_names()) else "t","index")
            key=list(s.fixed);key[s.x]=self.z*s.stride
            if s.y is not None:key[s.y]=self.r*s.stride
            cache=(tuple(key),s.t,s.member)
            if self.trace_cache is None or self.trace_cache[0]!=cache:
                n=self.ds.shape[s.t];step=max(1,math.ceil(n/150000))
                key[s.t]=slice(None,None,step)
                source=self.ds.fields(s.member) if s.member else self.ds
                vals=source[tuple(key)]
                self.trace_cache=(cache,np.arange(0,n,step),np.abs(vals) if np.iscomplexobj(vals) else vals)
            return *self.trace_cache[1:], math_label(self.axis_name(s.t),"index")
        if a.ndim==1:return coords[0],a,self.axis_label(s.x)
        if k=="Axial profile":return coords[0],a[:,self.z],self.axis_label(s.y)
        return coords[1],a[self.r,:],self.axis_label(s.x)

    def selected_trace_mean(self,first,last,samples):
        if self.trace_window is None:
            a=self.result[0]
            return self.scalar_mean if self.trace_only() else (a[self.r,self.z] if a.ndim==2 else a[self.z])
        s=self.result[2]
        if samples.size==self.ds.shape[s.t]:
            segment=samples[first:last+1]
            finite=segment[np.isfinite(segment)]
            return finite.mean(dtype=float) if finite.size else np.nan
        # The displayed trace is decimated. Read this one cell at every selected step.
        key=(self.z,self.r,first,last)
        if key!=self.mean_key:
            if self.mean_cancel:self.mean_cancel.set()
            evt=self.mean_cancel=threading.Event()
            self.mean_key=key;self.mean_value=None
            filename,path=self.ds.file.filename,self.ds.name
            indices=list(s.fixed);indices[s.x]=self.z*s.stride
            if s.y is not None:indices[s.y]=self.r*s.stride
            def work():
                total=0.;count=0
                try:
                    with h5py.File(filename,"r") as f:
                        source=f[path].fields(s.member) if s.member else f[path]
                        for k in range(first,last+1,65536):
                            if evt.is_set():return
                            indices[s.t]=slice(k,min(k+65536,last+1))
                            values=source[tuple(indices)]
                            if np.iscomplexobj(values):values=np.abs(values)
                            finite=values[np.isfinite(values)]
                            total+=finite.sum(dtype=float);count+=finite.size
                    result=total/count if count else np.nan
                except (ValueError,OSError) as exc:result=str(exc)
                self.queue.put((evt,"trace_mean",result))
            threading.Thread(target=work,daemon=True).start()
        return self.mean_value

    def draw_line(self):
        if not self.result:return
        p=self.line
        try:
            x,y,label=self.line_data();trace=self.kind.get()=="Time trace"
            s=self.result[2]
            p.reset();ax=p.ax=p.fig.add_subplot()
            playable=(s.t is not None and self.ds.shape[s.t]>1) or (self.trace_only() and self.ds.shape[0]>1)
            self.profile_play.configure(state="normal" if playable else "disabled")
            ok=np.isfinite(y) & np.isfinite(x)
            display_y=y
            if self.x_log.get():x=np.abs(np.asarray(x,dtype=float))
            if self.line_log.get():display_y=np.abs(np.asarray(y,dtype=float))
            if self.x_log.get():
                ok &= x>0
                if not ok.any():raise ValueError("No positive finite values for Log X.")
                ax.set_xscale("log")
            if self.line_log.get():
                ok &= display_y>0
                if not ok.any():raise ValueError("No positive finite values for Log Y.")
                ax.set_yscale("log")
            ax.plot(x,np.ma.array(display_y,mask=~ok),color=ACCENT,lw=1.6)
            if self.movie_saved is not None and not trace and ok.any():
                limits=self.movie_scales[int(self.line_log.get())]
                if limits is not None:ax.set_ylim(*limits)
            ax.set(xlabel=label,ylabel=self.value_label(self.line_log.get()))
            ax.grid(color="#dfe5ef",lw=.65);ax.set_axisbelow(True)
            has_cut=s.y is not None or trace and s.t is not None
            dim=self.cut_dimension(s)
            self.cut_entry.configure(state="normal" if has_cut else "disabled",
                                     to=self.ds.shape[dim]-1 if dim is not None else 0,increment=s.stride)
            self.z_step.configure(to=self.ds.shape[s.x]-1,increment=s.stride)
            if trace and s.y is not None:
                self.z_controls.pack(side="left",before=self.cut_label)
            else:self.z_controls.pack_forget()
            self.cut_label.configure(text=f"{self.axis_name(dim)} index" if dim is not None else "Cut index")
            self.z_caption.configure(text=f"{self.axis_name(s.x)} index")
            if trace:
                first,last=self.trace_window or (s.start,s.end)
                left,right=first,last
                if self.pending is not None:left=right=self.pending
                ax.axvline(left,color="#b35b12",lw=1)
                if left!=right:ax.axvspan(left,right,color="#e3a53e",alpha=.18);ax.axvline(right,color="#b35b12",lw=1)
                value=self.selected_trace_mean(first,last,y)
                if self.pending is None and isinstance(value,(float,np.floating)) and np.isfinite(value) and (not self.line_log.get() or value!=0):
                    ax.hlines(abs(value) if self.line_log.get() else value,first-.25,last+.25,color="#008977",lw=2.5,label="Window mean")
                    ax.legend(loc="best",frameon=False)
            else:
                if self.spatial_range:
                    first,last=self.spatial_range
                    ax.axvspan(x[first],x[last],color=ACCENT,alpha=.13)
                    ax.axvline(x[first],color=ACCENT,lw=1)
                first,last=self.spatial_range or (0,len(y)-1)
                selected=y[first:last+1]
                finite=selected[np.isfinite(selected)]
                value=finite.mean(dtype=float) if finite.size else np.nan
                first,last=first*s.stride,last*s.stride
            units=string(self.ds.attrs.get("units",""))
            if value is None:average="calculating…"
            elif isinstance(value,str):average=value
            else:average=f"{value:.7g}" if np.isfinite(value) else "undefined"
            message=f"Indices {first}–{last} · Average = {average} {units}".rstrip()
            if trace and self.pending is not None:
                message=f"First index {self.pending} · Click the last index"
            self.selection_text.set(message)
            self.status.set(self.summary())
            p.fit();p.canvas.draw_idle()
        except (ValueError,IndexError,TypeError,OSError) as exc:p.note(str(exc));self.status.set(str(exc))

    def click_line(self,e):
        if not self.result or self.line.toolbar.mode or e.button!=1 or e.inaxes is None or e.inaxes!=self.line.ax:return
        trace=self.kind.get()=="Time trace"
        if trace:
            t=self.result[2].t
            n=self.ds.shape[t if t is not None else 0]
            i=int(np.clip(round(e.xdata),0,n-1))
        else:
            x=self.line_data()[0]
            if self.x_log.get():x=np.abs(np.asarray(x,dtype=float))
            i=int(np.argmin(abs(x-e.xdata)))
        if self.pending is None:
            self.pending=i
            if trace:self.lo.set(str(i))
            else:self.spatial_range=(i,i)
            self.draw_line()
        else:
            first,last=sorted((self.pending,i));self.pending=None
            if trace:
                self.lo.set(str(first));self.hi.set(str(last))
                if self.result[2].y is None:self.compute()
                else:
                    self.trace_window=(first,last)
                    self.draw_line()
                    self.status.set(f"Indices {first}–{last} selected. Press Apply to update the field.")
            else:self.spatial_range=(first,last);self.draw_line()

    def settings(self):
        win=tk.Toplevel(self.root);win.title("fieldwork settings");win.transient(self.root);win.grab_set()
        p=ttk.Frame(win,padding=20);p.pack()
        ttk.Label(p,text="Display settings",style="Section.TLabel").grid(row=0,column=0,columnspan=3,sticky="w",pady=(0,10))
        palette=tk.StringVar(value=self.palette.get())
        ttk.Label(p,text="Contour palette").grid(row=1,column=0,sticky="w")
        ttk.Combobox(p,textvariable=palette,values=PALETTES,state="readonly",width=18).grid(row=1,column=1,sticky="w")
        role_labels=("Coordinate 1","Coordinate 2","Coordinate 4")
        role_choices=("Coordinate 1","Coordinate 2","Coordinate 3","Coordinate 4")
        roles=[];coords=[];fixed=[];aliases=[]
        row=2
        member=tk.StringVar(value=self.member)
        if self.roles:
            ttk.Label(p,text=f"{self.ds.parent.name} · {self.ds.ndim}D datasets").grid(row=row,column=0,columnspan=5,sticky="w",pady=(10,0));row+=1
            for col,text in enumerate(("File order","Coordinate dataset","Fixed index","Saved axis name","Use as")):
                ttk.Label(p,text=text).grid(row=row,column=col,sticky="w",padx=2,pady=(10,3))
            row+=1
            for i,(name,path,unit) in enumerate(self.axes):
                role=tk.StringVar(value=role_labels[self.roles.index(i)] if i in self.roles else "Coordinate 3")
                roles.append(role)
                ttk.Combobox(p,textvariable=role,values=role_choices,state="readonly",width=14).grid(row=row,column=4)
                c,f=tk.StringVar(value=path),tk.StringVar(value=str(self.fixed[i]))
                coords.append(c);fixed.append(f)
                saved=self.saved_names()
                alias=tk.StringVar(value=saved[i] if isinstance(saved,list) and i<len(saved) else "")
                aliases.append(alias)
                ttk.Entry(p,textvariable=alias,width=14).grid(row=row,column=3,sticky="w")
                caption=("First axis","Second axis","Third axis","Fourth axis")[i] if i<4 else f"Axis {i+1}"
                ttk.Label(p,text=caption).grid(row=row,column=0,sticky="w")
                ttk.Entry(p,textvariable=c,width=24).grid(row=row,column=1,sticky="w")
                ttk.Entry(p,textvariable=f,width=7).grid(row=row,column=2,sticky="w");row+=1
            if self.member:
                ttk.Label(p,text="Compound member").grid(row=row,column=0,sticky="w")
                ttk.Combobox(p,textvariable=member,values=[n for n in self.ds.dtype.names if self.ds.dtype[n].kind in "fiucb"],state="readonly").grid(row=row,column=1);row+=1
        def save():
            try:
                if roles:
                    assignments=[v.get() for v in roles]
                    if assignments.count("Coordinate 1")!=1 or any(assignments.count(v)>1 for v in ("Coordinate 2","Coordinate 4")):
                        raise ValueError("Choose one Coordinate 1 axis and at most one Coordinate 2 and one Coordinate 4 axis.")
                    new=[assignments.index(v) if v in assignments else None for v in role_labels]
                    indices=[int(v.get()) for v in fixed]
                    if any(not 0<=v<n for v,n in zip(indices,self.ds.shape)):raise ValueError("Fixed index outside the dataset.")
                    defaults=self.default_axis_labels(axis_info(self.ds),new)
                    axes=[]
                    for i,c in enumerate(coords):
                        path=c.get().strip();label=defaults[i][0];unit=""
                        if path:
                            a=self.ds.file[path]
                            if not isinstance(a,h5py.Dataset) or a.shape!=(self.ds.shape[i],) or a.dtype.kind not in "iuf":
                                raise ValueError(f"Dimension {i} requires a numeric coordinate vector of length {self.ds.shape[i]}.")
                            path=a.name;label=path.rsplit("/",1)[-1];unit=string(a.attrs.get("units",""))
                        axes.append((label,path,unit))
                    recalc=(new!=self.roles or indices!=self.fixed or axes!=self.axes or member.get()!=self.member)
                    names=[v.get().strip() for v in aliases]
                    renamed=names!=self.saved_names()
                    self.group_axes.setdefault(self.ds.parent.name,{})[str(len(axes))]={"roles":new,"names":names}
                    if renamed or recalc:
                        self.grid.rename_axes([(names[i] or label,path,unit) for i,(label,path,unit) in enumerate(axes)])
                    if renamed and not recalc and self.slice_dim is not None:
                        self.slice_label.configure(text=f"{self.axis_name(self.slice_dim)} slice index")
                    if recalc:
                        if new[2]!=self.roles[2]:
                            last=self.ds.shape[new[2]]-1 if new[2] is not None else 0
                            self.lo.set(str(last if new[1] is not None or new[2]==0 else 0));self.hi.set(str(last))
                        self.roles=new;self.axes=axes;self.fixed=indices;self.member=member.get()
                        self.invalidate();self.cut.set("0");self.prepare_roles()
                        if new[1] is None:self.tabs.select(self.line)
                else:recalc=False
                self.palette.set(palette.get())
                try:
                    self.config_file.parent.mkdir(parents=True,exist_ok=True)
                    self.config_file.write_text(json.dumps({"palette":self.palette.get(),"axis_names":self.axis_names,"group_axes":self.group_axes}))
                except OSError as exc:raise ValueError(f"Could not save display settings: {exc}") from exc
                win.destroy()
                if recalc:self.compute()
                else:self.active_tab()
            except (KeyError,OSError,ValueError) as exc:messagebox.showerror("Settings",str(exc),parent=win)
        ttk.Button(p,text="Save settings",command=save,style="Primary.TButton").grid(row=row,column=1,sticky="e",pady=(15,0))

    def provenance(self):
        return {"dataset":self.ds.name,"source":self.ds.file.filename,"axes":self.axes,"selection":asdict(self.result[2])}

    def export_field(self):
        if not self.result:return
        dest=filedialog.asksaveasfilename(defaultextension=".npz",filetypes=[("NumPy archive","*.npz")])
        if dest:
            try:
                a,coords,_=self.result
                if a.ndim==2:
                    a=a.T
                    coords=coords[::-1]
                np.savez_compressed(dest,field=a,metadata=json.dumps(self.provenance()),**dict(zip(["y","x"] if a.ndim==2 else ["x"],coords)))
                self.status.set("Saved "+dest)
            except OSError as exc:self.status.set(str(exc))

    def export_line(self):
        if not self.result:return
        dest=filedialog.asksaveasfilename(defaultextension=".csv",filetypes=[("CSV","*.csv")])
        if dest:
            try:
                x,y,label=self.line_data()
                s=self.result[2]
                axial,radial=(self.r,self.z) if s.y is not None else (self.z,self.r)
                meta=self.provenance();meta.update(profile=self.kind.get(),z_index=axial*s.stride,r_index=radial*s.stride)
                if self.kind.get()=="Time trace":meta["trace_window"]=self.trace_window or (self.result[2].start,self.result[2].end)
                with open(dest,"w",newline="",encoding="utf-8") as f:
                    f.write("# "+json.dumps(meta)+"\n")
                    w=csv.writer(f);w.writerow([label,self.ds.name]);w.writerows(zip(x,y))
                self.status.set("Saved "+dest)
            except (OSError,ValueError) as exc:self.status.set(str(exc))

    def close(self):
        self.reset_trace_window()
        self.stop();self.clear_cut_job()
        if self.search_cancel:self.search_cancel.set()
        if self.file:self.file.close()
        self.root.after_cancel(self.timer)
        self.root.destroy()


if __name__=="__main__":
    root=tk.Tk(className="fieldwork");viewer=Viewer(root)
    if len(sys.argv)>1:viewer.open(sys.argv[1])
    root.mainloop()
