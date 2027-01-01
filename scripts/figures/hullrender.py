"""Numpy software renderer for HullForm documentation figures.

Loads a binary STL, rebuilds shared vertices, computes auto-smooth corner
normals, rasterizes a perspective G-buffer with 2x supersampling and shades it
with hemispherical ambient, camera-relative lights, a Fresnel rim, the design
waterline and station lines, and depth-discontinuity outlines.

Presentation only: nothing here measures or checks the geometry.
Dependencies: numpy.
"""
import numpy as np

STL_DT = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])


def load_stl(path, scale=1e-3):
    d = np.fromfile(path, dtype=STL_DT, offset=84)
    tv = d["v"].astype(np.float64).reshape(-1, 3) * scale
    key = np.round(tv / 1e-7).astype(np.int64)
    uniq, inv = np.unique(key, axis=0, return_inverse=True)
    verts = np.zeros((len(uniq), 3))
    np.add.at(verts, inv.ravel(), tv)
    cnt = np.bincount(inv.ravel(), minlength=len(uniq))[:, None]
    verts /= cnt
    tris = inv.reshape(-1, 3)
    a, b, c = verts[tris[:, 0]], verts[tris[:, 1]], verts[tris[:, 2]]
    keep = np.linalg.norm(np.cross(b - a, c - a), axis=1) > 1e-14
    return verts, tris[keep]


def corner_normals(verts, tris, angle_deg=35.0):
    """Per-corner normals with auto-smooth (faces within angle are averaged)."""
    a, b, c = (verts[tris[:, i]] for i in range(3))
    fn = np.cross(b - a, c - a)
    area = np.linalg.norm(fn, axis=1)
    fu = fn / area[:, None]
    nf = len(tris)
    corner_v = tris.ravel()
    corner_f = np.repeat(np.arange(nf), 3)
    order = np.argsort(corner_v, kind="stable")
    sf = corner_f[order]
    nv = verts.shape[0]
    starts = np.searchsorted(corner_v[order], np.arange(nv))
    val = np.bincount(corner_v, minlength=nv)
    rep = val[corner_v]
    ci = np.repeat(np.arange(len(corner_v)), rep)
    off = np.arange(rep.sum()) - np.repeat(np.cumsum(rep) - rep, rep)
    g = sf[starts[corner_v][ci] + off]
    dots = (fu[corner_f[ci]] * fu[g]).sum(1)
    w = np.where(dots > np.cos(np.radians(angle_deg)), 1.0, 0.0)
    n = np.stack([np.bincount(ci, weights=w * fn[g][:, k], minlength=len(corner_v)) for k in range(3)], 1)
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-30
    return n.reshape(nf, 3, 3), fu


def look_at(eye, target, up=(0, 0, 1)):
    f = np.asarray(target, float) - eye
    f /= np.linalg.norm(f)
    r = np.cross(f, up); r /= np.linalg.norm(r)
    u = np.cross(r, f)
    return np.stack([r, u, f])   # rows: right, up, forward


class Camera:
    def __init__(self, eye, target, fov_deg, width, height, shift=(0.0, 0.0)):
        self.eye = np.asarray(eye, float)
        self.R = look_at(self.eye, target)
        self.W, self.H = width, height
        self.f = 0.5 * width / np.tan(np.radians(fov_deg) / 2)
        self.shift = shift

    def project(self, p):
        q = (p - self.eye) @ self.R.T
        z = q[:, 2]
        x = self.W / 2 + self.f * q[:, 0] / z + self.shift[0] * self.W
        y = self.H / 2 - self.f * q[:, 1] / z + self.shift[1] * self.H
        return x, y, z


