"""HDF5 axis discovery and bounded reads. Plot arrays are ordered (y, x)."""
from dataclasses import dataclass
from itertools import product
import math
import h5py
import numpy as np


def string(value):
    if isinstance(value, bytes):
        return value.decode(errors="replace")
    return str(value)


def axis_info(ds):
    axes = []
    for i in range(ds.ndim):
        dim = ds.dims[i]
        coord = next((a for a in dim.values() if a.shape == (ds.shape[i],) and a.dtype.kind in "iuf"), None)
        label = dim.label or (coord.name.split("/")[-1] if coord is not None else "")
        if coord is None and label and label in ds.parent:
            a = ds.parent[label]
            if isinstance(a, h5py.Dataset) and a.shape == (ds.shape[i],) and a.dtype.kind in "iuf":
                coord = a
        units = string(coord.attrs.get("units", "")) if coord is not None else ""
        axes.append((label or f"dim {i}", coord.name if coord is not None else "", units))
    return axes


@dataclass(frozen=True)
class Selection:
    x: int
    y: int | None
    t: int | None
    start: int
    end: int
    fixed: tuple
    stride: int = 1
    method: str = "Step mean"
    member: str = ""
    component: str = "Magnitude"


def coordinates(ds, axes, dim, indices):
    name = axes[dim][1]
    return ds.file[name][indices] if name else np.arange(indices.start, indices.stop, indices.step or 1)


def movie_limits(ds, selection, bounds, dimensions, fixed, contour, cancelled):
    """Estimate linear and magnitude limits with bounded reads across the movie."""
    first,last=bounds
    frames=np.unique(np.linspace(first,last,min(32,last-first+1),dtype=int))
    key=list(fixed)
    side=64 if len(dimensions)==2 else 4096
    for axis in dimensions:
        count=math.ceil(ds.shape[axis]/selection.stride)
        step=selection.stride*max(1,math.ceil(count/side))
        key[axis]=slice(None,None,step)
    source=ds.fields(selection.member) if selection.member else ds
    samples=[]
    for frame in frames:
        if cancelled():raise InterruptedError
        key[selection.t]=int(frame)
        values=np.asarray(source[tuple(key)])
        if np.iscomplexobj(values):values=np.abs(values)
        values=values[np.isfinite(values)].astype(float,copy=False)
        samples.append(values[values!=0] if contour else values)
    values=np.concatenate(samples)
    def limits(a):
        if not a.size:return None
        low,high=np.percentile(a,[1,99])
        if low==high:
            # Sparse face profiles can put both quantiles on the same baseline.
            differing=a[a!=low]
            if differing.size:
                below,above=np.percentile(differing,[1,99])
                return min(low,below),max(high,above)
            pad=abs(low)*.01 or 1.
            return low-pad,high+pad
        return low,high
    return limits(values),limits(np.abs(values[values!=0]))


