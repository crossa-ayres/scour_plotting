"""
Longitudinal profile of a bridge structure: a section along the flow
(upstream to downstream) through the structure, in the same construction-
drawing style as the scour cross sections.

The profile shows, with station 0+00 at the upstream face of the structure
(Match Line A) and the downstream face at the structure length (Match Line B):
    - the bridge deck cut in section
    - the existing spread footing seen beyond (optional)
    - new spread footings beyond each face (optional)
    - the riprap blanket under the structure, with a sloping key-in toe or
      a flat extension upstream and downstream
    - the existing ground line
    - contraction scour, total scour and long-term degradation elevations,
      and the water surface (each optional)
    - match lines at the structure faces, length/slope braces over each
      riprap segment (L1, L2, L3) and elevation call-outs

A second view, the profile along the abutment walls (centerline_riprap=),
covers riprap placed on a side slope up against the walls: the 3D riprap is
projected onto the profile plane, with the side slope from the wall in front
and the centerline riprap behind it faded with dashed (hidden) outlines.
"""
import numpy as np
import matplotlib
import matplotlib.pyplot as plt
import matplotlib.ticker as plticker
from matplotlib.patches import Polygon, PathPatch, FancyArrowPatch
from matplotlib.path import Path
from matplotlib.transforms import IdentityTransform, blended_transform_factory

from . import data_processing_utils as dpu
from .data_processing_utils import (
    DRAWING_RC, FONT_SIZE_KEYS, DRAWING_FONT, CONCRETE, WINGWALL_FILL,
    LW_STRUCTURE, LW_GROUND, LW_SCOUR, LW_SCOUR_TOTAL, LW_WATER,
    H_SCALES, V_SCALES, CALLOUT_STYLE, CalloutPlacer, parse_slope,
    fill_polygon_with_image, _pick_scale, _fmt_scale, _station_label,
    _water_symbol, FILTER_FILL,
)

PROFILE_ZORDER = dict(footing_beyond=0.90, filter=0.95, end_footing=1.00, deck=1.10,
                      riprap_under=1.15, riprap=1.20, riprap_edge=1.25,
                      ground=2.30, scour=2.40, water=2.45, match=2.60,
                      brace=3.00, cl_hidden=1.22, cl_edge=1.26, wall_footing=1.30)


CL_HIDDEN_COLOR = "#a52a2a"     # centerline riprap seen through the side slope


# ---------------------------------------------------------------------------
# geometry
# ---------------------------------------------------------------------------
def _fmt_el(y):
    return f"{float(y):.2f}"


def _slope_text(h, v):
    if h == 0:
        return "FLAT"
    return f"{h:g}H:{v:g}V"


def riprap_profile_geometry(length, top_us, top_ds, depth,
                            us_length=0.0, us_slope="2:1",
                            ds_length=0.0, ds_slope="2:1",
                            us_key_el=None, ds_key_el=None,
                            filter_thickness=0.0):
    """
    Riprap blanket in profile.

    Under the structure (station 0 to `length`) the riprap is a layer of
    thickness `depth` whose top runs from `top_us` (upstream face) to
    `top_ds` (downstream face). Beyond each face it continues for the given
    horizontal length:
        sloped (H:V > 0): the top slopes down at H:V to the key-in toe at
                          the end of the segment; the bottom runs parallel
                          to the top (one depth below) until it reaches the
                          key-in elevation, then flat at that elevation out
                          to the toe
        flat (slope 0):   a level extension of the same thickness
    Returns a dict with the polygon, the top line, the toes and the three
    segments (for the L1 / L2 / L3 braces).
    """
    L = float(length)
    d = float(depth)
    tA, tB = float(top_us), float(top_ds)
    top = [(0.0, tA), (L, tB)]
    bot = [(0.0, tA - d), (L, tB - d)]
    toes = {}
    keyed = {}
    segs = []

    def side(key, face_x, face_top, seg_len, slope, direction, key_el=None):
        h, v = parse_slope(slope)
        if h != 0 and key_el is not None:
            # Sloped feature defined by slope + key-in bottom elevation: the
            # horizontal length follows from the drop to the key-in.
            drop_k = face_top - float(key_el)
            if drop_k <= 0:
                raise ValueError(
                    f"{'Upstream' if key == 'us' else 'Downstream'} key-in bottom elevation "
                    f"({float(key_el):.2f}) must be below the top of riprap at the face ({face_top:.2f}).")
            seg_len = drop_k * h / v
        seg_len = float(seg_len or 0.0)
        if seg_len <= 0:
            return None, None
        x_end = face_x + direction * seg_len
        if h == 0:
            t_end, b_end = (x_end, face_top), (x_end, face_top - d)
            segs.append(dict(key=key, x0=min(face_x, x_end), x1=max(face_x, x_end),
                             length=seg_len, slope_text="FLAT"))
            return t_end, b_end
        # Top of riprap slopes at H:V down to the key-in toe at the end of the
        # segment. The bottom of riprap runs parallel to the top (one riprap
        # depth below it) until it reaches the key-in elevation, then runs
        # flat at that elevation out to the toe, so the key has a flat bottom
        # and the sloped layer keeps the full riprap depth.
        drop = seg_len * v / h
        t_end = face_top - drop
        segs.append(dict(key=key, x0=min(face_x, x_end), x1=max(face_x, x_end),
                         length=seg_len, slope_text=_slope_text(h, v)))
        if drop > d:
            x_k = face_x + direction * (seg_len - d * h / v)
            toes[key] = ((x_k + x_end) / 2.0, t_end)
            keyed[key] = (x_end, t_end)
            return (x_end, t_end), [(x_k, t_end)]
        # Slope drops less than the riprap depth: keep a level bottom from
        # the face with a short vertical end face.
        toes[key] = (x_end - direction * min(d, seg_len) / 2.0, face_top - d)
        return (x_end, t_end), [(x_end, face_top - d)]

    def as_list(b):
        return b if isinstance(b, list) else [b]

    us_t, us_b = side("us", 0.0, tA, us_length, us_slope, -1, us_key_el)
    if us_t is not None:
        top.insert(0, us_t)
        if us_b is not None:
            bot[0:0] = as_list(us_b)
    mid_slope = (tA - tB) / L if L > 0 else 0.0
    segs.append(dict(key="mid", x0=0.0, x1=L, length=L,
                     slope_text=f"{mid_slope:.3f} FT/FT"))
    ds_t, ds_b = side("ds", L, tB, ds_length, ds_slope, +1, ds_key_el)
    if ds_t is not None:
        top.append(ds_t)
        if ds_b is not None:
            bot.extend(as_list(ds_b)[::-1])
    poly = top + bot[::-1]
    order = {"us": 0, "mid": 1, "ds": 2}
    segs.sort(key=lambda s: order[s["key"]])

    # Filter layer: same logic as the cross-section abutments - a layer of
    # constant thickness directly under the riprap, following the bottom of
    # riprap. Its top is the riprap bottom (out to the key-in toes, so the
    # filter also lines the flat bottom of each key-in) and its bottom is the
    # same line lowered by the filter thickness. Thickness is vertical, as
    # for the riprap in profile, so the bends stay at the same stations.
    ft = float(filter_thickness or 0.0)
    filt = None
    filt_bottom = {}
    upper = list(bot)
    if "us" in keyed:
        upper.insert(0, keyed["us"])
    if "ds" in keyed:
        upper.append(keyed["ds"])
    if ft > 0:
        lower = [(x, y - ft) for x, y in upper]
        filt = upper + lower[::-1]
        filt_bottom = dict(us_face=tA - d - ft, ds_face=tB - d - ft)
        for k in ("us", "ds"):
            if k in keyed:
                # bottom of filter under the flat key-in, at the key-in centre
                filt_bottom[k] = (toes[k][0], keyed[k][1] - ft)
    return dict(polygon=poly, top=top, bottom=bot, toes=toes, segments=segs,
                top_us=tA, top_ds=tB, depth=d, length=L,
                filter=filt, filter_thickness=ft, filter_bottom=filt_bottom,
                bottom_chain=upper)