def rasterize(cam, verts, tris):
    """Return per-pixel (tri id, perspective-correct barycentrics); -1 where empty."""
    W, H = cam.W, cam.H
    X, Y, Z = cam.project(verts)
    x = X[tris]; y = Y[tris]; z = Z[tris]
    # back-face culling (screen-space winding; y points down)
    area = (x[:, 1] - x[:, 0]) * (y[:, 2] - y[:, 0]) - (x[:, 2] - x[:, 0]) * (y[:, 1] - y[:, 0])
    front = (area < 0) & (z.min(1) > 1e-3)
    ids = np.nonzero(front)[0]
    x, y, z, area = x[ids], y[ids], z[ids], area[ids]
    x0 = np.clip(np.floor(x.min(1) - 0.5).astype(int) + 1, 0, W)
    x1 = np.clip(np.floor(x.max(1) - 0.5).astype(int) + 1, 0, W)   # exclusive
    y0 = np.clip(np.floor(y.min(1) - 0.5).astype(int) + 1, 0, H)
    y1 = np.clip(np.floor(y.max(1) - 0.5).astype(int) + 1, 0, H)
    bw, bh = x1 - x0, y1 - y0
    ok = (bw > 0) & (bh > 0)
    pw = np.where(ok, 1 << np.ceil(np.log2(np.maximum(bw, 1))).astype(int), 0)
    ph = np.where(ok, 1 << np.ceil(np.log2(np.maximum(bh, 1))).astype(int), 0)
    frag_pix, frag_dep, frag_tri, frag_b = [], [], [], []
    iz = 1.0 / z
    for (sw, sh) in set(zip(pw[ok].tolist(), ph[ok].tolist())):
        sel = np.nonzero(ok & (pw == sw) & (ph == sh))[0]
        chunk = max(1, 4_000_000 // (sw * sh))
        for s0 in range(0, len(sel), chunk):
            s = sel[s0:s0 + chunk]
            ox, oy = np.meshgrid(np.arange(sw), np.arange(sh))
            px = x0[s][:, None] + ox.ravel()[None, :]
            py = y0[s][:, None] + oy.ravel()[None, :]
            inb = (px < x1[s][:, None]) & (py < y1[s][:, None])
            cx, cy = px + 0.5, py + 0.5
            xs, ys = x[s], y[s]
            e0 = (xs[:, 2:3] - xs[:, 1:2]) * (cy - ys[:, 1:2]) - (ys[:, 2:3] - ys[:, 1:2]) * (cx - xs[:, 1:2])
            e1 = (xs[:, 0:1] - xs[:, 2:3]) * (cy - ys[:, 2:3]) - (ys[:, 0:1] - ys[:, 2:3]) * (cx - xs[:, 2:3])
            e2 = (xs[:, 1:2] - xs[:, 0:1]) * (cy - ys[:, 0:1]) - (ys[:, 1:2] - ys[:, 0:1]) * (cx - xs[:, 0:1])
            A = area[s][:, None]
            b0, b1, b2 = e0 / A, e1 / A, e2 / A
            m = inb & (b0 >= -1e-9) & (b1 >= -1e-9) & (b2 >= -1e-9)
            if not m.any():
                continue
            r, c = np.nonzero(m)
            B = np.stack([b0[r, c], b1[r, c], b2[r, c]], 1)
            izs = iz[s][r]
            w = B * izs
            inv = w.sum(1)
            frag_pix.append(py[r, c] * W + px[r, c])
            frag_dep.append(1.0 / inv)
            frag_tri.append(ids[s][r])
            frag_b.append(w / inv[:, None])
    tri_img = np.full(W * H, -1, np.int64)
    bary = np.zeros((W * H, 3))
    if frag_pix:
        pix = np.concatenate(frag_pix); dep = np.concatenate(frag_dep)
        tri = np.concatenate(frag_tri); bb = np.concatenate(frag_b)
        o = np.lexsort((dep, pix))
        pix, tri, bb = pix[o], tri[o], bb[o]
        first = np.ones(len(pix), bool); first[1:] = pix[1:] != pix[:-1]
        tri_img[pix[first]] = tri[first]
        bary[pix[first]] = bb[first]
    return tri_img.reshape(H, W), bary.reshape(H, W, 3)


def hexrgb(h):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], float) / 255


