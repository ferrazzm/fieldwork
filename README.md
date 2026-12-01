# fieldwork

## Run from source

Use Python 3.12 with Tk available. In a virtual environment run `python -m pip install -r requirements.txt` and then `python viewer/viewer.py`. From the viewer directory run `python -m unittest test_fields test_viewer` in a graphical session.

## Portable release

Extract the entire ZIP. On 64-bit Intel or AMD Windows 10/11, open **fieldwork.exe**. On 64-bit Intel or AMD Ubuntu Desktop 22.04 or newer, open **fieldwork**, or run **bash fieldwork.sh**. After the first Ubuntu launch, fieldwork appears in the application menu with its icon. File managers supporting GIO custom icons can also show the logo on the extracted launcher. The optional `python fieldwork.py` command starts the same portable application. Both builds include the Python runtime, HDF5 reader, plotting engine and math fonts. The application starts with an empty file browser and works offline.

## Read a field

Open a local HDF5 file and select a dataset in the tree. Three-dimensional fields default to **(z, r, t)**, and two-dimensional profile histories to **(z, t)**. A 2D field with a dimension labelled r or y is treated as a static map. Use Settings to change an axis assignment, attach coordinate arrays, set fixed indices for extra dimensions, or change spatial stride. Attached HDF5 numeric dimension scales supply physical coordinates. Unlabelled dimensions use sample indices.

**First index** and **Last index** select a zero-based, inclusive time window. Press Apply or Enter. Both the contour and the spatial profile show the arithmetic mean of finite values at each cell across the selected time steps. Equal indices show one step. Contours open on the last saved timestep. Use the − / + buttons or mouse wheel over either endpoint to step through indices. The controls wrap at both ends without rereading a map. Press Apply (or Enter in an endpoint) to load the edited map window. Time reduction reads bounded blocks. Spatial stride samples the spatial grid for large plots, while retaining every selected time step.

- **Contour** shows the filled 2D field over the entire plotting area. Jet is the initial palette. Choose a different palette in Settings to save your preference. The origin is at the lower left. As in HDFCompass, the first spatial dimension (z, rows) runs vertically and the second (r, columns) runs horizontally. A click at horizontal index 12 and vertical index 40 selects file cell [40,12,:]. Physical coordinate arrays retain their association with the data and increase to the right and upward. Zero-valued results are white in the map and retain their numerical value in reductions. Check **Log contour** to mask nonpositive values and color the plot logarithmically. Set **Contour lines** to a number from 0 to 100 and press Enter. Clicking the map sets the point used for axial and radial profiles and the time trace.
- **Profile** shows a full-size axial or radial cut through the time-averaged field. A (z, t) dataset yields a time-averaged axial curve directly. Use the Axial, Radial and Time trace buttons to switch views. Typing a valid cut index moves the cut automatically. A numerical time mean appears under the time trace. Spatial curves report the equal-sample mean of the displayed profile or selected interval. Clicking twice on a spatial profile measures a spatial interval. Choose **Time trace** for a signal at the selected point, click the first time index, then click the last. For a map dataset, press Apply after the second click. A standalone signal or profile history applies the picked window immediately. The shaded range marks the applied interval, and a green segment shows its mean when both endpoints differ. A standalone time vector supports the same range picking. Time-trace previews may thin the displayed samples above 150,000 time steps. The computed mean uses every selected step.
- **Array table** displays raw HDF5 values in a paged grid. Use **Raw timestep** to browse the time dimension independently of the averaging window. Choose dimensions for the rows and columns, or click **Transpose** to exchange them. **Indices** are always in file order; enter one per dimension to set the displayed page and fixed slice. In a (z, r, t) dataset with z and r displayed, the third index selects the raw time step. Choose General, Scientific or Fixed and set the digit count. Copy a page as tab-separated data or use Plot series to overlay raw rows or columns.

The toolbar on each plot supports pan, zoom and figure export. Plot labels use bundled Computer Modern math fonts and LaTeX-style typesetting through Matplotlib MathText. Export field saves the displayed reduced data, coordinates and time window as NPZ. Export CSV saves the active curve and its selection.

## Verification and components

The source and numerical and GUI tests are in the viewer folder. From a graphical Linux session run `bash fieldwork.sh --self-test`. The Windows console diagnostic can be run explicitly using `runtime\win\python.exe -I -B viewer\start.py --self-test`. For ordinary Windows use, fieldwork.exe starts the graphical Python runtime.

Includes CPython 3.12.12 (Astral python-build-standalone 20251014), h5py 3.14.0, NumPy 2.2.6, Matplotlib 3.10.6 and their dependencies. The optional Linux Xft-enabled Tk/Tcl libraries are from Debian; notices accompany the bundled libraries.