def _chain_eval(chain, xs):
    """Evaluate a polyline (x increasing, vertical steps allowed) at xs;
    NaN outside its station range."""
    pts = np.asarray(chain, float)
    out = np.interp(xs, pts[:, 0], pts[:, 1])
    out[(xs < pts[0, 0] - 1e-9) | (xs > pts[-1, 0] + 1e-9)] = np.nan
    return out


def _end_lengths(g):
    """Horizontal length of the upstream / downstream end segments of a
    riprap_profile_geometry result (0 where there is none)."""
    out = {"us": 0.0, "ds": 0.0}
    for s in g["segments"]:
        if s["key"] in out:
            out[s["key"]] = float(s["length"])
    return out


def _side_slope_family(L, wall, cl, n=15, wall_geom=None, cl_geom=None):
    """
    Riprap profiles at stations across the side slope, between the wall
    profile and the centerline profile (top elevations, depths, key-in
    elevations and end-segment lengths interpolated linearly). Their
    envelope is the outline of the 3D riprap seen in projection, so the
    key-ins and end slopes transition smoothly from the wall to the
    centerline.

    The end of the riprap in plan is a straight toe line from the wall toe
    to the centerline toe, so the end-segment LENGTH is interpolated and the
    end slope of each intermediate profile follows from its length and drop.
    (Interpolating the H:V ratio instead makes the intermediate profiles
    reach past both the wall and the centerline toes.)
    """
    def lerp(a, b, t):
        if a is None or b is None:
            return a if b is None else b
        return float(a) + (float(b) - float(a)) * t

    if wall_geom is None:
        wall_geom = riprap_profile_geometry(
            L, wall["top_us"], wall["top_ds"], wall["depth"],
            wall.get("us_length", 0), wall.get("us_slope", "2:1"),
            wall.get("ds_length", 0), wall.get("ds_slope", "2:1"),
            wall.get("us_key_el"), wall.get("ds_key_el"), 0.0)
    if cl_geom is None:
        cl_geom = riprap_profile_geometry(
            L, cl["top_us"], cl["top_ds"], cl["depth"],
            cl.get("us_length", 0), cl.get("us_slope", "2:1"),
            cl.get("ds_length", 0), cl.get("ds_slope", "2:1"),
            cl.get("us_key_el"), cl.get("ds_key_el"), 0.0)
    len_w, len_c = _end_lengths(wall_geom), _end_lengths(cl_geom)

    out = []
    for t in np.linspace(0.0, 1.0, n + 2)[1:-1]:
        kw = {}
        ok = True
        top_t = {"us": lerp(wall["top_us"], cl["top_us"], t),
                 "ds": lerp(wall["top_ds"], cl["top_ds"], t)}
        for side in ("us", "ds"):
            try:
                hw, vw = parse_slope(wall.get(f"{side}_slope", "2:1"))
                hc, vc = parse_slope(cl.get(f"{side}_slope", "2:1"))
            except ValueError:
                ok = False
                break
            if (hw == 0) != (hc == 0):
                ok = False          # one flat, one sloped: no meaningful blend
                break
            seg = lerp(len_w[side], len_c[side], t)
            kw[f"{side}_length"] = seg
            kw[f"{side}_key_el"] = None     # length given directly
            if hw == 0:
                kw[f"{side}_slope"] = "0"
                continue
            key_t = lerp(wall.get(f"{side}_key_el"), cl.get(f"{side}_key_el"), t)
            if key_t is None or seg <= 0:
                # no key-in elevation given: blend the slope, keep the length
                m = lerp(hw / vw, hc / vc, t)
            else:
                drop = top_t[side] - float(key_t)
                if drop <= 0:
                    ok = False
                    break
                m = seg / drop
            kw[f"{side}_slope"] = f"{m:.9g}:1"
        if not ok:
            return []
        try:
            out.append(riprap_profile_geometry(
                L, top_t["us"], top_t["ds"],
                lerp(wall["depth"], cl["depth"], t),
                kw["us_length"], kw["us_slope"], kw["ds_length"], kw["ds_slope"],
                kw["us_key_el"], kw["ds_key_el"], 0.0))
        except ValueError:
            continue
    return out


