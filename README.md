# fieldwork

fieldwork is a desktop viewer for large HDF5 simulation files on Windows and Ubuntu. Open a field, average a range of timesteps, then click a point on the map to inspect a spatial profile or follow that cell through time.

## Download and open fieldwork

1. Click **[Releases](https://github.com/ferrazzm/fieldwork/releases/latest)**, also available on the right side of the repository homepage.
2. Under **Assets**, click **fieldwork.zip**. This ZIP contains the ready-to-run app for both platforms, including Python and the required libraries.
3. Extract the **entire ZIP** into a folder you want to keep. Open the extracted folder and launch the app for your system.

| System | How to launch |
| --- | --- |
| Windows 10 or 11, 64-bit Intel or AMD | Double-click **fieldwork.exe**. |
| Ubuntu Desktop 22.04 or newer, 64-bit Intel or AMD | Double-click **fieldwork**. If your file manager does not launch it, open a terminal in the extracted folder and run `bash fieldwork.sh`. |

## Explore your first field

1. Click **Open file…** and choose your HDF5 file.
2. Expand a group in **File browser** and click a numeric dataset. To find a field by name, type its prefix in **Search fields**, for example `ion_`.
3. For a map with time, **Contour** opens on the last timestep with finite, nonzero data in the selected plane. This skips trailing empty frames from an interrupted simulation.
4. Hover over the map to read the coordinates and field value. Click to mark a cell, then open **Profile** to inspect a cut or select **Time trace** to see how that cell changes over time.

## Average a map or profile

Set **First index** and **Last index**, then click **Apply**. Indices start at zero and both endpoints count. For example, **10** through **19** averages ten timesteps. Set both boxes to **19** to inspect just frame 19. You can scroll over a box or hold **+** or **−** to change its value before applying.

The contour shows the time mean at each cell. The axial and radial profiles show cuts through that averaged map. For a dataset with one spatial axis and one time axis, **Profile** shows the average at each spatial position.

| In the Profile tab | What you measure |
| --- | --- |
| **Axial** or **Radial** | A horizontal or vertical cut through the selected cell. Change the cut index to move the line. Click two points on the curve to measure the mean over that **spatial** interval. |
| **Time trace** | The field value at one selected cell across timesteps. Click the first and last points of interest to see that cell’s **time** mean. For a map, click **Apply** to average the entire field over the same window. |

## Adjust a plot or play a movie

- **Colour and scale.** Contours start with the jet palette. Choose another in **Settings → Contour palette**. For periodic data such as phase, try **twilight**. Enable **Log contour** to display the magnitude on a logarithmic scale. For a time average, fieldwork averages the signed values first. Zeros appear white and still count in the average.
- **Contour lines.** Increase **Contour lines** to draw level curves over the colour map. Set it to zero to show only the filled contour.
- **Playback.** In **Contour** or **Profile**, click **Play movie** to loop through the selected timesteps. For playback, equal endpoints mean the full history. Adjust **Speed** while it runs. **Stop movie** holds the visible frame, and **Apply** returns to the selected average. Contour and spatial-profile movies estimate a common scale using the 1st and 99th percentiles so frames are easier to compare.
- **Export.** Use the plot toolbar to pan, zoom, or save a figure. **Export field…** saves the displayed field and coordinates as an NPZ file. **Export CSV…** saves the active profile.

## Tell fieldwork which axis is time

If you expect a map and see a time profile, or the movie advances through faces instead of timesteps, open **Settings** for that dataset. The rows follow the order of dimensions in the HDF5 file. Set **Use as** according to the layout below, then click **Save settings**.

| Dimensions in file order | Set “Use as” in that order |
| --- | --- |
| `(x, y)` — static 2D map | Coordinate 1, Coordinate 2 |
| `(z, r, t)` — map evolving in time | Coordinate 1, Coordinate 2, Coordinate 4 |
| `(t, face)` — one value per face at each timestep | Coordinate 4, Coordinate 1 |
| `(z, r, θ, t)` — volume evolving in time | Coordinate 1, Coordinate 2, Coordinate 3, Coordinate 4 |

**Coordinate 4** is time. **Coordinate 3** selects the slice through a volume. In the contour, Coordinate 1 runs vertically and Coordinate 2 horizontally, following the HDFCompass row and column convention. Use **Saved axis name** to change a label. Fieldwork remembers roles and names for that group path and number of dimensions, including when you open another file.

## Inspect the raw numbers

Open **Array table** to inspect individual HDF5 values. It starts at row 0, column 0 of the selected plane. Use the scrollbars to move through a large array and **Raw timestep** to choose a frame independently of the plot average. **Transpose** swaps the displayed rows and columns. Choose **Scientific** or **Fixed** and set the digit count, or copy the visible page as tab-separated values for a spreadsheet.