def last_useful_step(ds, selection, cancelled):
    """Search the selected plane at full spatial resolution with bounded tile reads."""
    s = selection
    source = ds.fields(s.member) if s.member else ds
    spatial = sorted((s.x, s.y))
    rows, cols = (ds.shape[d] for d in spatial)
    stop = ds.shape[s.t]
    batch = 1
    while stop:
        start = max(0, stop - batch)
        latest = None
        key = list(s.fixed)
        for row in range(0, rows, 64):
            key[spatial[0]] = slice(row, row + 64)
            for col in range(0, cols, 64):
                if cancelled():
                    raise InterruptedError
                key[spatial[1]] = slice(col, col + 64)
                key[s.t] = slice(start, stop)
                values = source[tuple(key)]
                time_axis = sum(d < s.t for d in spatial)
                values = np.moveaxis(values, time_axis, 0)
                hit = np.flatnonzero((np.isfinite(values) & (values != 0)).any(axis=(1, 2)))
                if hit.size:
                    candidate = start + int(hit[-1])
                    if candidate == stop - 1:
                        return candidate
                    latest = candidate if latest is None else max(latest, candidate)
        if latest is not None:
            return latest
        stop = start
        batch = min(1024, 262144 // (min(rows, 64) * min(cols, 64)))
    return None


def field(ds, s, axes, cancelled=lambda: False, progress=lambda n: None):
    active = [d for d in (s.y, s.x, s.t) if d is not None]
    if len(set(active)) != len(active) or any(d < 0 or d >= ds.ndim for d in active):
        raise ValueError("Choose a distinct dimension for each active axis.")
    if s.stride < 1 or any(n == 0 for n in ds.shape):
        raise ValueError("A plot needs nonempty dimensions and a positive spatial stride.")
    if s.t is not None and not 0 <= s.start <= s.end < ds.shape[s.t]:
        raise ValueError("Time indices must be inside the dataset, with first ≤ last.")
    for i, n in enumerate(ds.shape):
        if i not in active and not 0 <= s.fixed[i] < n:
            raise ValueError(f"Fixed index for dimension {i} must be in 0…{n-1}.")
    spatial = [d for d in (s.y, s.x) if d is not None]
    shape = tuple(math.ceil(ds.shape[d] / s.stride) for d in spatial)
    if math.prod(shape) > 4_000_000:
        raise ValueError("Choose a larger spatial stride to display at most 4 million points. All selected time steps are still used.")
    out = np.empty(shape)
    source = ds.fields(s.member) if s.member else ds
    start, stop = (s.start, s.end + 1) if s.t is not None else (0, 1)
    weighted = s.t is not None and s.method == "Time-weighted mean" and stop-start > 1
    if weighted and not axes[s.t][1]:
        raise ValueError("A time-weighted mean requires a time coordinate array. Attach a coordinate in Axis settings.")
    tile = 128 if len(shape) == 2 else 8192
    blocks = [range(0, n, tile) for n in shape]
    total = math.prod(len(b) for b in blocks) * (stop-start)
    done = 0
    for offsets in product(*blocks):
        dest = tuple(slice(k, min(k+tile, n)) for k, n in zip(offsets, shape))
        sums = np.zeros(tuple(v.stop-v.start for v in dest))
        counts = np.zeros_like(sums)
        deviation = s.t is not None and s.method == "Step deviation"
        if deviation:
            mean = np.zeros_like(sums)
        key = list(s.fixed)
        for d, v in zip(spatial, dest):
            key[d] = slice(v.start*s.stride, min(ds.shape[d],v.stop*s.stride), s.stride)
        batch = max(1, min(1024, 262144 // sums.size))
        for k in range(start, stop, batch):
            if cancelled():
                raise InterruptedError
            end = min(k+batch, stop)
            if s.t is not None:
                key[s.t] = slice(k, end)
            a = np.asarray(source[tuple(key)])
            if a.dtype.kind == "c":
                a = {"Magnitude": np.abs, "Real": np.real, "Imaginary": np.imag}[s.component](a)
            a = a.transpose([sorted(active).index(d) for d in active]).astype(float, copy=False)
            if s.t is None:
                a = a[..., None]
            valid = np.isfinite(a)
            if weighted:
                # Integrate only intervals with two finite endpoints, including batch boundaries.
                times = np.asarray(ds.file[axes[s.t][1]][k:end], dtype=float)
                if k != start:
                    times = np.r_[last_time, times]
                    a = np.concatenate([last_plane[..., None], a], axis=-1)
                dt = np.diff(times)
                if not np.all(np.isfinite(times)) or np.any(dt <= 0):
                    raise ValueError("Time coordinates must be finite and strictly increasing.")
                ok = np.isfinite(a[..., :-1]) & np.isfinite(a[..., 1:])
                sums += np.where(ok, (a[..., :-1]*.5+a[..., 1:]*.5)*dt, 0).sum(-1)
                counts += (ok*dt).sum(-1)
                last_plane, last_time = a[..., -1], times[-1]
            elif deviation:
                # Merge centered second moments, avoiding cancellation for nearly constant fields.
                size = valid.sum(-1)
                avg = np.divide(np.where(valid,a,0).sum(-1),size,out=np.zeros_like(sums),where=size>0)
                diff = avg-mean
                total_count = counts+size
                ratio = np.divide(size,total_count,out=np.zeros_like(sums),where=total_count>0)
                sums += np.where(valid,(a-avg[...,None])**2,0).sum(-1) + diff**2*counts*ratio
                mean += diff*ratio
                counts = total_count
            else:
                sums += np.where(valid, a, 0).sum(-1)
                counts += valid.sum(-1)
            done += end-k
            progress(done/total)
        out[dest] = np.divide(sums, counts, out=np.full_like(sums, np.nan), where=counts > 0)
        if deviation:
            np.sqrt(out[dest],out=out[dest])
    coords = [coordinates(ds, axes, d, slice(0, ds.shape[d], s.stride)) for d in spatial]
    return out, coords