def riprap_envelope(geoms, n=1500):
    """
    Outline of several riprap profiles projected onto one profile plane
    (the "X-ray" view along the walls): at every station the top is the
    highest riprap top and the bottom the lowest riprap bottom of any of
    the profiles that reach that station.
    Returns (top_chain, bottom_chain, polygon).
    """
    xs = [p[0] for g in geoms for p in g["top"] + g["bottom_chain"]]
    x0, x1 = min(xs), max(xs)
    grid = np.unique(np.concatenate([np.asarray(xs, float), np.linspace(x0, x1, n)]))
    tops = np.vstack([_chain_eval(g["top"], grid) for g in geoms])
    bots = np.vstack([_chain_eval(g["bottom_chain"], grid) for g in geoms])
    ok = np.isfinite(tops).any(axis=0)
    grid = grid[ok]
    top = np.nanmax(tops[:, ok], axis=0)
    bot = np.nanmin(bots[:, ok], axis=0)
    top_chain = list(zip(grid, top))
    bot_chain = list(zip(grid, bot))
    return top_chain, bot_chain, top_chain + bot_chain[::-1]


def _line_max(points, x0, x1):
    """Highest y of a polyline over [x0, x1] (None if it does not reach)."""
    pts = np.asarray(points, float)
    if len(pts) < 2:
        return None
    xs = np.linspace(x0, x1, 25)
    order = np.argsort(pts[:, 0])
    px, py = pts[order, 0], pts[order, 1]
    m = (xs >= px.min()) & (xs <= px.max())
    if not m.any():
        return None
    return float(np.interp(xs[m], px, py).max())


# ---------------------------------------------------------------------------
# drawing helpers
# ---------------------------------------------------------------------------
def _brace(ax, x0, x1, y, h, r, **kw):
    """Curly brace over [x0, x1], base at y, tip at y + h (data units)."""
    xm = (x0 + x1) / 2.0
    r = max(min(r, (x1 - x0) / 4.0), 1e-9)
    ym = y + h / 2.0
    verts = [(x0, y), (x0, ym), (x0 + r, ym),
             (xm - r, ym), (xm, ym), (xm, y + h),
             (xm, ym), (xm + r, ym),
             (x1 - r, ym), (x1, ym), (x1, y)]
    codes = [Path.MOVETO, Path.CURVE3, Path.CURVE3,
             Path.LINETO, Path.CURVE3, Path.CURVE3,
             Path.CURVE3, Path.CURVE3,
             Path.LINETO, Path.CURVE3, Path.CURVE3]
    ax.add_patch(PathPatch(Path(verts, codes), facecolor="none", edgecolor="black",
                           linewidth=0.7, zorder=PROFILE_ZORDER["brace"], **kw))


class _ExtraLeaders(matplotlib.artist.Artist):
    """
    Extra leader lines from an already placed call-out label to further
    targets (one label pointing at two toes, two identical footings, ...).
    Drawn after the CalloutPlacer has positioned the labels.
    """

    def __init__(self, ax, pairs):
        super().__init__()
        self.axes = ax
        self.figure = ax.figure
        self._pairs = pairs
        self.set_zorder(CALLOUT_STYLE["zorder"] + 0.05)

    def draw(self, renderer):
        ax = self.axes
        for ann, xy in self._pairs:
            if not ann.get_visible():
                continue
            try:
                bb = matplotlib.text.Text.get_window_extent(ann, renderer)
                tx, ty = ax.transData.transform(xy)
            except Exception:
                continue
            if not np.all(np.isfinite([bb.x0, bb.x1, tx, ty])):
                continue
            sx = min(max(tx, bb.x0), bb.x1)
            sy = min(max(ty, bb.y0), bb.y1)
            if bb.x0 < tx < bb.x1:          # target straight above/below
                sy = bb.y0 if ty < bb.y0 else bb.y1
            else:
                sx = bb.x0 if tx < bb.x0 else bb.x1
                sy = (bb.y0 + bb.y1) / 2.0
            arr = FancyArrowPatch((sx, sy), (tx, ty), transform=IdentityTransform(),
                                  arrowstyle="-|>", mutation_scale=6, linewidth=0.6,
                                  color="black", shrinkA=0, shrinkB=0)
            arr.set_figure(self.figure)
            arr.draw(renderer)
        self.stale = False


def _callout_ann(ax, xy, text):
    style = dict(CALLOUT_STYLE)
    style["fontsize"] = dpu._fs(CALLOUT_STYLE["fontsize"])
    style["textcoords"] = "figure pixels"
    return ax.annotate(text.upper(), xy, xytext=(0, 0), ha="left", **style)


def _wall_view_segments(rg, cg, env_poly):
    """
    L1 / L2 / L3 segments for the projected view along the walls. The end
    segments run from the structure face to the farthest toe of the riprap
    as drawn (the wall riprap or the centerline riprap seen through the side
    slope, whichever reaches farther), so each brace matches the outline.
    When that differs from the riprap at the wall, the wall length and the
    wall / centerline end slopes are given as well.
    """
    L = rg["length"]
    xs = [p[0] for p in env_poly]
    reach = {"us": max(0.0, -min(xs)), "ds": max(0.0, max(xs) - L)}
    w = {s["key"]: s for s in rg["segments"]}
    c = {s["key"]: s for s in cg["segments"]}
    out = []
    for key in ("us", "mid", "ds"):
        if key == "mid":
            out.append(dict(w["mid"]))
            continue
        ws, cs = w.get(key), c.get(key)
        if ws is None and cs is None:
            continue
        ext = max(reach[key], ws["length"] if ws else 0.0, cs["length"] if cs else 0.0)
        if ext <= 1e-6:
            continue
        x0, x1 = (-ext, 0.0) if key == "us" else (L, L + ext)
        s = dict(key=key, x0=x0, x1=x1, length=ext)
        wl = ws["length"] if ws else 0.0
        if abs(wl - ext) > 0.005:
            s["length_note"] = f"{wl:.2f} FT AT WALL"
        wt = ws["slope_text"] if ws else None
        ct = cs["slope_text"] if cs else None
        if wt and ct and wt != ct:
            s["slope_text"] = f"{wt} AT WALL, {ct} AT CL"
        elif wt or ct:
            s["slope_text"] = wt or ct
        else:
            s["slope_text"] = ""
        out.append(s)
    return out


