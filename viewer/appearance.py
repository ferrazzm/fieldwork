"""Desktop theme for fieldwork."""
import math
import tkinter as tk
from tkinter import font as tkfont
from PIL import Image, ImageDraw, ImageTk

NAVY = "#131a31"
PANEL = "#1c263e"
MINT = "#98f2d8"
TEAL = "#006c66"
INK = "#162a39"
MUTED = "#536877"
MIST = "#e9f4f1"


def header_pattern(parent):
    canvas = tk.Canvas(parent, background=NAVY, highlightthickness=0, borderwidth=0)
    canvas.place(relwidth=1, relheight=1)
    def draw(event):
        canvas.delete("all")
        for i in range(13):
            points = []
            for x in range(-8, event.width + 10, 8):
                phase = x / max(event.width, 1)
                y = event.height * (.44 + .35 * math.cos(8 * phase + i * .06)
                                    + .37 * math.sin(13 * phase - i * .055)) + (i - 6) * 4
                if .40 < phase < .60:
                    if len(points)>3:canvas.create_line(points,fill="#283c54")
                    points=[]
                else:points.extend((x,y))
            canvas.create_line(points, fill=("#223454", "#263e57", "#29495a")[i % 3])
    canvas.bind("<Configure>", draw)


def interface_font(root):
    families = set(tkfont.families(root))
    return next((name for name in ("Inter", "Segoe UI", "Noto Sans", "DejaVu Sans", "Arial")
                 if name in families), "Helvetica")


def theme(view, style):
    sans = view.font
    for name in ("TkDefaultFont", "TkTextFont", "TkHeadingFont", "TkMenuFont", "TkCaptionFont",
                 "TkSmallCaptionFont", "TkIconFont", "TkTooltipFont"):
        tkfont.nametofont(name, root=view.root).configure(family=sans)
    style.configure(".", font=(sans, 10), foreground=INK)
    style.configure("Title.TLabel", font=(sans, 23, "bold"), foreground=INK)
    style.configure("Section.TLabel", font=(sans, 10, "bold"), foreground=INK)
    style.configure("Muted.TLabel", foreground=MUTED)
    style.configure("Sidebar.TFrame", background=PANEL)
    style.configure("Sidebar.TLabel", background=PANEL, foreground="#b7c9d6", font=(sans, 10))
    style.configure("SidebarTitle.TLabel", background=PANEL, foreground="white", font=(sans, 17, "bold"))
    style.configure("File.Treeview", background=PANEL, fieldbackground=PANEL, foreground="#e3edf3",
                    bordercolor=PANEL, lightcolor=PANEL, darkcolor=PANEL, font=(sans, 10))
    style.map("File.Treeview", background=[("selected", "#304e60")], foreground=[("selected", MINT)])
    style.configure("Status.TLabel", background=NAVY, foreground="#c6d9df", font=(sans, 9))
    style.configure("TEntry", padding=(4,3), fieldbackground="#f9fcfb", bordercolor="#c5d5d4",
                    lightcolor="#f9fcfb", darkcolor="#f9fcfb")
    style.map("TEntry", bordercolor=[("focus", TEAL)])
    style.configure("Treeview.Heading", foreground=INK, background="#e5eeed", font=(sans,9,"bold"))
    style.map("Data.Treeview", background=[("selected","#c6e7dd")], foreground=[("selected",INK)])
    style.configure("TNotebook", background="white", borderwidth=0, tabmargins=(0,0,0,4))
    view.surface_images = []
    def surface(name, base, states):
        def tile(color):
            size = max(18, round(view.root.winfo_fpixels("1i") * .22))
            image = Image.new("RGBA", (size*4, size*4))
            ImageDraw.Draw(image).rounded_rectangle((0,0,size*4-1,size*4-1), radius=size*1.35, fill=color)
            photo = ImageTk.PhotoImage(image.resize((size,size), Image.Resampling.LANCZOS))
            view.surface_images.append(photo)
            return photo
        style.element_create(name, "image", tile(base), *((state,tile(color)) for state,color in states),
                             border=round(view.surface_images[-1].width()/2)-1, sticky="nsew")
    def button(name, element, base, states, fg):
        surface(element,base,states)
        style.layout(name, [(element, {"sticky":"nsew","children":[("Button.focus",{"sticky":"nsew",
                     "children":[("Button.padding",{"sticky":"nsew","children":[("Button.label",{"sticky":"nsew"})]})]})]})])
        style.map(name,background=[("active",NAVY if name=="Header.TButton" else "white")])
        style.configure(name, background=NAVY if name=="Header.TButton" else "white", foreground=fg, padding=(10,5), font=(sans,10,"bold"), anchor="center")
        style.map(name,foreground=[("disabled","#6b7c80")])
    button("TButton","Soft.surface","#eaf2f1",[("disabled","#eff2f2"),("pressed","#c5ded9"),("active","#d6e8e4")],INK)
    button("Primary.TButton","Primary.surface",TEAL,[("disabled","#dbe6e4"),("pressed","#004e49"),("active","#008278")],"white")
    button("Header.TButton","Mint.surface",MINT,[("pressed","#73ceb6"),("active","#b3ffe9")],NAVY)
    button("Mode.TRadiobutton","Mode.surface","#eaf2f1",[("selected",TEAL),("active","#d6e8e4")],INK)
    style.map("Mode.TRadiobutton",foreground=[("disabled",MUTED),("selected","white")])
    surface("Nav.surface","#edf2f2",[("selected",NAVY),("active","#d9eae5")])
    style.layout("TNotebook.Tab",[("Nav.surface",{"sticky":"nsew","children":[("Notebook.padding",
                 {"sticky":"nsew","children":[("Notebook.focus",{"children":[("Notebook.label",{})]})]})]})])
    style.configure("TNotebook.Tab",padding=(14,6),font=(sans,10,"bold"))
    style.map("TNotebook.Tab",foreground=[("selected","white"),("!selected",INK)])
