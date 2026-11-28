"""Optional launcher for any system Python 3. The GUI uses its bundled runtime."""
import os
import subprocess
import sys


def main():
    folder = os.path.dirname(os.path.abspath(__file__))
    if os.name == "nt":
        binary = os.path.join(folder, "runtime", "win", "pythonw.exe")
    elif sys.platform.startswith("linux"):
        return subprocess.call(["/bin/sh", os.path.join(folder, "fieldwork.sh")] + sys.argv[1:])
    else:
        sys.stderr.write("This build supports Windows and Ubuntu on x86-64.\n")
        return 1
    program = os.path.join(folder, "viewer", "start.py")
    try:
        env = os.environ.copy()
        if sys.platform.startswith("linux"):
            env["LD_LIBRARY_PATH"] = os.path.join(folder, "runtime", "linux", "lib")
        return subprocess.call([binary, "-I", "-B", program] + sys.argv[1:], env=env)
    except OSError as error:
        sys.stderr.write("Extract the complete Fieldwork folder before launching.\n")
        sys.stderr.write(str(error) + "\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