def _wall_view_callouts(ax, L, rg, cg, riprap, cr, side_slope, note):
    """Call-outs for the profile along the walls (projected view)."""
    out = []
    tA, tB, d = rg["top_us"], rg["top_ds"], rg["depth"]
    cA, cB, dc = cg["top_us"], cg["top_ds"], cg["depth"]
    lbl = riprap.get("label") or "Riprap"
    try:
        h, v = parse_slope(side_slope)
    except (TypeError, ValueError):
        h, v = 0.0, 1.0

    def at(a, b, f):
        return a + (b - a) * f

    if abs(tA - tB) < 0.005:
        out.append(_callout_ann(ax, (0.55 * L, tA), f"{lbl} Along Walls, Top of Riprap El. {_fmt_el(tA)}"))
    else:
        out.append(_callout_ann(ax, (0.55 * L, at(tA, tB, 0.55)),
                                f"{lbl} Along Walls, Top of Riprap El. {_fmt_el(tA)} to {_fmt_el(tB)}"))
    # side slope: between the wall top and the centerline riprap top
    if h > 0:
        wA, wB = (tA - cA) * h / v, (tB - cB) * h / v
        width = f"{wA:.2f} ft" if abs(wA - wB) < 0.005 else f"{wA:.2f} to {wB:.2f} ft"
        txt = f"Side Slope {h:g}H:{v:g}V From Wall to Centerline Riprap (Horiz. Width {width})"
    else:
        txt = "Riprap Level From Wall to Centerline Riprap"
    out.append(_callout_ann(ax, (0.3 * L, (at(tA, tB, 0.3) + at(cA, cB, 0.3)) / 2.0), txt))
    if abs(cA - cB) < 0.005:
        out.append(_callout_ann(ax, (0.75 * L, cA), f"Tie-In to Centerline Riprap, Top El. {_fmt_el(cA)}"))
        out.append(_callout_ann(ax, (0.85 * L, cA - dc), f"Bottom of Riprap El. {_fmt_el(cA - dc)}"))
    else:
        out.append(_callout_ann(ax, (0.75 * L, at(cA, cB, 0.75)),
                                f"Tie-In to Centerline Riprap, Top El. {_fmt_el(cA)} to {_fmt_el(cB)}"))
        out.append(_callout_ann(ax, (0.85 * L, at(cA, cB, 0.85) - dc),
                                f"Bottom of Riprap El. {_fmt_el(cA - dc)} to {_fmt_el(cB - dc)}"))
    for key in ("us", "ds"):
        if key in rg["toes"]:
            tx, ty = rg["toes"][key]
            out.append(_callout_ann(ax, (tx, ty), f"Wall Riprap Key-In Toe El. {_fmt_el(ty)}"))
        if key in cg["toes"]:
            cx, cy = cg["toes"][key]
            if key not in rg["toes"] or abs(cy - rg["toes"][key][1]) > 0.005:
                out.append(_callout_ann(ax, (cx, cy), f"Centerline Riprap Key-In Toe El. {_fmt_el(cy)}"))
    if rg["filter"]:
        ft = rg["filter_thickness"]
        flbl = cr.get("filter_label") or riprap.get("filter_label") or "Filter"
        out.append(_callout_ann(ax, (0.45 * L, at(cA, cB, 0.45) - dc - 0.5 * ft), f"{flbl} ({ft:g} ft thick)"))
        out.append(_callout_ann(ax, (0.65 * L, at(cA, cB, 0.65) - dc - ft),
                                f"Bottom of Filter El. {_fmt_el(cA - dc - ft)}"
                                + ("" if abs(cA - cB) < 0.005 else f" to {_fmt_el(cB - dc - ft)}")))
    if note:
        out.append(_callout_ann(ax, (0.92 * L, at(cA, cB, 0.92) - 0.5 * dc), note))
    return out


# ---------------------------------------------------------------------------
# figure
# ---------------------------------------------------------------------------
def create_profile_figure(*args, **kwargs):
    """
    Longitudinal profile figure. See _create_profile_impl for the inputs.
    font_scale: multiplier on every text size (1.0 = standard drawing sizes).
    """
    try:
        scale = float(kwargs.pop("font_scale", 1.0) or 1.0)
    except (TypeError, ValueError):
        scale = 1.0
    scale = min(max(scale, 0.5), 4.0)
    rc = dict(DRAWING_RC)
    for k in FONT_SIZE_KEYS:
        rc[k] = DRAWING_RC[k] * scale
    dpu._FONT_SCALE = scale
    try:
        with plt.rc_context(rc):
            return _create_profile_impl(*args, **kwargs)
    finally:
        dpu._FONT_SCALE = 1.0