def srgb_to_lin(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def lin_to_srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def line_mask(field, period_or_values, width_px, H, W):
    """Anti-aliased line coverage where a scalar world field hits given values."""
    gy, gx = np.gradient(field)
    g = np.sqrt(gx ** 2 + gy ** 2)
    g = np.where(np.isfinite(g), np.maximum(g, 1e-9), np.nan)
    best = np.full(field.shape, np.inf)
    for v in period_or_values:
        best = np.minimum(best, np.abs(field - v))
    d = best / g
    return np.clip(width_px / 2 + 0.5 - d, 0, 1)


def _nrm(a):
    return a / (np.sqrt((a * a).sum(-1, keepdims=True)) + 1e-30)


def shade(cam, verts, tris, cn, tri_img, bary, style):
    H, W = tri_img.shape
    hit = tri_img >= 0
    idx = np.flatnonzero(hit)
    t = tri_img.ravel()[idx]
    b = bary.reshape(-1, 3)[idx]
    vt = verts[tris[t]]                                   # (n,3,3)
    P = (b[:, :, None] * vt).sum(1)
    N = _nrm((b[:, :, None] * cn[t]).sum(1))
    V = _nrm(cam.eye[None, :] - P)
    ndv = (N * V).sum(1)
    N = np.where(ndv[:, None] < 0, -N, N); ndv = np.abs(ndv)
    if "tri_hull" in style:            # per-triangle colours, (n_tris, 3) sRGB
        base = srgb_to_lin(style["tri_hull"][t])
        below = srgb_to_lin(style["tri_below"][t])
    else:
        base = srgb_to_lin(hexrgb(style["hull"]))
        below = srgb_to_lin(hexrgb(style["hull_below"]))
    T = style["draft"]
    sub = np.clip((T - P[:, 2]) / 0.02 + 0.5, 0, 1)[:, None]
    alb = base * (1 - sub) + below * sub
    sky, gnd = srgb_to_lin(hexrgb("#EEF3F7")), srgb_to_lin(hexrgb("#9AA6B0"))
    hemi = 0.5 + 0.5 * N[:, 2:3]
    col = alb * (gnd * (1 - hemi) + sky * hemi) * 0.32
    for (d, inten, spec) in style["lights"]:
        L = d[0] * cam.R[0] + d[1] * cam.R[1] - d[2] * cam.R[2]   # camera space: right, up, toward viewer
        L = L / np.linalg.norm(L)
        ndl = np.clip(N @ L, 0, None)[:, None]
        col += alb * ndl * inten
        Hh = _nrm(L[None, :] + V)
        ndh = np.clip((N * Hh).sum(1), 0, None)[:, None]
        col += spec * inten * ndh ** 70 * (ndl > 0)
    fres = (1 - ndv)[:, None] ** 4
    col = col * (1 - 0.35 * fres) + sky * 0.35 * fres
    full = np.zeros((H * W, 3)); full[idx] = col
    Pf = np.full((H * W, 3), np.nan); Pf[idx] = P
    Pf = Pf.reshape(H, W, 3); col = full.reshape(H, W, 3)
    with np.errstate(invalid="ignore"):
        st = line_mask(Pf[..., 0], style["stations"], style.get("station_w", 1.2), H, W) if style["stations"] else np.zeros((H, W))
        wl = line_mask(Pf[..., 2], [T], style.get("wl_w", 2.6), H, W)
    st = np.nan_to_num(st)[..., None]; wl = np.nan_to_num(wl)[..., None]
    col = col * (1 - 0.30 * st) + srgb_to_lin(hexrgb("#5D6872")) * 0.30 * st
    col = col * (1 - 0.95 * wl) + srgb_to_lin(hexrgb(style["wl_color"])) * 0.95 * wl
    return col, hit, Pf


def render(cam, verts, tris, cn, style, ss=2):
    big = Camera(cam.eye, cam.eye + cam.R[2], 60.0, cam.W * ss, cam.H * ss, cam.shift)  # f set below
    big.R, big.f = cam.R, cam.f * ss
    tri_img, bary = rasterize(big, verts, tris)
    col, hit, P = shade(big, verts, tris, cn, tri_img, bary, style)
    # silhouette / crease outline from depth discontinuities
    dep = np.where(hit, np.nan_to_num((P - big.eye) @ big.R[2]), np.inf)
    edge = np.zeros(hit.shape)
    for ax in (0, 1):
        d1 = np.abs(np.diff(np.where(np.isfinite(dep), dep, 1e6), axis=ax))
        e = (d1 > 0.25).astype(float)
        if ax == 0:
            edge[1:] = np.maximum(edge[1:], e); edge[:-1] = np.maximum(edge[:-1], e)
        else:
            edge[:, 1:] = np.maximum(edge[:, 1:], e); edge[:, :-1] = np.maximum(edge[:, :-1], e)
    ink = srgb_to_lin(hexrgb("#25313B"))
    col = col * (1 - 0.55 * edge[..., None]) + ink * 0.55 * edge[..., None]
    alpha = np.maximum(hit.astype(float), 0.55 * edge)
    col = np.where(hit[..., None], col, ink) * alpha[..., None]   # premultiplied
    H, W = cam.H, cam.W
    col = col.reshape(H, ss, W, ss, 3).mean((1, 3))
    alpha = alpha.reshape(H, ss, W, ss).mean((1, 3))
    return col, alpha
