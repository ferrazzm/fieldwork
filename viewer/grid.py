"""Paged raw array grid. Row and column dimensions may be assigned independently."""
import csv
import io
import tkinter as tk
from tkinter import ttk, messagebox
import numpy as np
from fields import string


class Stepper(ttk.Frame):
    def configure(self, **options):
        if "increment" in options:
            self.increment=int(options.pop("increment"))
        if "to" in options:
            self.maximum=int(options.pop("to"))
        if "state" in options:
            state=options.pop("state")
            for child in self.winfo_children():
                child.configure(state=state)
        return super().configure(**options)

    def bind(self, sequence, callback):
        return self.entry.bind(sequence, callback)


def index_spinbox(parent, variable, on_step, width=6):
    """Use the same inclusive bounds for arrow buttons and both wheel protocols."""
    box=Stepper(parent)
    box.maximum=0
    box.increment=1
    def change(delta):
        if box.entry.instate(["disabled"]):return "break"
        try:value=int(variable.get())
        except ValueError:value=0
        steps=box.maximum//box.increment+1
        variable.set(str(((value//box.increment+delta)%steps)*box.increment))
        on_step()
        return "break"
    def step_button(text,delta):
        button=tk.Button(box,text=text,command=lambda:change(delta),repeatdelay=340,
                         repeatinterval=80,relief="flat",borderwidth=0,width=2,
                         background="#e2f1ec",foreground="#006c66",activebackground="#c6e6db",
                         font="TkDefaultFont",highlightthickness=0,padx=4,pady=2)
        button.pack(side="left",fill="y")
    step_button("−",-1)
    box.entry=ttk.Entry(box,textvariable=variable,width=width,justify="center")
    box.entry.pack(side="left",ipady=2)
    step_button("+",1)
    def wheel(event):
        if box.instate(["disabled"]):return "break"
        number=getattr(event,"num",None)
        delta=getattr(event,"delta",0)
        direction=1 if number==4 or delta>0 else -1
        count=max(1,abs(int(delta))//120) if isinstance(delta,(int,float)) else 1
        return change(direction*count)
    for sequence in ("<MouseWheel>","<Button-4>","<Button-5>"):
        for widget in [box,*box.winfo_children()]:
            tk.Misc.bind(widget,sequence,wheel)
    box.entry.bind("<Up>",lambda event:change(1))
    box.entry.bind("<Down>",lambda event:change(-1))
    return box


class ArrayGrid(ttk.Frame):
    rows, columns = 50, 16

    def __init__(self,parent,report):
        super().__init__(parent,padding=12)
        self.report = report
        self.ds = None
        self.rvar,self.cvar,self.origin,self.fmt,self.digits = [tk.StringVar(value=x) for x in ("","","","General","6")]
        bar=ttk.Frame(self)
        bar.pack(fill="x",pady=(0,8))
        self.axisboxes=[]
        for label,var in (("Rows",self.rvar),("Columns",self.cvar)):
            ttk.Label(bar,text=label).pack(side="left",padx=(0,3))
            w=ttk.Combobox(bar,textvariable=var,state="readonly",width=10)
            w.pack(side="left",padx=(0,10))
            w.bind("<<ComboboxSelected>>",lambda e:self.render())
            self.axisboxes.append(w)
        ttk.Button(bar,text="Transpose",command=self.transpose).pack(side="left")
        ttk.Button(bar,text="Plot series…",command=self.plot_series).pack(side="right",padx=3)
        ttk.Button(bar,text="Copy page",command=self.copy).pack(side="right")
        fmt=ttk.Combobox(bar,textvariable=self.fmt,values=("General","Scientific","Fixed"),state="readonly",width=10)
        fmt.pack(side="left",padx=(12,3));fmt.bind("<<ComboboxSelected>>",lambda e:self.render())
        ttk.Label(bar,text="Digits").pack(side="left")
        w=index_spinbox(bar,self.digits,self.render,width=3);w.configure(to=16)
        w.pack(side="left",padx=3);w.bind("<Return>",lambda e:self.render())
        nav=ttk.Frame(self);nav.pack(fill="x",pady=(0,8))
        self.origin_label=ttk.Label(nav,text="Start indices")
        self.origin_label.pack(side="left")
        w=ttk.Entry(nav,textvariable=self.origin,width=16)
        w.pack(side="left",padx=5);w.bind("<Return>",lambda e:self.render())
        ttk.Button(nav,text="Go",command=self.render).pack(side="left",padx=(0,6))
        self.time_dim=None
        self.time=tk.StringVar(value="0")
        self.timebar=ttk.Frame(self)
        ttk.Label(self.timebar,text="Raw timestep").pack(side="left",padx=(0,5))
        self.timebox=index_spinbox(self.timebar,self.time,self.set_time)
        self.timebox.pack(side="left")
        self.timebox.bind("<Return>",lambda e:self.set_time())
        self.timebox.bind("<FocusOut>",lambda e:self.set_time())
        self.tlimit=ttk.Label(self.timebar);self.tlimit.pack(side="left",padx=5)
        box=self.body=ttk.Frame(self);box.pack(fill="both",expand=True)
        self.gridview=ttk.Treeview(box,show="tree headings",style="Data.Treeview",selectmode="extended")
        self.gridview.column("#0",width=74,stretch=False)
        self.bars=[]
        for axis,(orient,side,fill) in enumerate((("vertical","right","y"),("horizontal","bottom","x"))):
            bar=ttk.Scrollbar(box,orient=orient,command=lambda *args,a=axis:self.scroll(a,*args))
            bar.pack(side=side,fill=fill);self.bars.append(bar)
        self.gridview.bind("<Configure>",self.resize)
        for event in ("<MouseWheel>","<Button-4>","<Button-5>","<Shift-MouseWheel>","<Shift-Button-4>","<Shift-Button-5>"):
            self.gridview.bind(event,self.wheel)
        self.gridview.pack(fill="both",expand=True)
        self.gridview.tag_configure("alternate",background="#f1f6f5")
        self.gridview.bind("<Control-c>",lambda e:self.copy())
        self.labels=[];self.data=[]
        self.bind("<Map>",self.open_at_origin)

    def open_at_origin(self,event):
        if event.widget is not self or self.ds is None:return
        if self.ds.shape is None or 0 in self.ds.shape:return
        try:idx=self.indices()
        except ValueError:return
        for dim in self.axes():
            if dim is not None:idx[dim]=0
        self.origin.set(", ".join(map(str,idx)))
        self.render()
        self.gridview.xview_moveto(0)
        self.gridview.yview_moveto(0)

    def configure_time(self,dim,initial):
        self.time_dim=dim
        self.timebar.pack_forget()
        if dim is not None:
            maximum=self.ds.shape[dim]-1
            self.timebox.configure(to=maximum)
            self.tlimit.configure(text=f"of {maximum}")
            self.timebar.pack(before=self.body,fill="x",pady=(0,8))
            self.time.set(str(0 if dim in self.axes() else initial))
            self.set_time()

    def set_time(self):
        if self.time_dim is None:return
        try:
            idx=self.indices();value=int(self.time.get())
            if not 0<=value<self.ds.shape[self.time_dim]:raise ValueError("Timestep outside the dataset.")
            idx[self.time_dim]=value
            self.origin.set(", ".join(map(str,idx)));self.render()
        except ValueError as exc:self.report(str(exc))

    def reset(self,ds,axes):
        self.time_dim=None;self.timebar.pack_forget()
        self.ds=ds
        self.labels=[f"{i} · {a[0]}" for i,a in enumerate(axes)]
        for w in self.axisboxes:w.configure(values=["—"]+self.labels)
        self.rvar.set(self.labels[0] if self.labels else "—")
        self.cvar.set(self.labels[1] if len(self.labels)>1 else "—")
        self.origin.set(", ".join(["0"]*len(self.labels)))
        self.origin_label.configure(text="Indices ("+", ".join(a[0] for a in axes)+")" if axes else "Indices")
        self.render()

    def rename_axes(self,axes):
        row,col=self.axes()
        self.labels=[f"{i} · {axis[0]}" for i,axis in enumerate(axes)]
        for box in self.axisboxes:box.configure(values=["—"]+self.labels)
        for var,dim in ((self.rvar,row),(self.cvar,col)):
            var.set(self.labels[dim] if dim is not None else "—")
        self.origin_label.configure(text="Indices ("+", ".join(a[0] for a in axes)+")")

    def axes(self):
        return [self.labels.index(v.get()) if v.get() in self.labels else None for v in (self.rvar,self.cvar)]

    def transpose(self):
        a,b=self.rvar.get(),self.cvar.get()
        self.rvar.set(b);self.cvar.set(a);self.render()

    def indices(self):
        idx=[int(i.strip()) for i in self.origin.get().split(",")] if self.origin.get().strip() else []
        if len(idx)!=len(self.labels) or any(not 0<=v<n for v,n in zip(idx,self.ds.shape)):
            raise ValueError("Enter a valid index for each dimension in file order.")
        return idx

    def resize(self,event):
        height=int(ttk.Style(self).lookup("Treeview","rowheight") or 24)
        rows=max(1,(event.height-height-8)//height)
        cols=max(1,(event.width-78)//112)
        if (rows,cols)!=(self.rows,self.columns):
            self.rows,self.columns=rows,cols
            self.render()

    def wheel(self,event):
        up=event.num==4 or event.delta>0
        self.scroll(int(bool(event.state & 1)),"scroll",-1 if up else 1,"units")
        return "break"

    def scroll(self,axis,action,amount,unit=None):
        if self.ds is None:return
        try:
            d=self.axes()[axis]
            if d is None or not self.ds.shape or not self.ds.shape[d]:return
            idx=self.indices()
            size=(self.rows,self.columns)[axis];length=self.ds.shape[d]
            target=round(float(amount)*length) if action=="moveto" else idx[d]+int(amount)*(size if unit=="pages" else 1)
            idx[d]=max(0,min(max(0,length-size),target))
            self.origin.set(", ".join(map(str,idx)));self.render()
        except ValueError as exc:self.report(str(exc))

    def render(self):
        g=self.gridview;g.delete(*g.get_children());g.configure(columns=());self.data=[]
        for bar in self.bars:bar.set(0,1)
        if self.ds is None:return
        try:
            ds=self.ds
            if ds.shape is None or 0 in ds.shape:return
            idx=self.indices();r,c=self.axes()
            if self.time_dim is not None:self.time.set(str(idx[self.time_dim]))
            if r is not None and r==c:raise ValueError("Choose two different dimensions or press Transpose.")
            key=list(idx)
            for bar,d,size in zip(self.bars,(r,c),(self.rows,self.columns)):
                if d is not None:bar.set(idx[d]/ds.shape[d],min(1,(idx[d]+size)/ds.shape[d]))
                if d is not None:key[d]=slice(idx[d],min(idx[d]+size,ds.shape[d]))
            a=np.asarray(ds[tuple(key)])
            if r is None and c is None:a=a.reshape(1,1)
            elif r is None:a=a[None,:]
            elif c is None:a=a[:,None]
            elif r>c:a=a.T
            names=[f"c{i}" for i in range(a.shape[1])]
            g.configure(columns=names)
            g.heading("#0",text=self.labels[r].split(" · ")[1] if r is not None else "Index")
            headers=[str(idx[c]+i) if c is not None else "Value" for i in range(len(names))]
            for name,title in zip(names,headers):
                g.heading(name,text=title);g.column(name,width=112,anchor="e",stretch=False)
            digits=int(self.digits.get())
            if not 0<=digits<=16:raise ValueError("Choose 0–16 digits.")
            code={"General":"g","Scientific":"e","Fixed":"f"}[self.fmt.get()]
            self.data=[["Index"]+headers]
            for i,row in enumerate(a):
                values=[format(v,f".{digits}{code}") if isinstance(v,(np.floating,np.complexfloating,float,complex)) else string(v) for v in row]
                head=str(idx[r]+i if r is not None else 0)
                g.insert("","end",text=head,values=values,tags=("alternate",) if i%2 else ())
                self.data.append([head]+values)
        except (ValueError,TypeError,OSError,KeyError) as exc:self.report(str(exc))

    def copy(self):
        out=io.StringIO()
        writer=csv.writer(out,delimiter="\t",lineterminator="\n")
        writer.writerows(self.data)
        self.clipboard_clear();self.clipboard_append(out.getvalue())


    def plot_series(self):
        if self.ds is None or self.ds.dtype.kind not in "biuf":
            return self.report("Select a real numeric array to plot rows or columns.")
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
        from matplotlib.figure import Figure
        from viewer import math_label
        r,c=self.axes()
        if r is None or c is None or r==c:
            return self.report("Choose distinct row and column dimensions.")
        dialog=tk.Toplevel(self);dialog.title("Plot array series");dialog.transient(self.winfo_toplevel());dialog.grab_set()
        pane=ttk.Frame(dialog,padding=16);pane.pack()
        vars_=[]
        for i,(label,initial) in enumerate((("Series","Columns"),("Series indices, comma separated","0"),("X series index (optional)",""),
                                            ("First sample","0"),("Last sample (inclusive)",""),("Sample stride","1"))):
            var=tk.StringVar(value=initial);vars_.append(var)
            ttk.Label(pane,text=label).grid(row=i,column=0,sticky="w",padx=4,pady=3)
            w=ttk.Combobox(pane,textvariable=var,state="readonly",values=["Rows","Columns"]) if i==0 else ttk.Entry(pane,textvariable=var)
            w.grid(row=i,column=1)
        def show():
            try:
                direction,indices,xcol,lo,hi,step=(v.get() for v in vars_)
                xdim,series_dim=(r,c) if direction=="Columns" else (c,r)
                first,last,step=int(lo),int(hi) if hi else self.ds.shape[xdim]-1,int(step)
                series=[int(v) for v in indices.split(",")]
                n=self.ds.shape[series_dim]
                if any(not 0<=v<n for v in series) or (xcol and not 0<=int(xcol)<n):
                    raise ValueError("Series index outside dataset.")
                if not 0<=first<=last<self.ds.shape[xdim] or step<1:
                    raise ValueError("Choose a valid sample window and a positive stride.")
                if len(range(first,last+1,step))*(len(series)+1)>1000000:
                    raise ValueError("Increase the stride to display at most a million points.")
                key=self.indices();key[xdim]=slice(first,last+1,step)
                def fetch(i):
                    key[series_dim]=i
                    return self.ds[tuple(key)]
                x=fetch(int(xcol)) if xcol else np.arange(first,last+1,step)
                fig=Figure(figsize=(7,4),layout="constrained");ax=fig.add_subplot()
                for i in series:ax.plot(x,fetch(i),label=str(i))
                ax.legend(title=direction);ax.grid(alpha=.2)
                ax.set(xlabel=math_label(direction+" "+xcol if xcol else "Sample index"),ylabel=math_label(self.ds.name.rsplit("/",1)[-1]))
                result=tk.Toplevel(self);result.title(self.ds.name+" · array series")
                canvas=FigureCanvasTkAgg(fig,result);NavigationToolbar2Tk(canvas,result)
                canvas.get_tk_widget().pack(fill="both",expand=True);canvas.draw()
                dialog.destroy()
            except (IndexError,ValueError,OSError) as exc:messagebox.showerror("Plot series",str(exc),parent=dialog)
        ttk.Button(pane,text="Plot series",command=show).grid(row=6,column=1,sticky="e",pady=7)