def _create_profile_impl(length,
                         riprap=None,
                         deck=None,
                         footing=None,
                         end_footings=None,
                         ground=None,
                         scour=None,
                         wse=None,
                         title="LONGITUDINAL PROFILE",
                         match_labels=("MATCH LINE A", "MATCH LINE B"),
                         match_stations=None,
                         show_braces=True,
                         show_callouts=True,
                         include_riprap_texture=True,
                         riprap_rock_scale=1.0,
                         fig_width=15, fig_height=5,
                         h_scale="Auto", v_scale="Auto",
                         flow_arrow=True,
                         centerline_riprap=None,
                         side_slope="2:1",
                         centerline_note="Centerline riprap shown dashed - see centerline profile"):
    """
    length        structure length along the flow (ft): upstream face at
                  station 0 (Match Line A), downstream face at `length`
                  (Match Line B)
    riprap        dict(top_us, top_ds, depth, us_slope, us_key_el,
                       ds_slope, ds_key_el, us_length, ds_length, label)
                  or None. A sloped end is set by its slope and key-in
                  bottom elevation (length = drop x H/V); us_length /
                  ds_length are used for flat (0 slope) ends, or for a
                  sloped end when no key-in elevation is given.
                  Optional filter_thickness (ft, 0 = none) and
                  filter_label add a cross-hatched filter layer under
                  the riprap, as on the cross-section abutments.
    deck          dict(top, bottom, us_ext=0, ds_ext=0) or None; drawn from
                  -us_ext to length + ds_ext
    footing       existing spread footing seen beyond:
                  dict(bottom, top, us_ext=0, ds_ext=0, label) or None
    end_footings  {"us": dict(length, bottom, top, label), "ds": {...}};
                  each extends outward from its face. Either may be None.
    ground        [(station, elev), ...] existing ground along the profile
    scour         dict(contraction=, total=, ltd=) elevations (None = skip)
    wse           water surface elevation or None
    match_labels  (upstream, downstream) match-line labels; a blank label
                  (or None for the whole pair) hides that match line
    match_stations (upstream, downstream) match-line stations (ft); None
                  (or a None entry) puts it at that structure face

    Profile along the abutment walls (riprap sloping up against the walls):
    centerline_riprap  riprap dict of the centerline profile (same keys as
                  `riprap`). When given, `riprap` is the riprap along the
                  wall face and the figure is the 3D riprap projected onto
                  the profile plane: the outline is the envelope of the wall
                  and centerline riprap, the side slope from the wall down
                  to the centerline riprap is drawn as the visible surface,
                  and the centerline riprap behind it is faded with dashed
                  (hidden) outlines. The existing footing at the wall is
                  drawn see-through in front of the riprap.
    side_slope    transverse H:V of the riprap from the wall down to the
                  centerline riprap (used for the side-slope call-out)
    centerline_note  call-out text pointing at the dashed centerline riprap
                  ("" to leave it off)
    """
    L = float(length)
    ml_sta = [0.0, L]
    for i in (0, 1):
        try:
            if match_stations is not None and match_stations[i] is not None:
                ml_sta[i] = float(match_stations[i])
        except (TypeError, ValueError, IndexError):
            pass
    fig, ax = plt.subplots()
    xs_all, ys_all = [0.0, L], []
    if match_labels:
        xs_all += [ml_sta[i] for i in (0, 1) if i < len(match_labels) and match_labels[i]]
    legend_handles = []

    # ---- existing spread footing seen beyond --------------------------------
    callouts, extra = [], []
    if footing:
        fx0 = -float(footing.get("us_ext", 0) or 0)
        fx1 = L + float(footing.get("ds_ext", 0) or 0)
        fb, ft = float(footing["bottom"]), float(footing["top"])
        if ft > fb and fx1 > fx0:
            poly = [(fx0, fb), (fx0, ft), (fx1, ft), (fx1, fb)]
            if centerline_riprap:
                # wall view: the abutment footing sits at the wall, in front
                # of the projected riprap - drawn see-through
                ax.add_patch(Polygon(poly, closed=True, facecolor="0.80", edgecolor="none",
                                     alpha=0.55, zorder=PROFILE_ZORDER["wall_footing"]))
                ax.add_patch(Polygon(poly, closed=True, facecolor="none", edgecolor="black",
                                     linewidth=LW_STRUCTURE * 0.75,
                                     zorder=PROFILE_ZORDER["wall_footing"] + 0.01))
            else:
                ax.add_patch(Polygon(poly, closed=True, zorder=PROFILE_ZORDER["footing_beyond"],
                                     **WINGWALL_FILL))
                ax.add_patch(Polygon(poly, closed=True, facecolor="none", edgecolor="black",
                                     linewidth=LW_STRUCTURE * 0.75,
                                     zorder=PROFILE_ZORDER["footing_beyond"] + 0.01))
            xs_all += [fx0, fx1]; ys_all += [fb, ft]
            if show_callouts:
                lbl = footing.get("label") or "Existing Spread Footing"
                callouts.append(_callout_ann(ax, (fx0 + 0.15 * (fx1 - fx0), ft),
                                             f"{lbl}\nBottom = {_fmt_el(fb)}, Top = {_fmt_el(ft)}"))

    # ---- new spread footings beyond each face -------------------------------
    end_polys = []
    ef_anns = {}
    for key, face, d in (("us", 0.0, -1), ("ds", L, +1)):
        ef = (end_footings or {}).get(key)
        if not ef:
            continue
        el = float(ef.get("length", 0) or 0)
        eb, et = float(ef["bottom"]), float(ef["top"])
        if el <= 0 or et <= eb:
            continue
        x_out = face + d * el
        poly = [(min(face, x_out), eb), (min(face, x_out), et),
                (max(face, x_out), et), (max(face, x_out), eb)]
        end_polys.append(poly)
        ax.add_patch(Polygon(poly, closed=True, zorder=PROFILE_ZORDER["end_footing"], **CONCRETE))
        ax.add_patch(Polygon(poly, closed=True, facecolor="none", edgecolor="black",
                             linewidth=LW_STRUCTURE, zorder=PROFILE_ZORDER["end_footing"] + 0.01))
        xs_all += [x_out]; ys_all += [eb, et]
        if show_callouts:
            lbl = ef.get("label") or "New Spread Footing"
            text = f"{lbl}\nBottom = {_fmt_el(eb)}, Top = {_fmt_el(et)}"
            target = (face + d * 0.6 * el, eb)
            callouts.append(_callout_ann(ax, target, text))

    # ---- riprap ---------------------------------------------------------------
    rg = None
    cg = None
    if riprap:
        rg = riprap_profile_geometry(L, riprap["top_us"], riprap["top_ds"], riprap["depth"],
                                     riprap.get("us_length", 0), riprap.get("us_slope", "2:1"),
                                     riprap.get("ds_length", 0), riprap.get("ds_slope", "2:1"),
                                     riprap.get("us_key_el"), riprap.get("ds_key_el"),
                                     riprap.get("filter_thickness", 0.0))
        if centerline_riprap:
            cr = centerline_riprap
            cg = riprap_profile_geometry(L, cr["top_us"], cr["top_ds"], cr["depth"],
                                         cr.get("us_length", 0), cr.get("us_slope", "2:1"),
                                         cr.get("ds_length", 0), cr.get("ds_slope", "2:1"),
                                         cr.get("us_key_el"), cr.get("ds_key_el"), 0.0)
            for face, w_top, c_top in (("upstream", rg["top_us"], cg["top_us"]),
                                       ("downstream", rg["top_ds"], cg["top_ds"])):
                if w_top < c_top - 1e-6:
                    raise ValueError(f"Top of riprap at the wall ({w_top:.2f}) is below the centerline "
                                     f"riprap ({c_top:.2f}) at the {face} face.")
            env_top, env_bot, env_poly = riprap_envelope(
                [rg, cg] + _side_slope_family(L, riprap, cr, wall_geom=rg, cl_geom=cg))
            rg["segments"] = _wall_view_segments(rg, cg, env_poly)
            rg["wall_top"] = rg["top"]
            rg["top"] = env_top
            rg["polygon"] = env_poly
            ft_w = float(cr.get("filter_thickness", riprap.get("filter_thickness", 0.0)) or 0.0)
            rg["filter_thickness"] = ft_w
            rg["filter"] = (env_bot + [(x, y - ft_w) for x, y in env_bot][::-1]) if ft_w > 0 else None
            rg["env_bottom"] = env_bot
        if rg["filter"]:
            # cross-hatched like the cross-section filter, drawn over the
            # footing seen beyond and under the riprap and new end footings
            ax.add_patch(Polygon(rg["filter"], closed=True, zorder=PROFILE_ZORDER["filter"],
                                 **FILTER_FILL))
            ax.add_patch(Polygon(rg["filter"], closed=True, facecolor="none", edgecolor="black",
                                 linewidth=0.6, zorder=PROFILE_ZORDER["filter"] + 0.01))
            xs_all += [p[0] for p in rg["filter"]]; ys_all += [p[1] for p in rg["filter"]]
        poly = rg["polygon"]
        ax.add_patch(Polygon(poly, closed=True, facecolor="white", edgecolor="none",
                             linewidth=0, zorder=PROFILE_ZORDER["riprap_under"]))
        if include_riprap_texture:
            t_rr = rg["depth"]

            def rock_px(a, t=t_rr):
                (x0, y0), (x1, y1) = a.transData.transform([(0, 0), (1, 1)])
                return 0.5 * t * abs(y1 - y0) * (riprap_rock_scale or 1.0)
            fill_polygon_with_image(ax, poly, None, linewidth=0, zorder=PROFILE_ZORDER["riprap"],
                                    rock_px_func=rock_px)
        ax.add_patch(Polygon(poly, closed=True, facecolor="none", edgecolor="black",
                             linewidth=1.0, zorder=PROFILE_ZORDER["riprap_edge"]))
        xs_all += [p[0] for p in poly]; ys_all += [p[1] for p in poly]
        if cg is not None:
            # centerline riprap behind the side slope: faded, dashed outline
            ax.add_patch(Polygon(cg["polygon"], closed=True, facecolor="white", edgecolor="none",
                                 alpha=0.5, zorder=PROFILE_ZORDER["cl_hidden"]))
            cl_ln = Polygon(cg["polygon"], closed=True, facecolor="none", edgecolor=CL_HIDDEN_COLOR,
                            linewidth=0.9, linestyle=(0, (6, 3)), zorder=PROFILE_ZORDER["cl_edge"])
            ax.add_patch(cl_ln)
            ax.plot([], [], color=CL_HIDDEN_COLOR, linewidth=0.9, linestyle=(0, (6, 3)),
                    label="CENTERLINE RIPRAP (HIDDEN)")

    # ---- deck -----------------------------------------------------------------
    deck_bottom = None
    if deck:
        dx0 = -float(deck.get("us_ext", 0) or 0)
        dx1 = L + float(deck.get("ds_ext", 0) or 0)
        db, dt = float(deck["bottom"]), float(deck["top"])
        if dt > db and dx1 > dx0:
            poly = [(dx0, db), (dx0, dt), (dx1, dt), (dx1, db)]
            ax.add_patch(Polygon(poly, closed=True, zorder=PROFILE_ZORDER["deck"], **CONCRETE))
            ax.add_patch(Polygon(poly, closed=True, facecolor="none", edgecolor="black",
                                 linewidth=LW_STRUCTURE, zorder=2.05))
            xs_all += [dx0, dx1]; ys_all += [db, dt]
            deck_bottom = db

    # ---- ground ---------------------------------------------------------------
    gpts = None
    if ground is not None and len(ground) >= 2:
        g = np.asarray(ground, float)
        g = g[np.isfinite(g).all(axis=1)]
        g = g[np.argsort(g[:, 0])]
        if len(g) >= 2:
            gpts = g
            ax.plot(g[:, 0], g[:, 1], color="black", linewidth=LW_GROUND,
                    zorder=PROFILE_ZORDER["ground"], label="EXISTING GROUND")
            xs_all += [g[0, 0], g[-1, 0]]; ys_all += list(g[:, 1])

    # ---- plot extents and true scale -----------------------------------------
    x0, x1 = min(xs_all), max(xs_all)
    scour = scour or {}
    for k in ("contraction", "total", "ltd"):
        if scour.get(k) is not None and np.isfinite(scour[k]):
            ys_all.append(float(scour[k]))
    if wse is not None and np.isfinite(wse):
        ys_all.append(float(wse))
    if not ys_all:
        ys_all = [0.0, 1.0]
    y0, y1 = min(ys_all), max(ys_all)
    if x1 - x0 < 1:
        x0, x1 = x0 - 5, x1 + 5
    if y1 - y0 < 1:
        y0, y1 = y0 - 1, y1 + 1

    fig.set_size_inches(fig_width, fig_height)
    mg = dpu._margins()
    ax_w = max(fig_width - mg['left'] - mg['right'], 1.0)
    ax_h = max(fig_height - mg['top'] - mg['bottom'], 1.0)
    ax.set_position([mg['left'] / fig_width, mg['bottom'] / fig_height,
                     ax_w / fig_width, ax_h / fig_height])
    e = max(dpu._FONT_SCALE, 1.0) - 1.0
    # room above the deck for the match-line labels, and above the riprap
    # segments for the length / slope braces
    head_in = 0.45 + 0.2 * e
    hs = _pick_scale((x1 - x0) * 1.04, ax_w, H_SCALES, h_scale)
    vs = _pick_scale((y1 - y0) * 1.04, ax_h - head_in, V_SCALES, v_scale)
    xc, yc = (x0 + x1) / 2.0, (y0 + y1) / 2.0 + head_in * vs / 2.0
    ax.set_xlim(xc - ax_w * hs / 2.0, xc + ax_w * hs / 2.0)
    ax.set_ylim(yc - ax_h * vs / 2.0, yc + ax_h * vs / 2.0)
    pt_x, pt_y = hs / 72.0, vs / 72.0         # ft per point on the sheet
    xl0, xl1 = ax.get_xlim()

    # earth hatch under the ground line
    if gpts is not None:
        band = 0.08 * vs
        ax.fill_between(gpts[:, 0], gpts[:, 1] - band, gpts[:, 1], facecolor='none',
                        edgecolor='0.4', hatch='////', linewidth=0, zorder=0.7)

    # ---- scour lines and water surface (across the whole profile) ------------
    sx0 = gpts[0, 0] if gpts is not None else x0
    sx1 = gpts[-1, 0] if gpts is not None else x1
    cs = scour.get("contraction")
    ts = scour.get("total")
    ltd = scour.get("ltd")
    if ts is not None and np.isfinite(ts):
        ln, = ax.plot([sx0, sx1], [ts, ts], color="black", linewidth=LW_SCOUR_TOTAL,
                      zorder=PROFILE_ZORDER["scour"], label="TOTAL SCOUR")
        ln.set_dashes([9, 3])
    if cs is not None and np.isfinite(cs):
        ln, = ax.plot([sx0, sx1], [cs, cs], color="0.35", linewidth=LW_SCOUR,
                      zorder=PROFILE_ZORDER["scour"], label="CONTRACTION SCOUR")
        ln.set_dashes([9, 2, 2, 2])
    if ltd is not None and np.isfinite(ltd):
        ln, = ax.plot([sx0, sx1], [ltd, ltd], color="0.5", linewidth=LW_SCOUR,
                      zorder=PROFILE_ZORDER["scour"], label="LONG-TERM DEGRADATION")
        ln.set_dashes([9, 2, 2, 2, 2, 2])
    if wse is not None and np.isfinite(wse):
        ax.plot([sx0, sx1], [wse, wse], color="#1f4e9c", linewidth=LW_WATER,
                zorder=PROFILE_ZORDER["water"], label="WATER SURFACE")
        _water_symbol(ax, sx0 + 0.12 * (sx1 - sx0), wse, f"WSE {_fmt_el(wse)}")

    # ---- match lines at the structure faces -----------------------------------
    y_top_struct = max([y for y in ys_all])
    if match_labels:
        y_ml_top = y_top_struct + 18 * pt_y
        tick = 30 * pt_x
        for x, lbl in ((ml_sta[0], match_labels[0]), (ml_sta[1], match_labels[1])):
            if not lbl:
                continue
            ln, = ax.plot([x, x, x + tick], [ax.get_ylim()[0], y_ml_top, y_ml_top],
                          color="black", linewidth=0.8, zorder=PROFILE_ZORDER["match"])
            ln.set_dashes([6, 3])
            ax.annotate(str(lbl).upper(), (x, y_ml_top), xytext=(1, 3),
                        textcoords="offset points", ha="left", va="bottom",
                        fontsize=dpu._fs(7), fontweight="bold", zorder=PROFILE_ZORDER["match"])

    # ---- L1 / L2 / L3 braces over the riprap segments -------------------------
    if rg is not None and show_braces:
        names = {"us": None, "mid": None, "ds": None}
        n = 1
        for s in rg["segments"]:
            names[s["key"]] = f"L{n}"; n += 1
        for s in rg["segments"]:
            sa, sb = s["x0"], s["x1"]
            env = [v for v in (
                _line_max(rg["top"], sa, sb),
                _line_max(gpts, sa, sb) if gpts is not None else None,
            ) if v is not None]
            if footing:
                fx0 = -float(footing.get("us_ext", 0) or 0)
                fx1 = L + float(footing.get("ds_ext", 0) or 0)
                if fx1 > sa and fx0 < sb:
                    env.append(float(footing["top"]))
            for pg in end_polys:
                if pg[2][0] > sa and pg[0][0] < sb:
                    env.append(pg[1][1])
            base = (max(env) if env else rg["top_us"]) + 5 * pt_y
            h = 9 * pt_y
            _brace(ax, sa, sb, base, h, 6 * pt_x)
            len_txt = f"LENGTH = {s['length']:.2f} FT"
            if s.get("length_note"):
                len_txt += f" ({s['length_note']})"
            ax.annotate(f"{names[s['key']]}\n{len_txt}\nSLOPE = {s['slope_text']}",
                        ((sa + sb) / 2.0, base + h), xytext=(0, 2), textcoords="offset points",
                        ha="center", va="bottom", fontsize=dpu._fs(6.5),
                        linespacing=1.15, zorder=PROFILE_ZORDER["brace"],
                        bbox=dict(boxstyle="square,pad=0.1", facecolor="white",
                                  edgecolor="none", alpha=0.85))

    # ---- elevation / material call-outs ---------------------------------------
    if rg is not None and show_callouts and cg is not None:
        callouts += _wall_view_callouts(ax, L, rg, cg, riprap, centerline_riprap,
                                        side_slope, centerline_note)
    elif rg is not None and show_callouts:
        tA, tB, d = rg["top_us"], rg["top_ds"], rg["depth"]
        lbl = riprap.get("label") or "Riprap"
        callouts.append(_callout_ann(ax, (0.3 * L, (tA + tB) / 2.0 - 0.5 * d - 0.2 * (tA - tB)),
                                     f"{lbl} ({d:g} FT MIN. THICKNESS)"))

        def on_ground(x, y):
            return gpts is not None and gpts[0, 0] <= x <= gpts[-1, 0] and \
                abs(float(np.interp(x, gpts[:, 0], gpts[:, 1])) - y) < 0.05

        if abs(tA - tB) < 0.005:
            xm = 0.6 * L
            ym = tA
            name = "Ground Line and Top of Riprap" if on_ground(xm, ym) else "Top of Riprap"
            callouts.append(_callout_ann(ax, (xm, ym), f"{name} El. {_fmt_el(ym)}"))
            callouts.append(_callout_ann(ax, (0.8 * L, ym - d), f"Bottom of Riprap El. {_fmt_el(ym - d)}"))
        else:
            for x, y, w in ((0.0, tA, "Upstream"), (L, tB, "Downstream")):
                xi = 0.1 * L if x == 0 else 0.9 * L
                yi = tA + (tB - tA) * xi / L
                callouts.append(_callout_ann(ax, (xi, yi), f"Top of Riprap El. {_fmt_el(y)} ({w} Face)"))
            callouts.append(_callout_ann(ax, (0.8 * L, tA + (tB - tA) * 0.8 - d),
                                         f"Bottom of Riprap El. {_fmt_el(tA - d)} to {_fmt_el(tB - d)}"))
        toes = rg["toes"]
        toe_anns = {}
        for key in ("us", "ds"):
            if key not in toes:
                continue
            tx, ty = toes[key]
            callouts.append(_callout_ann(ax, (tx, ty), f"Riprap Key-In Toe El. {_fmt_el(ty)}"))
        if rg["filter"]:
            ft = rg["filter_thickness"]
            fb = rg["filter_bottom"]
            flbl = riprap.get("filter_label") or "Filter"
            xf = 0.45 * L
            yf = tA + (tB - tA) * 0.45 - d - 0.5 * ft
            callouts.append(_callout_ann(ax, (xf, yf), f"{flbl} ({ft:g} ft thick)"))
            if abs(fb["us_face"] - fb["ds_face"]) < 0.005:
                callouts.append(_callout_ann(ax, (0.65 * L, fb["us_face"]),
                                             f"Bottom of Filter El. {_fmt_el(fb['us_face'])}"))
            else:
                callouts.append(_callout_ann(ax, (0.65 * L, tA + (tB - tA) * 0.65 - d - ft),
                                             f"Bottom of Filter El. {_fmt_el(fb['us_face'])} to "
                                             f"{_fmt_el(fb['ds_face'])}"))
            for key in ("us", "ds"):
                if key in fb:
                    bx, by = fb[key]
                    callouts.append(_callout_ann(ax, (bx, by),
                                                 f"Bottom of Filter at Key-In El. {_fmt_el(by)}"))
    if show_callouts:
        lab_x = (L + sx1) / 2.0 if sx1 > L else 0.75 * L
        if cs is not None and np.isfinite(cs):
            callouts.append(_callout_ann(ax, (lab_x, cs), f"Contraction Scour El. {_fmt_el(cs)}"))
        if ts is not None and np.isfinite(ts):
            callouts.append(_callout_ann(ax, ((sx0 + 0.0) / 2.0 if sx0 < 0 else 0.25 * L, ts),
                                         f"Total Scour El. {_fmt_el(ts)}"))

    # ---- flow arrow -------------------------------------------------------------
    if flow_arrow:
        ax.annotate("FLOW", xy=(0.11, 0.9), xytext=(0.02, 0.9), xycoords="axes fraction",
                    textcoords="axes fraction", va="center", ha="left",
                    fontsize=dpu._fs(7), fontweight="bold",
                    arrowprops=dict(arrowstyle="-|>", linewidth=1.0, color="black",
                                    shrinkA=3, shrinkB=0, mutation_scale=8),
                    zorder=3)

    # ---- grid, ticks, labels ----------------------------------------------------
    ax.xaxis.set_major_locator(plticker.MultipleLocator(hs))
    ax.xaxis.set_minor_locator(plticker.MultipleLocator(hs / 5.0))
    ax.yaxis.set_major_locator(plticker.MultipleLocator(vs))
    ax.yaxis.set_minor_locator(plticker.MultipleLocator(vs / 5.0))
    ax.xaxis.set_major_formatter(plticker.FuncFormatter(_station_label))
    ax.yaxis.set_major_formatter(plticker.FormatStrFormatter('%.0f' if vs >= 1 else '%.1f'))
    ax.grid(which='major', color='0.72', linewidth=0.45, linestyle='-')
    ax.grid(which='minor', color='0.9', linewidth=0.3, linestyle='-')
    ax.set_axisbelow(True)
    ax.tick_params(which='both', direction='in', top=True, right=True,
                   labelright=True, labelfontfamily=DRAWING_FONT)
    ax.tick_params(which='major', length=4, width=0.6)
    ax.tick_params(which='minor', length=2, width=0.4)
    for spine in ax.spines.values():
        spine.set_visible(True)
        spine.set_linewidth(0.8)
    ax.set_xlabel('PROFILE STATION (FT) - 0+00 AT UPSTREAM FACE', fontsize=dpu._fs(8))
    ax.set_ylabel('ELEVATION (FT, NAVD 88)', fontsize=dpu._fs(8))

    handles, labels = ax.get_legend_handles_labels()
    if handles:
        leg = ax.legend(loc='best', fancybox=False, framealpha=1.0, edgecolor='black',
                        title='LEGEND', title_fontsize=dpu._fs(7), fontsize=dpu._fs(6.5),
                        borderpad=0.6, handlelength=4.0)
        leg.get_frame().set_linewidth(0.6)
        leg.set_zorder(5)

    if callouts:
        y_lim_top = deck_bottom if deck_bottom is not None else None
        ax.add_artist(CalloutPlacer(ax, callouts, (None, None, None, y_lim_top)))
        if extra:
            ax.add_artist(_ExtraLeaders(ax, extra))

    # title + scale block
    fig.text(0.5, (0.42 + 0.3 * e) / fig_height, str(title).upper(), ha='center',
             va='bottom', fontsize=dpu._fs(10), fontweight='bold')
    ve = hs / vs
    fig.text(0.5, (0.22 + 0.08 * e) / fig_height,
             f"HORIZ. SCALE {_fmt_scale(hs)}     VERT. SCALE {_fmt_scale(vs)}     "
             f"(VERTICAL EXAGGERATION {f'{ve:.1f}'.rstrip('0').rstrip('.')}:1)  -  TRUE SCALE WHEN PRINTED AT "
             f"{fig_width:g}\" x {fig_height:g}\"",
             ha='center', va='bottom', fontsize=dpu._fs(6.5))
    return fig
