"""Register the portable Linux launcher at its current extracted location."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def register(folder):
    exe=folder/"fieldwork"
    icon=folder/"viewer"/"mark256.png"
    if not exe.is_file() or not icon.is_file():return
    # Desktop Entry values have an escaping layer in addition to Exec quoting.
    def escape(value):
        return str(value).replace("\\","\\\\").replace("\n","\\n").replace("\r","\\r").replace("\t","\\t")
    arg=str(exe).replace("%","%%")
    for character in ('\\','"',chr(96),'$'):
        arg=arg.replace(character,'\\'+character)
    content=("\u005bDesktop Entry\u005d\nType=Application\nName=fieldwork\nTerminal=false\n"
             f'Exec="{escape(arg)}" %f\nIcon={escape(icon)}\nStartupWMClass=Fieldwork\n'
             "Categories=Science;DataVisualization;\n")
    directory=Path(os.environ.get("XDG_DATA_HOME") or Path.home()/".local/share")/"applications"
    entry=directory/"fieldwork.desktop"
    try:
        if entry.exists() and entry.read_text()==content:return
        directory.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w",dir=directory,delete=False) as out:
            out.write(content)
        os.replace(out.name,entry)
        if shutil.which("gio"):
            subprocess.Popen(["gio","set",str(exe),"metadata::custom-icon",icon.as_uri()],
                             stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    except (OSError,UnicodeError):
        pass
