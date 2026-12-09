import pandas as pd 
import matplotlib
matplotlib.use('agg')
import matplotlib.artist
import matplotlib.text
import matplotlib.pyplot as plt
import matplotlib.ticker as plticker
from matplotlib.patches import Polygon
from copy import deepcopy
from matplotlib.collections import PatchCollection, PolyCollection
# shapely / shapelysmooth are only needed by the legacy Voronoi rock drawing
# (draw_riprap_voronoi), which the app no longer calls. Import them if they
# are installed so the module still loads where they are not (e.g. a
# Streamlit Community Cloud deployment without them in requirements.txt).
try:
    from shapely.geometry import Point
    from shapely.geometry import Polygon as shPoly
except ImportError:          # pragma: no cover - optional dependency
    Point = shPoly = None
from matplotlib.path import Path
from matplotlib.patches import PathPatch
from matplotlib.transforms import Bbox
from matplotlib.image import AxesImage
from pathlib import Path as FilePath
from PIL import Image as PILImage
try:
    from shapelysmooth import taubin_smooth
except ImportError:          # pragma: no cover - optional dependency
    taubin_smooth = None
from scipy.spatial import Voronoi
import numpy as np
import streamlit as st
pd.options.mode.copy_on_write = True


def recurrence_txt():
    """
    Returns a list of flags used to identify the columns in the DataFrame.
    """
    flags_100yr = ['CS + LTD Depth (100-yr)', 'Local Scour Depth (100-yr)', 'Scour Datum Elev.', 'WSE 100yr','abut scour 100','100-Year Scour Design', 'Scour Elevation 100yr']
    flags_500yr = ['CS + LTD Depth (500-yr)', 'Local Scour Depth (500-yr)', 'Scour Datum Elev.', 'WSE 500yr','abut scour 500','500-Year Scour Check', 'Scour Elevation 500yr']
    return [flags_100yr, flags_500yr]

def generate_pier_scour_df(bridge_data):
    """
    Generates a dictionary of pier data and other related data from the bridge data DataFrame.
    Args:
        bridge_data (DataFrame): DataFrame containing bridge data.
    Returns:
        list: A list containing the pier data dictionary, 
            individual pier IDs, 
            low chord data, 
            high chord data, 
            ground line data, 
            scour data DataFrame, 
            bank stations, 
            lateral stability, 
            long term degradation, 
            abutment scour elevation, 
            abutment station data, 
            and water surface elevation data.
    """
    
    pier_data_dict = {}
    events = bridge_data[['scour design interval',
                          'scour check title'	
                          ]]
    events = events.dropna()
    try:
        piles = bridge_data[["pile_sta_right_h",
                             "pile_elev_right_h",
                             "pile_sta_right_l",
                             "pile_elev_right_l",
                             "pile_sta_left_h",	
                             "pile_elev_left_h",
                             "pile_sta_left_l",	
                             "pile_elev_left_l"]]
    except:
        pass
    scour_data_df = bridge_data[['Bent ID',
                                 'Scour Elevation 100yr',
                                 'Scour Elevation 500yr',
                                 "Scour Depth 100yr",
                                 "Scour Depth 500yr"]]
    
    scour_data_df = scour_data_df[2:]
    wse = bridge_data[['WSE 100yr Station',
                       'WSE 100yr',
                       'WSE 500yr Station',
                       'WSE 500yr']]
    
    contraction_data = bridge_data[['Thawleg Elevation',
                       'LTD Depth',
                       'CS + LTD Depth (100-yr)',
                       'CS + LTD Depth (500-yr)',
                       'CS Live Bed Main Channel - Depth',
                       'CS Clear Water Main Channel - Depth']]
    
    
    
    pier_data_df = bridge_data[['Bent ID',
                                'Bent CL Sta',
                                'Scour Elevation 100yr',
                                'Scour Elevation 500yr',
                                "cse",
                                'Bridge Thickness', 
                                'Pier Stem Top Width', 
                                'Pier Stem Bottom Width',
                                'Footing Cap Width',
                                'Footing Width',
                                'Footing Cap Height',
                                'Footing Height',
                                'Bottom of Footing Elev',
                                'Low Chord Elev',
                                'High Chord Elev',
                                "Abutment Scour Datum"
                                ]]
    
    pier_data_df['Bent ID'] = pier_data_df['Bent ID'].drop_duplicates()
    target_row = pier_data_df.iloc[1]
    pier_data_df = pd.concat([pier_data_df.drop(pier_data_df.index[1]), pd.DataFrame([target_row])]).reset_index(drop=True)
    all_pile_elements = bridge_data[['Bent ID']]
    
    bridge_low_chord = bridge_data[['Bent CL Sta','Low Chord Elev']]
    target_row = bridge_low_chord.iloc[1]
    bridge_low_chord= pd.concat([bridge_low_chord.drop(bridge_low_chord.index[1]), pd.DataFrame([target_row])]).reset_index(drop=True)
    bridge_low_chord = bridge_low_chord.dropna()
    bridge_high_chord = bridge_data[['Bent CL Sta','High Chord Elev']]
    target_row = bridge_high_chord.iloc[1]
    bridge_high_chord= pd.concat([bridge_high_chord.drop(bridge_high_chord.index[1]), pd.DataFrame([target_row])]).reset_index(drop=True)
    
    bridge_high_chord = bridge_high_chord.dropna()
    
    ground_line = bridge_data[['Offset Station', 'Elev']]
    ground_line = ground_line.dropna()
  
    
    

    for index, row in pier_data_df.iterrows():
        pier_data_dict[row['Bent ID']] = row
       
    
    return [pier_data_dict, 
            bridge_low_chord, 
            bridge_high_chord, 
            ground_line, 
            scour_data_df,  
            wse,
            events,
            contraction_data,
            piles,
            all_pile_elements]

# Default riprap texture: <repo>/data/riprap-line-art-fill-open.png
DEFAULT_RIPRAP_IMAGE = (
    FilePath(__file__).resolve().parents[3] / "data" / "riprap-line-art-fill-open.png"
)


def load_image(path=None):
    """
    Load a texture image as an RGBA uint8 numpy array (H, W, 4).

    path: file path to the image. Defaults to DEFAULT_RIPRAP_IMAGE.
    Grayscale / RGB / palette images are converted to RGBA so every texture
    is handled the same way downstream.
    """
    path = FilePath(path) if path else DEFAULT_RIPRAP_IMAGE
    try:
        with PILImage.open(path) as im:
            return np.asarray(im.convert("RGBA"))
    except Exception as e:
        raise RuntimeError(f"Failed to load image '{path}': {e}")


class TiledImageFill(AxesImage):
    """
    An image artist that fills a polygon with a repeating (tiled) texture.

    The texture is tiled in *display* (pixel) space, not data space, so every
    tile is drawn square at a fixed physical size regardless of the axes'
    x/y scaling (e.g. vertical exaggeration on a station/elevation plot).
    The tiling is recomputed at every draw, so it stays undistorted after
    figure resizing, tight_layout, changes to the axis limits, or saving at
    a different dpi.
    """

    # Area-weighted mean rock diameter in riprap-line-art-fill-open.png is
    # ~1/12 of the image width; used to size tiles from a target D50.
    ROCKS_PER_TILE = 12.0

    def __init__(self, ax, vertices, texture, tile_size=1.0, rock_size=None,
                 rock_px_func=None, **kwargs):
        """
        ax: matplotlib Axes the fill belongs to
        vertices: list of (x, y) polygon vertices in data coordinates
        texture: RGBA uint8 array (from load_image)
        tile_size: printed width (and height) of one texture tile, in inches
        rock_size: optional typical rock size (D50) in elevation units (ft).
                   When given it overrides tile_size: the tile is scaled so a
                   typical rock is rock_size tall on the plot's vertical axis.
                   The tile stays square, so rocks are never stretched.
        rock_px_func: optional callable(ax) -> typical rock size in display
                   pixels, evaluated at every draw (overrides both above).
        """
        kwargs.setdefault("interpolation", "nearest")
        kwargs.setdefault("origin", "upper")
        kwargs.setdefault("zorder", 1.5)
        super().__init__(ax, **kwargs)
        self._vertices = np.asarray(vertices, dtype=float)
        self._texture = np.asarray(texture)
        self._tile_size = float(tile_size)
        self._rock_size = None if rock_size is None else float(rock_size)
        self._rock_px_func = rock_px_func
        self._tile_cache = {}
        # placeholder data/extent so the artist is valid before the first draw
        self.set_data(self._texture)
        xs, ys = self._vertices[:, 0], self._vertices[:, 1]
        self._set_extent_quiet(xs.min(), xs.max(), ys.min(), ys.max())

    def _set_extent_quiet(self, x0, x1, y0, y1):
        """
        Position the image without touching the axes.

        AxesImage.set_extent() also updates the axes data limits and, when
        autoscaling is on, resets the x/y limits to the image extent. Because
        this artist recomputes its extent on every draw, that would rescale
        the whole plot mid-draw. The fill must follow the axes, never drive
        them, so the extent is stored directly and no sticky edges are set.
        """
        self._extent = (float(x0), float(x1), float(y0), float(y1))
        self.sticky_edges.x[:] = []
        self.sticky_edges.y[:] = []
        self.stale = True

    def _scaled_tile(self, tile_px):
        """Resize the texture to a square tile of tile_px pixels (cached)."""
        tile = self._tile_cache.get(tile_px)
        if tile is None:
            img = PILImage.fromarray(self._texture)
            # Uniform (aspect-preserving) scale: tile height follows tile width.
            h, w = self._texture.shape[:2]
            tile_h = max(1, int(round(tile_px * h / w)))
            tile = np.asarray(img.resize((tile_px, tile_h), PILImage.LANCZOS))
            self._tile_cache = {tile_px: tile}
        return tile

    def draw(self, renderer):
        if not self.get_visible():
            return
        ax = self.axes
        # Polygon bounding box in display pixels
        disp = ax.transData.transform(self._vertices)
        px0, py0 = np.floor(disp.min(axis=0))
        px1, py1 = np.ceil(disp.max(axis=0))
        # Only build pixels for the part of the polygon inside the axes
        ab = ax.bbox
        x0, y0 = max(px0, np.floor(ab.x0)), max(py0, np.floor(ab.y0))
        x1, y1 = min(px1, np.ceil(ab.x1)), min(py1, np.ceil(ab.y1))
        w_px, h_px = int(x1 - x0), int(y1 - y0)
        if w_px < 1 or h_px < 1:
            return

        if self._rock_px_func is not None:
            tile_px = int(round(self._rock_px_func(ax) * self.ROCKS_PER_TILE))
        elif self._rock_size:
            # pixels per vertical data unit at the current axes scaling
            px_per_unit = abs(ax.transData.transform((0, 1))[1]
                              - ax.transData.transform((0, 0))[1])
            tile_px = int(round(self._rock_size * px_per_unit * self.ROCKS_PER_TILE))
        else:
            tile_px = int(round(self._tile_size * self.figure.dpi))
        tile_px = min(max(8, tile_px), 4096)
        tile = self._scaled_tile(tile_px)
        th, tw = tile.shape[:2]

        # Keep the pattern anchored to the polygon's top-left corner so it does
        # not shift when only part of the polygon is visible.
        off_x = int(x0 - px0) % tw
        off_y = int(py1 - y1) % th
        reps_y = -(-(h_px + off_y) // th)
        reps_x = -(-(w_px + off_x) // tw)
        tiled = np.tile(tile, (reps_y, reps_x, 1))[off_y:off_y + h_px,
                                                    off_x:off_x + w_px]
        self.set_data(tiled)

        # Map the pixel-snapped box back to data coordinates for the extent.
        (dx0, dy0), (dx1, dy1) = ax.transData.inverted().transform(
            [(x0, y0), (x1, y1)]
        )
        self._set_extent_quiet(dx0, dx1, dy0, dy1)
        super().draw(renderer)


def fill_polygon_with_image(ax, vertices, image=None, tile_size=1.0,
                            edgecolor="black", linewidth=0.75, zorder=1.5,
                            rock_size=None, rock_px_func=None):
    """
    Fill a polygon with a tiled (repeating) image texture.

    ax: matplotlib Axes
    vertices: list of (x, y) polygon vertices in data coordinates
    image: RGBA numpy array from load_image(), or a file path, or None to use
           the default riprap texture (data/riprap-line-art-fill-open.png)
    tile_size: printed size of one texture tile in inches. The tile is always
               square on the page, so the texture is never stretched by the
               axes' aspect ratio or by the size of the polygon.
    rock_size: optional typical rock size (D50, ft). Overrides tile_size and
               scales the texture so rocks match that size on the plot.
    edgecolor / linewidth: outline drawn on top of the fill (linewidth=0 for none)

    Returns (image_artist, outline_patch).
    """
    # Validate vertices
    if vertices is None or len(vertices) < 3:
        raise ValueError("Polygon must have at least 3 vertices.")
    for v in vertices:
        if len(v) != 2:
            raise ValueError("Each vertex must be a 2-element list/tuple.")

    if image is None or isinstance(image, (str, FilePath)):
        image = load_image(image)

    verts = [tuple(map(float, v)) for v in vertices]
    path = Path(verts + [verts[0]],
                [Path.MOVETO] + [Path.LINETO] * (len(verts) - 1) + [Path.CLOSEPOLY])

    # Clip patch (not drawn itself)
    clip_patch = PathPatch(path, facecolor="none", edgecolor="none",
                           transform=ax.transData)

    tiled = TiledImageFill(ax, verts, image, tile_size=tile_size,
                           rock_size=rock_size, rock_px_func=rock_px_func,
                           zorder=zorder)
    tiled.set_clip_path(clip_patch)
    ax.add_image(tiled)
    tiled.set_clip_box(ax.bbox)  # also clip to the axes area

    outline = PathPatch(path, facecolor="none", edgecolor=edgecolor,
                        linewidth=linewidth, zorder=zorder + 0.01)
    ax.add_patch(outline)
    return tiled, outline


def generate_noise_texture(size=512, roughness=4):
    """
    Generates rock-like noise by combining multiple layers of blurred noise.
    size: output image size (size x size)
    roughness: number of noise layers (more = more detail)
    """
    base = np.zeros((size, size))
    for i in range(1, roughness + 1):
        # Generate noise
        noise = np.random.rand(size, size)
        # Blur by downsampling then upsampling
        factor = 2 ** i
        small = noise[::factor, ::factor]
        # Resize back by simple repeat (cheap blur)
        blurred = np.repeat(np.repeat(small, factor, axis=0), factor, axis=1)
        blurred = blurred[:size, :size]
        base += blurred

    # Normalize texture
    base = (base - base.min()) / (base.max() - base.min())
    return base

def point_in_poly(x, y, poly: Polygon):
    """
    Uses Matplotlib's built-in contains_point.
    """
    return poly.get_path().contains_point((x, y))
def random_rock_polygon(boundary_poly: Polygon, center, radius=0.3, irregularity=0.6, num_vertices=6):
    """
    Generate a random polygon around a center point.
    Ensures vertices stay inside the boundary polygon.
    """
    angles = np.linspace(0, 2*np.pi, num_vertices, endpoint=False)
    angles += np.random.rand(num_vertices) * irregularity

    verts = []
    for a in angles:
        r = radius * (0.6 + 0.8 * np.random.rand())
        x = center[0] + r * np.cos(a)
        y = center[1] + r * np.sin(a)

        # Pull vertex inward if it falls outside the boundary polygon
        if not point_in_poly(x, y, boundary_poly):
            x = (x + center[0]) / 2
            y = (y + center[1]) / 2

        verts.append([x, y])

    return np.array(verts)
def voronoi_fill_polygon(centers,minx, miny, maxx, maxy,left_geometry, num_points=100, point_radius=0.05):
    # Generate random points
    np.random.seed(40)
    padding = 5
    points = centers

    # Create Voronoi diagram
    vor = Voronoi(points, qhull_options='Qbb Qc Qx')
    #create a list of patches for the voronoi cells
   
    patches = []

    for region in vor.regions:
        if not -1 in region and len(region) > 0:
            polygon = [vor.vertices[i] for i in region]
            if not left_geometry.contains(shPoly(polygon)):
                continue
            else:
                poly = shPoly(polygon)
                patches.append(poly)
    
    #pc = PatchCollection(
    #    patches,
    #    facecolor='none',
    #    edgecolor='black',
    #    linewidth=0.5
    #)
    
    return patches
def random_rock(center_x, center_y,  size):
    angles = np.linspace(0, 2*np.pi, np.random.randint(5, 9), endpoint=False)
    radii = size * (0.7 + 0.3*np.random.rand(len(angles)))
    xs = center_x + radii * np.cos(angles)
    ys = center_y + radii * np.sin(angles)
    #loop through existing centers and check if the new rock overlaps with any of them
    
 
    return shPoly(list(zip(xs, ys)))



# Drawing order for sloping abutments: below every other element on the
# figure (matplotlib defaults: images 0, patches 1, grid 0.5 when
# axisbelow=True, lines 2, text 3, legend 5).
ABUTMENT_ZORDER = {"filter": 0.10, "riprap": 0.20, "label": 0.30}


def draw_riprap(ax, points, image=None, tile_size=1.0, rock_size=None,
                rock_px_func=None, linewidth=1.0):
    """
    Fill an abutment riprap polygon with the tiled riprap line-art texture.

    ax: matplotlib Axes to draw on
    points: polygon vertices (e.g. left/right_polygon_points from draw_abutments)
    image: texture array/path; None uses data/riprap-line-art-fill-open.png
    tile_size: printed size of one texture tile in inches
    rock_size: typical rock size (D50, ft); overrides tile_size when given
    """
    return fill_polygon_with_image(ax, points, image=image, tile_size=tile_size,
                                   rock_size=rock_size, rock_px_func=rock_px_func,
                                   linewidth=linewidth, zorder=ABUTMENT_ZORDER["riprap"])


def draw_riprap_voronoi(points, density=18, shape_jitter=0,separation = 0.5, smoothness=-0.5):
    if shPoly is None or taubin_smooth is None:
        raise ImportError("draw_riprap_voronoi needs the 'shapely' and 'shapelysmooth' packages.")
    """Previous procedural (Voronoi) riprap generator, kept for reference."""
    geometry = shPoly(points)
    minx, miny, maxx, maxy = geometry.bounds
    centers = []
        # number of rocks
    cx = np.linspace(minx, maxx,density)
    cy = np.linspace(miny, maxy, density)
    X,Y = np.meshgrid(cx,cy)
    grid_points = np.vstack([X.ravel(), Y.ravel()]).T
    for x,y in grid_points:
        #buffer the geometry to avoid rocks being placed on the edge
        geom_buffer = geometry.buffer(5)
        if geom_buffer.intersects(Point(x, y)):
            #add small jitter to points to avoid uniform grid
            x += np.random.uniform(-shape_jitter, shape_jitter)
            y += np.random.uniform(-shape_jitter, shape_jitter)
            centers.append((x, y))

    rocks = voronoi_fill_polygon(centers,minx, miny, maxx, maxy,geometry, point_radius=0.05)
    #determing rocks object type
    rocks_smooth = []
    for rock in rocks:
        rocks_smooth.append(taubin_smooth(rock,factor=separation ,mu = smoothness, steps=6))

    rock_patches = [
        Polygon(list(poly.exterior.coords), closed=True)
        for poly in rocks_smooth
    ]
    pc = PatchCollection(rock_patches,
                    facecolor='lightgrey',
                    linewidth=0.5,
                    edgecolor='black',
                )
    return pc
# ---------------------------------------------------------------------------
# Engineering drawing style (construction-plan conventions)
# ---------------------------------------------------------------------------
DRAWING_FONT = ["Arial", "Helvetica", "Liberation Sans", "DejaVu Sans"]
DRAWING_RC = {
    "font.family": "sans-serif",
    "font.sans-serif": DRAWING_FONT,
    "font.size": 8,
    "axes.linewidth": 0.8,
    "hatch.linewidth": 0.35,
    "hatch.color": "0.35",
    "lines.dash_capstyle": "butt",
    "lines.solid_capstyle": "butt",
    "legend.fontsize": 7,
    "xtick.labelsize": 7.5,
    "ytick.labelsize": 7.5,
}
FONT_SIZE_KEYS = ("font.size", "legend.fontsize", "xtick.labelsize", "ytick.labelsize")
_FONT_SCALE = 1.0          # set per figure by create_Mainfigure(font_scale=...)


def _fs(size):
    """Font size in points scaled by the figure's font scale."""
    return size * _FONT_SCALE


def _margins():
    """Sheet margins (in), grown with the font scale so labels still fit."""
    e = max(_FONT_SCALE, 1.0) - 1.0       # extra text size over standard
    return dict(left=MARGIN['left'] + 0.45 * e, right=MARGIN['right'] + 0.45 * e,
                top=MARGIN['top'], bottom=MARGIN['bottom'] + 0.6 * e)


# line weight / linetype hierarchy (points)
LW_STRUCTURE = 1.2        # deck, abutments, piers (cut in section)
LW_GROUND = 1.0           # existing ground
LW_SCOUR_TOTAL = 1.3
LW_SCOUR = 0.9
LW_WATER = 0.8
CONCRETE = dict(facecolor="0.93", hatch="....", edgecolor="0.45", linewidth=0)
# filter layer under the riprap: white with fine cross-hatching
FILTER_FILL = dict(facecolor="white", hatch="xxxx", edgecolor="0.35", linewidth=0)
# standard engineering scales: 1 inch = N feet
H_SCALES = [1, 2, 3, 4, 5, 6, 10, 20, 30, 40, 50, 60, 100, 200, 300, 400, 500, 600, 1000]
V_SCALES = [0.5, 1, 2, 3, 4, 5, 6, 10, 20, 30, 40, 50, 60, 100]
# fixed sheet margins (inches) so the plot area has a true scale
MARGIN = dict(left=0.85, right=0.85, top=0.15, bottom=1.15)


def _pick_scale(span_ft, length_in, choices, requested="Auto"):
    """Requested scale, or the smallest standard scale that fits the span."""
    if requested not in (None, "Auto", "auto", ""):
        return float(requested)
    for sc in choices:
        if span_ft / sc <= length_in:
            return float(sc)
    return float(choices[-1])


def _fmt_scale(ft):
    return f"1\" = {ft:g}'"


def _draw_railing(ax, bridge_high_chord, height=3.5, post_spacing=8.0, rails=2):
    """
    Generic bridge railing on top of the deck, following the top of deck
    (high chord) line: posts at end of deck and at `post_spacing`, a heavy
    top rail at `height` above the deck and `rails - 1` evenly spaced
    intermediate rails. Dimensions in feet.
    """
    hc = bridge_high_chord[['Bent CL Sta', 'High Chord Elev']].apply(
        pd.to_numeric, errors='coerce').dropna().sort_values('Bent CL Sta')
    if len(hc) < 2:
        return
    xs = hc['Bent CL Sta'].to_numpy(float)
    ys = hc['High Chord Elev'].to_numpy(float)
    x0, x1 = xs[0], xs[-1]
    if x1 <= x0:
        return

    def deck(x):
        return np.interp(x, xs, ys)

    # posts: both ends plus evenly spaced intermediate posts
    spacing = post_spacing if post_spacing and post_spacing > 0 else (x1 - x0)
    n = max(1, int(np.ceil((x1 - x0) / spacing)))
    post_x = np.linspace(x0, x1, n + 1)
    inset = min(0.25, (x1 - x0) / 100.0)          # keep end posts on the deck
    post_x[0] += inset
    post_x[-1] -= inset
    segs = [((px, deck(px)), (px, deck(px) + height)) for px in post_x]

    from matplotlib.collections import LineCollection
    ax.add_collection(LineCollection(segs, colors='black', linewidths=0.8,
                                     zorder=2.1), autolim=True)
    # rails follow the deck profile
    rx = np.unique(np.concatenate([np.linspace(post_x[0], post_x[-1], 50),
                                   xs[(xs > post_x[0]) & (xs < post_x[-1])]]))
    ax.plot(rx, deck(rx) + height, color='black', linewidth=LW_STRUCTURE,
            zorder=2.1, solid_capstyle='butt')
    for k in range(1, max(1, int(rails))):
        frac = k / float(max(1, int(rails)))
        ax.plot(rx, deck(rx) + height * frac, color='black', linewidth=0.6,
                zorder=2.1)


WINGWALL_FILL = dict(facecolor="0.96", hatch="....", edgecolor="0.6", linewidth=0)
WINGWALL_FACE_FILL = dict(facecolor="white", edgecolor="none", linewidth=0)


def wingwall_geometry(pier_data_dict, bent_ids, wingwalls):
    """
    Elevation-view geometry of each wingwall, drawn like a typical bridge
    plan elevation: the wall face with a sloping top, the top of the wall
    shown as a band (the wall thickness seen beyond), the end of the wall
    shown with its thickness, and a spread footing under the wall.

    wingwalls: {"left": {...}, "right": {...}} (either side may be omitted
    or None). Each side takes, in feet:
        length              horizontal length from the back (bank-side)
                            face of the abutment stem out along the bank.
                            The wall is drawn from the front (channel-side)
                            face of the stem, so it overlaps the abutment.
        top_start           top elevation at the abutment
        top_end             top elevation at the end of the wingwall
        bottom              bottom of the wall = top of the wingwall footing
        thickness           wall thickness (default 1.0)
        footing_thickness   footing thickness (default 1.5; 0 = no footing)
        footing_toe         footing projection beyond the end of the wall
                            (default 2.0)
    Returns {"left": {"wall", "cap", "end", "footing"}, "right": {...}};
    each entry is a list of (x, y) points (footing may be None).
    """
    left_id, right_id = find_abutment_ids(pier_data_dict, bent_ids)
    out = {}
    for key, bid, d in (("left", left_id, -1), ("right", right_id, +1)):
        ww = (wingwalls or {}).get(key)
        if not ww:
            continue
        pdat = pier_data_dict[bid]
        cl = float(pdat['Bent CL Sta'])
        half = max(float(pdat['Pier Stem Top Width']), float(pdat['Pier Stem Bottom Width'])) / 2.0
        back = cl + d * half                       # bank-side face of the stem
        front = cl - d * half                      # channel-side face of the stem
        length = float(ww.get("length", 0) or 0)
        if length <= 0:
            continue
        end = back + d * length
        span = abs(end - front)
        t0 = float(ww["top_start"]); t1 = float(ww["top_end"])
        b0 = float(ww["bottom"])
        th = ww.get("thickness")
        th = 1.0 if th is None else float(th)
        th = min(max(th, 0.0), 0.5 * span)
        ft = ww.get("footing_thickness")
        ft = 1.5 if ft is None else max(float(ft), 0.0)
        toe = ww.get("footing_toe")
        toe = 2.0 if toe is None else max(float(toe), 0.0)
        if not np.all(np.isfinite([front, end, t0, t1, b0, th, ft, toe])) or t0 <= b0 or t1 <= b0:
            continue
        inner = end - d * th                       # inside face at the end of the wall
        # the top band: the top line repeated one wall thickness toward the
        # abutment, parallel to the top, meeting the abutment back face
        t0_in = t0 - (t0 - t1) * th / span
        wall = [(front, b0), (front, t0), (end, t1), (end, b0)]
        cap = [(end, t1), (front, t0), (front, t0_in), (inner, t1)] if th > 0 else None
        end_face = [(end, b0), (end, t1), (inner, t1), (inner, b0)] if th > 0 else None
        footing = None
        if ft > 0:
            footing = [(front, b0 - ft), (front, b0), (end + d * toe, b0),
                       (end + d * toe, b0 - ft)]
        out[key] = {"wall": wall, "cap": cap, "end": end_face, "footing": footing}
    return out


def draw_wingwalls(ax, pier_data_dict, bent_ids, wingwalls, geometry=None):
    """
    Draw wingwalls in elevation beyond each abutment, styled like a bridge
    plan elevation: the wall face in a light concrete pattern (lighter than
    the cut section, since the wingwall is seen beyond the section), the
    top of the wall and the end of the wall drawn as plain bands showing the
    wall thickness, and the spread footing below. Everything sits behind
    the abutment, so the part of the wall against the abutment is hidden by
    the abutment section.
    """
    lw = LW_STRUCTURE * 0.75
    if geometry is None:
        geometry = wingwall_geometry(pier_data_dict, bent_ids, wingwalls)
    for key, g in geometry.items():
        if g.get("footing"):
            ax.add_patch(Polygon(g["footing"], closed=True, zorder=0.94, **WINGWALL_FILL))
            ax.add_patch(Polygon(g["footing"], closed=True, facecolor="none", edgecolor="black",
                                 linewidth=lw, zorder=0.945))
        ax.add_patch(Polygon(g["wall"], closed=True, zorder=0.95, **WINGWALL_FILL))
        for part in ("cap", "end"):
            if g.get(part):
                ax.add_patch(Polygon(g[part], closed=True, zorder=0.955, **WINGWALL_FACE_FILL))
                ax.add_patch(Polygon(g[part], closed=True, facecolor="none", edgecolor="black",
                                     linewidth=lw * 0.8, zorder=0.96))
        ax.add_patch(Polygon(g["wall"], closed=True, facecolor="none", edgecolor="black",
                             linewidth=lw, zorder=0.96))


def _ccw(poly):
    pts = np.asarray(poly, dtype=float)
    x, y = pts[:, 0], pts[:, 1]
    area = 0.5 * np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)
    return pts if area > 0 else pts[::-1]


def _compound_path(polys):
    verts, codes = [], []
    for poly in polys:
        poly = np.asarray(poly, dtype=float)
        verts.extend(list(poly) + [poly[0]])
        codes.extend([Path.MOVETO] + [Path.LINETO] * (len(poly) - 1) + [Path.CLOSEPOLY])
    return Path(np.asarray(verts), codes)


def hide_behind_wingwalls(ax, geometry, artists):
    """
    Show the parts of the abutment (and deck) that sit behind the wingwalls
    as hidden lines: the given structure artists are clipped away inside
    the wingwall outline, and their edges are redrawn there as dashed lines
    over the wingwall.
    """
    regions = []
    for g in geometry.values():
        for part in ("wall", "footing"):
            if g.get(part):
                regions.append(_ccw(g[part]))
    if not regions or not artists:
        return
    big = 1e7
    outer = np.array([(-big, -big), (big, -big), (big, big), (-big, big)])
    keep_out = PathPatch(_compound_path([outer] + [r[::-1] for r in regions]),
                         transform=ax.transData, facecolor="none", edgecolor="none")
    keep_in = PathPatch(_compound_path(regions), transform=ax.transData,
                        facecolor="none", edgecolor="none")
    hidden_dash = [4, 2.5]
    for art in artists:
        if isinstance(art, matplotlib.lines.Line2D):
            x, y = art.get_xdata(), art.get_ydata()
            art.set_clip_path(keep_out)
            if len(np.atleast_1d(x)) < 2 or art.get_linestyle() not in ("-", "solid"):
                continue
            ln, = ax.plot(x, y, color="black", linewidth=0.7, zorder=0.97)
            ln.set_dashes(hidden_dash)
            ln.set_clip_path(keep_in)
        elif isinstance(art, matplotlib.patches.Patch):
            art.set_clip_path(keep_out)
            ec = art.get_edgecolor()
            if art.get_linewidth() <= 0 or ec is None or ec[3] == 0:
                continue
            path = art.get_path().transformed(art.get_patch_transform())
            pp = PathPatch(path, facecolor="none", edgecolor="black", linewidth=0.7,
                           linestyle=(0, hidden_dash), zorder=0.97)
            ax.add_patch(pp)
            pp.set_clip_path(keep_in)


def _close_footing_tops(ax, pier_data):
    """
    Draw the top of the footing (top of the footing cap, when there is one)
    across the bottom of the stem so each footing reads as a closed block.
    No joint line is drawn between a footing cap and the footing.
    """
    try:
        cl = float(pier_data['Bent CL Sta'])
        bot = float(pier_data['Bottom of Footing Elev'])
        f_h = float(pier_data['Footing Height'])
        cap_h = float(pier_data['Footing Cap Height'])
        stem_b = float(pier_data['Pier Stem Bottom Width'])
        cap_w = float(pier_data['Footing Cap Width'])
    except (KeyError, TypeError, ValueError):
        return
    if not np.all(np.isfinite([cl, bot, f_h, cap_h, stem_b, cap_w])):
        return
    top_of_cap = bot + f_h + cap_h
    ax.plot([cl - stem_b / 2.0, cl + stem_b / 2.0], [top_of_cap, top_of_cap],
            color='black', linewidth=LW_STRUCTURE * 0.8, zorder=2.02)


def _draw_abutment_fillets(ax, pier_data_dict, bent_ids, size_ft, hs, vs):
    """
    45-degree fillet (haunch) where the deck soffit meets the channel-side
    face of each abutment wall. size_ft is the leg length (e.g. 1.0 for a
    12-inch fillet). The fillet is drawn as part of the concrete: it covers
    the corner lines and the deck/wall joint line across the top of the
    wall (monolithic deck and wall), with a heavy outline on its sloping
    face only.
    hs / vs (ft per inch) convert half a line width to data units so the
    corner lines are fully covered.
    """
    left_id, right_id = find_abutment_ids(pier_data_dict, bent_ids)
    ex = 0.8 * LW_STRUCTURE / 72.0 * hs        # ~half a line width, in ft
    ey = 0.8 * LW_STRUCTURE / 72.0 * vs
    for bid, d in ((left_id, +1), (right_id, -1)):
        pdat = pier_data_dict[bid]
        cl = float(pdat['Bent CL Sta'])
        half = float(pdat['Pier Stem Top Width']) / 2.0
        ly = float(pdat['Low Chord Elev'])
        if not np.all(np.isfinite([cl, half, ly])):
            continue
        fx = cl + d * half                          # channel-side wall face
        bx = cl - d * half + d * ex                 # just inside the bank-side face
        # covers the fillet corner and the deck/wall joint line across the
        # top of the wall, so deck and wall read as one monolithic pour
        cover = [(bx, ly + ey), (fx + d * (size_ft + ex), ly + ey),
                 (fx + d * size_ft, ly), (fx, ly - size_ft),
                 (fx - d * ex, ly - size_ft - ey), (fx - d * ex, ly - ey),
                 (bx, ly - ey)]
        ax.add_patch(Polygon(cover, closed=True, zorder=2.06, **CONCRETE))
        ax.plot([fx + d * size_ft, fx], [ly, ly - size_ft], color='black',
                linewidth=LW_STRUCTURE, zorder=2.07, solid_capstyle='projecting')


def _water_symbol(ax, x, y, label=None):
    """Standard water-surface symbol (inverted triangle over 3 shortening
    dashes) at (x, y), sized in points so it is identical at any scale."""
    from matplotlib.transforms import offset_copy
    fig = ax.figure
    ax.plot([x], [y], marker='v', markersize=5.5, color='black', linestyle='none',
            transform=offset_copy(ax.transData, fig, x=0, y=4.0, units='points'), zorder=3)
    for dy, length in ((-2.5, 12.0), (-5.0, 8.0), (-7.5, 4.0)):
        ax.plot([x], [y], marker='_', markersize=length, markeredgewidth=0.7,
                color='black', linestyle='none', zorder=3,
                transform=offset_copy(ax.transData, fig, x=0, y=dy, units='points'))
    if label:
        ax.annotate(label, (x, y), xytext=(7, 4), textcoords='offset points',
                    ha='left', va='bottom', fontsize=_fs(6.5))


def _station_label(x, _pos=None):
    """Station label in 0+00 format (offsets may be negative)."""
    sign = "-" if x < 0 else ""
    x = abs(x)
    return f"{sign}{int(x // 100)}+{x % 100:05.2f}".replace(".00", "")


def create_Mainfigure(*args, **kwargs):
    """
    Scour section figure in engineering construction-drawing style.

    Extra keyword options:
      h_scale, v_scale: horizontal / vertical scale as feet per inch
          (e.g. 20 and 5), or "Auto" to pick the smallest standard scale
          that fits the section in the figure.
      font_scale: multiplier on every text size in the figure (1.0 = the
          standard drawing sizes; e.g. 1.5 makes all text 50% larger).
    The figure is drawn to true scale at its set size (Figure Width/Height),
    with the scales and vertical exaggeration noted under the title.
    """
    global _FONT_SCALE
    try:
        scale = float(kwargs.pop("font_scale", 1.0) or 1.0)
    except (TypeError, ValueError):
        scale = 1.0
    scale = min(max(scale, 0.5), 4.0)
    rc = dict(DRAWING_RC)
    for k in FONT_SIZE_KEYS:
        rc[k] = DRAWING_RC[k] * scale
    _FONT_SCALE = scale
    try:
        with plt.rc_context(rc):
            return _create_Mainfigure_impl(*args, **kwargs)
    finally:
        _FONT_SCALE = 1.0


def _create_Mainfigure_impl(main_dict, 
                      event,
                      all_pile_elements,
                      pier_data_dict,
                      pile_data,
                      wse_station, 
                      wse_elev,
                      ground_line,
                      bridge_low_chord,
                      bridge_high_chord,
                      contraction_data,
                      fig_width,
                      fig_height,
                      left_polygon_points, 
                      right_polygon_points, 
                      include_abutment_riprap,
                      riprap_rock_scale=1.0,
                      riprap_image_path=None,
                      abutment_data_dict=None,
                      left_face_sta=None,
                      right_face_sta=None,
                      show_riprap_callouts=True,
                      filter_label="Filter",
                      h_scale="Auto",
                      v_scale="Auto",
                      fillet_in=12.0,
                      close_footings=True,
                      draw_railing=False,
                      railing_height=3.5,
                      railing_post_spacing=8.0,
                      railing_rails=2,
                      show_riprap_dimensions=True,
                      wingwalls=None):
    fig, ax = plt.subplots()
    i=0
    ground_line_interpolated = main_dict["gl"]["ground_line"]
    

    #plot sloping abutments if they exist
    if left_polygon_points and right_polygon_points:
        # cut the riprap off at the channel-side face of each abutment wall
        if left_face_sta is None or right_face_sta is None:
            try:
                auto_left, auto_right = abutment_face_stations(
                    pier_data_dict, all_pile_elements["Bent ID"].tolist())
            except Exception:
                auto_left = auto_right = None
            left_face_sta = auto_left if left_face_sta is None else left_face_sta
            right_face_sta = auto_right if right_face_sta is None else right_face_sta
        # grid lines move to zorder 0.5 so they stay behind the plotted data;
        # the abutments (zorder 0.1-0.3) are drawn behind everything
        ax.set_axisbelow(True)
        draw_sloping_abutments(ax,
                               left_polygon_points,
                               right_polygon_points,
                               abutment_data_dict,
                               include_abutment_riprap,
                               riprap_rock_scale,
                               riprap_image_path,
                               left_face_sta,
                               right_face_sta,
                               show_riprap_callouts,
                               filter_label,
                               _bridge_opening(left_face_sta, right_face_sta, bridge_low_chord),
                               show_riprap_dimensions)

    #points at the Bent CL Sta for element labels using the bridge high coord elevation as the y
    for pile_id in all_pile_elements["Bent ID"].tolist():
       
        pier_data = pier_data_dict[pile_id]
        
        label_y = float(pier_data['High Chord Elev']) + (railing_height if draw_railing else 0.0)
        ax.annotate(str(pile_id).upper(), (pier_data['Bent CL Sta'], label_y),
                    xytext=(0, 4), textcoords='offset points',
                    ha='center', va='bottom', fontsize=_fs(7.5), fontweight='bold')
    
    cse_data = []
    i=0
    # abutment walls are filled when sloping abutments are drawn, so the
    # wall and footing cover the riprap instead of the riprap drawing over them
    filled_abutments = set()
    if left_polygon_points and right_polygon_points:
        try:
            filled_abutments = set(find_abutment_ids(
                pier_data_dict, all_pile_elements["Bent ID"].tolist()))
        except ValueError:
            filled_abutments = set()

    # wingwalls: drawn over the abutments; the abutment and deck behind a
    # wingwall are shown as dashed hidden lines (see hide_behind_wingwalls)
    ww_geom = {}
    if wingwalls:
        try:
            ww_geom = wingwall_geometry(pier_data_dict, all_pile_elements["Bent ID"].tolist(), wingwalls)
            draw_wingwalls(ax, pier_data_dict, None, wingwalls, geometry=ww_geom)
        except Exception:
            ww_geom = {}
    abut_ids = set()
    if ww_geom:
        try:
            abut_ids = set(find_abutment_ids(pier_data_dict, all_pile_elements["Bent ID"].tolist()))
        except ValueError:
            abut_ids = set()
    hidden_artists = []

    def _snap():
        return {id(a) for a in list(ax.lines) + list(ax.patches)}

    def _collect(before):
        hidden_artists.extend(a for a in list(ax.lines) + list(ax.patches) if id(a) not in before)

    for pier_id in all_pile_elements["Bent ID"].tolist():
        pier_plotting_data_left, pier_plotting_data_right,cse = calculate_pier_data(pier_data_dict, pier_id,cse_data)
        _before = _snap()
        
        # substructure cut in section: concrete pattern, heavy outline.
        # Abutments are opaque so they also cover the sloping-abutment riprap.
        wall_outline = list(pier_plotting_data_left) + list(pier_plotting_data_right)[::-1]
        if np.isfinite(np.asarray(wall_outline, dtype=float)).all():
            ax.add_patch(Polygon(wall_outline, closed=True, zorder=1.0, **CONCRETE))
        ax.plot(*zip(*pier_plotting_data_left), color='black', linewidth=LW_STRUCTURE)
        ax.plot(*zip(*pier_plotting_data_right), color='black', linewidth=LW_STRUCTURE)
        if close_footings:
            _close_footing_tops(ax, pier_data_dict[pier_id])
        if pier_id in abut_ids:
            _collect(_before)
        scour_data_array=main_dict[event]["scour_data"][pier_id]
        
        if pier_id:
            if i == 0:
                try:
                    line, = ax.plot(*zip(*scour_data_array), color='black', linewidth=LW_SCOUR, label='LOCAL SCOUR')
                    line.set_dashes([3, 2])
                except:
                    pass
                i=i+1
            else:
                try:
                    line, = ax.plot(*zip(*scour_data_array), color='black', linewidth=LW_SCOUR)
                    line.set_dashes([3, 2])
                except:
                    pass
                i=i+1

    #plot cse data as points
  
    
    scour_array_plot = main_dict[event]["total_scour"]
    contract_array_plot = main_dict[event]["contraction_scour"]
    ltd_array_plot = main_dict[event]["ltd"]
    event_txt = str(event).upper()

    # scour lines: monochrome linetypes (heavy dash = total scour)
    line1, = ax.plot(scour_array_plot[0][0], scour_array_plot[0][1], color='black',
                     linewidth=LW_SCOUR_TOTAL, label='TOTAL SCOUR')
    line1.set_dashes([9, 3])
    line2, = ax.plot(contract_array_plot[0][0], contract_array_plot[0][1], color='0.35',
                     linewidth=LW_SCOUR, label='CONTRACTION SCOUR')
    line2.set_dashes([9, 2, 2, 2])
    try:
        if contraction_data['LTD Depth'].values[0] != 0:
            line3, = ax.plot(ltd_array_plot[0][0], ltd_array_plot[0][1], color='0.5',
                             linewidth=LW_SCOUR, label='LONG-TERM DEGRADATION')
            line3.set_dashes([9, 2, 2, 2, 2, 2])
    except:
        pass

    # piles (below grade)
    try:
        for index, row in pile_data.iterrows():
            ax.plot([row['pile_sta_left_l'], row['pile_sta_left_h']], [row['pile_elev_left_l'], row['pile_elev_left_h']], color='black', linewidth=0.8)
            ax.plot([row['pile_sta_right_l'], row['pile_sta_right_h']], [row['pile_elev_right_l'], row['pile_elev_right_h']], color='black', linewidth=0.8)
    except:
        pass

    # water surface: thin line + standard water symbol (sized in points)
    ax.plot(wse_station, wse_elev, color='#1f4e9c', linewidth=LW_WATER, label='WATER SURFACE')
    try:
        wse = float(wse_elev.values[0])
        # place the symbol 1/3 of the way across the opening, measured from
        # the left abutment wall face to the right abutment wall face
        try:
            face_l, face_r = abutment_face_stations(
                pier_data_dict, all_pile_elements["Bent ID"].tolist())
            sx = face_l + (face_r - face_l) / 3.0
        except Exception:
            ws = pd.to_numeric(pd.Series(wse_station), errors='coerce').dropna()
            sx = float(ws.min() + (ws.max() - ws.min()) / 3.0)
        _water_symbol(ax, sx, wse, f"WSE {wse:.2f}")
    except Exception:
        pass

    try:
        ax.scatter([float(x[0]) for x in cse_data],[float(x[1]) for x in cse_data],
                   color='black', marker='o', s=6, zorder=3, label='CRITICAL SCOUR ELEV.')
    except:
        pass

    # superstructure cut in section: concrete pattern, heavy outline
    line1 = list(zip(bridge_low_chord['Bent CL Sta'],bridge_low_chord['Low Chord Elev']))
    line2 = list(zip(bridge_high_chord['Bent CL Sta'],bridge_high_chord['High Chord Elev']))
    polygon_points = line1 + line2[::-1]  # Reverse line2 to close the polygon
    _before = _snap()
    ax.add_patch(Polygon(polygon_points, closed=True, zorder=1.1, **CONCRETE))
    ax.add_patch(Polygon(polygon_points, closed=True, facecolor='none',
                         edgecolor='black', linewidth=LW_STRUCTURE, zorder=2.05))
    if ww_geom:
        _collect(_before)

    # generic bridge railing along the top of the deck
    if draw_railing and railing_height and railing_height > 0:
        try:
            _draw_railing(ax, bridge_high_chord, railing_height,
                          railing_post_spacing, railing_rails)
        except Exception:
            pass

    # existing ground
    gx = np.asarray(ground_line_interpolated[0][0], dtype=float)
    gy = np.asarray(ground_line_interpolated[0][1], dtype=float)
    ax.plot(gx, gy, color='black', linewidth=LW_GROUND, label='EXISTING GROUND')

    ax.axvline(x=0, color='0.5', linewidth=0.5, dashes=[12, 3, 3, 3], zorder=0.6)

    # ---- true-scale plot area -------------------------------------------
    fig.set_size_inches(fig_width, fig_height)
    mg = _margins()
    ax_w = max(fig_width - mg['left'] - mg['right'], 1.0)
    ax_h = max(fig_height - mg['top'] - mg['bottom'], 1.0)
    ax.set_position([mg['left'] / fig_width, mg['bottom'] / fig_height,
                     ax_w / fig_width, ax_h / fig_height])
    lim = ax.dataLim
    x0, x1, y0, y1 = lim.x0, lim.x1, lim.y0, lim.y1
    if not np.all(np.isfinite([x0, x1, y0, y1])) or x1 <= x0 or y1 <= y0:
        x0, x1 = np.nanmin(gx), np.nanmax(gx)
        y0, y1 = np.nanmin(gy), np.nanmax(gy)
    hs = _pick_scale((x1 - x0) * 1.04, ax_w, H_SCALES, h_scale)
    head_in = 0.25 + 0.15 * (max(_FONT_SCALE, 1.0) - 1.0)   # headroom above the deck for bent labels
    dim_y = getattr(ax, "_riprap_dim_bottom", None)
    foot_in = DIM_FOOT_IN + 0.35 * (max(_FONT_SCALE, 1.0) - 1.0) if dim_y is not None else 0.0
    vs = _pick_scale((y1 - y0) * 1.04, ax_h - head_in - foot_in, V_SCALES, v_scale)
    xc, yc = (x0 + x1) / 2.0, (y0 + y1) / 2.0 + (head_in - foot_in) * vs / 2.0
    ax.set_xlim(xc - ax_w * hs / 2.0, xc + ax_w * hs / 2.0)
    ax.set_ylim(yc - ax_h * vs / 2.0, yc + ax_h * vs / 2.0)

    # earth hatch under the existing ground (0.08 in deep on the sheet)
    band = 0.08 * vs
    ok = np.isfinite(gx) & np.isfinite(gy)
    ax.fill_between(gx[ok], gy[ok] - band, gy[ok], facecolor='none', edgecolor='0.4',
                    hatch='////', linewidth=0, zorder=0.7)

    # deck-to-abutment fillets (haunches)
    if fillet_in and fillet_in > 0:
        _before = _snap()
        try:
            _draw_abutment_fillets(ax, pier_data_dict, all_pile_elements["Bent ID"].tolist(),
                                   fillet_in / 12.0, hs, vs)
        except Exception:
            pass
        if ww_geom:
            _collect(_before)

    # abutment and deck behind the wingwalls -> dashed hidden lines
    if ww_geom:
        try:
            hide_behind_wingwalls(ax, ww_geom, hidden_artists)
        except Exception:
            pass

    # ---- grid, ticks, labels (drawing-sheet style) ----------------------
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
    ax.set_xlabel('STATION (FT)', fontsize=_fs(8))
    ax.set_ylabel('ELEVATION (FT, NAVD 88)', fontsize=_fs(8))

    leg = ax.legend(loc='lower left', fancybox=False, framealpha=1.0, edgecolor='black',
                    title='LEGEND', title_fontsize=_fs(7), fontsize=_fs(6.5), borderpad=0.6,
                    handlelength=4.0)
    leg.get_frame().set_linewidth(0.6)
    leg.set_zorder(5)

    # drawing title + scale block under the plot
    e_title = max(_FONT_SCALE, 1.0) - 1.0
    fig.text(0.5, (0.42 + 0.3 * e_title) / fig_height, f"SCOUR SECTION - {event_txt}", ha='center',
             va='bottom', fontsize=_fs(10), fontweight='bold')
    ve = hs / vs
    fig.text(0.5, (0.22 + 0.08 * e_title) / fig_height,
             f"HORIZ. SCALE {_fmt_scale(hs)}     VERT. SCALE {_fmt_scale(vs)}     "
             f"(VERTICAL EXAGGERATION {f'{ve:.1f}'.rstrip('0').rstrip('.')}:1)  -  TRUE SCALE WHEN PRINTED AT "
             f"{fig_width:g}\" x {fig_height:g}\"",
             ha='center', va='bottom', fontsize=_fs(6.5))
    return fig



def calc_scourCondition_stable(cs_condition_mc,interpolated_elev,contraction_data,recur):
    if cs_condition_mc == "LB":

        total_scour = interpolated_elev-contraction_data['CS Live Bed Main Channel - Depth'][recur]

        contraction_elevation_arr = interpolated_elev-contraction_data['CS Live Bed Main Channel - Depth'][recur]

    elif cs_condition_mc == "CW":

        contraction_elevation_arr = interpolated_elev-contraction_data['CS Clear Water Main Channel - Depth'][recur]

        total_scour = interpolated_elev-contraction_data['CS Clear Water Main Channel - Depth'][recur]

    return total_scour, contraction_elevation_arr

def calc_scourCondition_unstable(cs_condition_mc,contraction_data,recur):
    if cs_condition_mc == "LB":
        contract_scour_depth = contraction_data['Thawleg Elevation'].values[0] -contraction_data['CS Live Bed Main Channel - Depth'][recur]
                
    elif cs_condition_mc == "CW":
        contract_scour_depth = contraction_data['Thawleg Elevation'].values[0] -contraction_data['CS Clear Water Main Channel - Depth'][recur]

    return contract_scour_depth

def draw_scourCone_laterallyStable(pier_data, scour_data_df,ground_line, pier_scourCone_shift,scourCone_elev_shift,scour_data_array,recurrance_depth,recurrance_elevation):
    left = pier_data['Bent CL Sta'] - pier_scourCone_shift*(scour_data_df[recurrance_depth].values[0]) - pier_data['Pier Stem Bottom Width']
    right = pier_data['Bent CL Sta'] + pier_scourCone_shift*(scour_data_df[recurrance_depth].values[0]) + pier_data['Pier Stem Bottom Width']
    
    #center = pier_data['Bent CL Sta']
    left_station = ground_line.iloc[(ground_line['Offset Station']-left).abs().argsort()[:2]]
    right_station = ground_line.iloc[(ground_line['Offset Station']-right).abs().argsort()[:2]]
    
    # Append left, center, and right station-elevation pairs
    scour_data_array.append([pier_data['Bent CL Sta'] - pier_scourCone_shift*(scour_data_df[recurrance_depth].values[0]),
                                left_station['Elev'].values[1]+scourCone_elev_shift])
    
    scour_data_array.append([pier_data['Bent CL Sta']-pier_data['Footing Cap Width']/2-.2,
                              scour_data_df[recurrance_elevation].values[0]])         
    
    scour_data_array.append([pier_data['Bent CL Sta']+pier_data['Footing Cap Width']/2+.2, 
                             scour_data_df[recurrance_elevation].values[0]])          
                
    scour_data_array.append([pier_data['Bent CL Sta'] + pier_scourCone_shift*(scour_data_df[recurrance_depth].values[0]),
                                right_station['Elev'].values[1]+scourCone_elev_shift])
    return scour_data_array

def draw_scourCone_laterallyUnstable(pier_data, scour_data_df,ground_line, pier_scourCone_shift,scourCone_elev_shift,scour_data_array,recurrance_depth,recurrance_elevation):
    
    left = pier_data['Bent CL Sta'] - pier_scourCone_shift*(scour_data_df[recurrance_depth].values[0]) - pier_data['Pier Stem Bottom Width']
    
    left_station = ground_line.iloc[(ground_line['Offset Station']-left).abs().argsort()[:2]]
    
    scour_data_array.append([pier_data['Bent CL Sta'] - pier_scourCone_shift*(scour_data_df[recurrance_depth].values[0]),
                                left_station['Elev'].values[1]+scourCone_elev_shift])
    
    scour_data_array.append([pier_data['Bent CL Sta']-pier_data['Footing Cap Width']/2-.2, 
                             scour_data_df[recurrance_elevation].values[0]])    
         
    scour_data_array.append([pier_data['Bent CL Sta']+pier_data['Footing Cap Width']/2+.2, 
                             scour_data_df[recurrance_elevation].values[0]])   
                       
    scour_data_array.append([pier_data['Bent CL Sta'] + pier_scourCone_shift*(scour_data_df[recurrance_depth].values[0]),
                                left_station['Elev'].values[1]+scourCone_elev_shift])
    
    return scour_data_array
    

def calculate_scour_data(pier_data_dict,pier_id, scour_data_df,ground_line, recur,pier_scourCone_shift,scourCone_elev_shift,lateral_stability):
    """
    Calculates the scour data for a given pier based on its ID and the year.
    Args:
        pier_data_dict (dict): Dictionary containing pier data.
        pier_id (str): ID of the pier.
        scour_data_df (DataFrame): DataFrame containing scour data.
        ground_line (DataFrame): DataFrame containing ground line data.
        year (list): List containing recurrence interval data for the year.
    Returns:
        list: List containing the calculated scour data for the pier.
    """
    #try:
    
    scour_data_array = []
    pier_data = pier_data_dict[pier_id]
    scour_data_df = scour_data_df[scour_data_df['Bent ID'] == pier_id]
    if scour_data_df.empty:
        pass
    else:
        if recur == 0:
            if lateral_stability == "Yes":
                recurrance_depth = "Scour Depth 100yr"
                recurrance_elevation = "Scour Elevation 100yr"

                scour_data_array=draw_scourCone_laterallyStable(pier_data, scour_data_df,ground_line,pier_scourCone_shift,scourCone_elev_shift,scour_data_array,recurrance_depth,recurrance_elevation)
            
                return scour_data_array
            elif lateral_stability == "No":
                recurrance_depth = "Scour Depth 100yr"
                recurrance_elevation = "Scour Elevation 100yr"

                scour_data_array=draw_scourCone_laterallyUnstable(pier_data, scour_data_df,ground_line,pier_scourCone_shift,scourCone_elev_shift,scour_data_array,recurrance_depth,recurrance_elevation)
                return scour_data_array
        if recur == 1:
            if lateral_stability == "Yes":
                recurrance_depth = "Scour Depth 500yr"
                recurrance_elevation = "Scour Elevation 500yr"
                scour_data_array=draw_scourCone_laterallyStable(pier_data, scour_data_df,ground_line,pier_scourCone_shift,scourCone_elev_shift,scour_data_array,recurrance_depth,recurrance_elevation)

                return scour_data_array
            
            elif lateral_stability == "No":

                recurrance_depth = "Scour Depth 500yr"
                recurrance_elevation = "Scour Elevation 500yr"

                scour_data_array=draw_scourCone_laterallyUnstable(pier_data, scour_data_df,ground_line, pier_scourCone_shift,scourCone_elev_shift,scour_data_array,recurrance_depth,recurrance_elevation)
            
                return scour_data_array
        
            
def adjust_scourCone(contraction_station,total_scour_plot,scour_data_copy,left_tieIn_shift,right_tieIn_shift):
    scour_array_plot = np.array([contraction_station,total_scour_plot])
    for station in scour_data_copy:
        contraction_station_df = pd.DataFrame(contraction_station, columns=['Offset Station'])
        left = min(contraction_station_df['Offset Station'], key=lambda x: abs(x - station[0][0]))
        right = min(contraction_station_df['Offset Station'], key=lambda x: abs(x - station[3][0]))
        left_index = contraction_station_df['Offset Station'][contraction_station_df['Offset Station'] == left].index.tolist()
        right_index = contraction_station_df['Offset Station'][contraction_station_df['Offset Station'] == right].index.tolist()
        scour_array_plot[0][left_index[0]+left_tieIn_shift:right_index[0]+right_tieIn_shift] = np.nan
        scour_array_plot[1][left_index[0]+left_tieIn_shift:right_index[0]+right_tieIn_shift] = np.nan
        
    return scour_array_plot
def parse_slope(slope):
    """
    Parse an H:V slope such as "2:1", "2.5:1", "2H:1V" or 2 (= 2:1).
    "0", "0:1", "flat" or "none" mean no slope: the riprap is drawn as a
    flat blanket between the abutments (returns (0, 1)).
    Returns (H, V) as floats.
    """
    if isinstance(slope, str) and slope.strip().lower() in ("flat", "none", "no slope", "0", "0:1", "0h:1v"):
        return 0.0, 1.0
    if isinstance(slope, (int, float)):
        h, v = float(slope), 1.0
    else:
        txt = str(slope).upper().replace("H", "").replace("V", "").replace(" ", "")
        parts = txt.split(":")
        if len(parts) == 1:
            h, v = float(parts[0]), 1.0
        elif len(parts) == 2:
            h, v = float(parts[0]), float(parts[1])
        else:
            raise ValueError(f"Slope '{slope}' must be in H:V form, e.g. 2:1")
    if h == 0 and v > 0:
        return 0.0, 1.0                      # flat (no slope)
    if h < 0 or v <= 0:
        raise ValueError("Slope H must be zero or greater and V greater than zero.")
    return h, v


def _offset_bend(p_top, p_bend, p_end, thickness, run_per_rise, direction):
    """
    Offset a slope + horizontal-apron surface downward by `thickness`.

    p_top -> p_bend is the sloping face, p_bend -> p_end is the horizontal
    apron. Thickness is measured perpendicular to the slope on the sloping
    face and vertically on the apron (HEC-23 convention).
    The top end is capped level at the elevation of p_top.
    Returns (q_top, q_bend, q_end), the matching points on the lower surface.
    """
    m = run_per_rise
    s = 1.0 / m                       # rise per unit run
    k = np.sqrt(1.0 + s * s)          # vertical offset per unit normal thickness
    # Flat cap at the top of the bank: the lower slope line is followed up
    # to the top elevation, so the layer ends level with the top of slope.
    q_top = (p_top[0] - direction * m * thickness * k, p_top[1])
    # lower slope line meets the bottom of the apron
    q_bend_y = p_bend[1] - thickness
    q_bend_x = p_bend[0] + direction * m * (thickness - thickness * k)
    q_end = (p_end[0], p_end[1] - thickness)
    return q_top, (q_bend_x, q_bend_y), q_end


def _abutment_side(top_sta, top_elev, toe_elev, h, v, rr_depth, apron_length,
                   filter_thickness, direction, d50=None):
    """Geometry for one sloping abutment. direction=+1 left, -1 right.
    h == 0 draws a flat riprap blanket (no slope) at top_elev."""
    if h == 0:
        return _flat_side(top_sta, top_elev, h, v, rr_depth, apron_length,
                          filter_thickness, direction, d50)
    if top_elev <= toe_elev:
        raise ValueError("Top of slope elevation must be above the toe elevation.")
    m = h / v                                   # horizontal run per unit rise
    rise = top_elev - toe_elev
    toe_sta = top_sta + direction * m * rise
    apron_end_sta = toe_sta + direction * apron_length

    a = (top_sta, top_elev)                     # top of riprap at top of slope
    b = (toe_sta, toe_elev)                     # toe of slope / top of apron
    c = (apron_end_sta, toe_elev)               # end of apron (top)
    f, e, d = _offset_bend(a, b, c, rr_depth, m, direction)
    riprap = [a, b, c, d, e, f]

    filt = None
    if filter_thickness and filter_thickness > 0:
        f2, e2, d2 = _offset_bend(f, e, d, filter_thickness, m, direction)
        filt = [f, e, d, d2, e2, f2]

    # slope label triangle: placed above the face, ~40% down the slope
    k = 0.15 * rise
    p0 = (top_sta + direction * m * 0.30 * rise, top_elev - 0.30 * rise)
    p1 = (p0[0] + direction * m * k, p0[1])
    p2 = (p1[0], p1[1] - k)

    return {
        "riprap": riprap,
        "filter": filt,
        "top": a,
        "toe": b,
        "apron_end": c,
        "slope_triangle": [p0, p1, p2],
        "slope_h": h,
        "slope_v": v,
        "rr_depth": rr_depth,
        "apron_length": apron_length,
        "filter_thickness": filter_thickness,
        "direction": direction,
        "d50": float(d50) if d50 else rr_depth / 2.0,
        "bottom_riprap": d,                    # apron end, bottom of riprap
        "bottom_filter": filt[3] if filt else None,   # apron end, bottom of filter
    }


def _flat_side(top_sta, top_elev, h, v, rr_depth, apron_length,
               filter_thickness, direction, d50=None):
    """
    Flat (0-slope) riprap blanket for one side: top of riprap at top_elev,
    rr_depth thick, extending apron_length from top_sta toward the channel.
    The "toe" is at the wall face, so the whole blanket is the apron.
    """
    a = (float(top_sta), float(top_elev))
    end = a[0] + direction * float(apron_length)
    c = (end, a[1])
    dpt = (end, a[1] - rr_depth)
    f = (a[0], a[1] - rr_depth)
    filt = None
    if filter_thickness and filter_thickness > 0:
        filt = [f, dpt, (end, dpt[1] - filter_thickness), (a[0], f[1] - filter_thickness)]
    return {
        "riprap": [a, c, dpt, f],
        "filter": filt,
        "top": a,
        "toe": a,
        "apron_end": c,
        "slope_triangle": None,
        "slope_h": 0.0,
        "slope_v": 1.0,
        "flat": True,
        "rr_depth": rr_depth,
        "apron_length": float(apron_length),
        "filter_thickness": filter_thickness,
        "direction": direction,
        "d50": float(d50) if d50 else rr_depth / 2.0,
        "bottom_riprap": dpt,
        "bottom_filter": filt[2] if filt else None,
    }


def draw_abutments(top_sta_left, top_sta_right,
                   top_elev_left, top_elev_right,
                   toe_elev_left, toe_elev_right,
                   slope="2:1",
                   rr_depth=3.0,
                   apron_length=10.0,
                   filter_thickness=0.5,
                   d50=None):
    """
    Build sloping-abutment riprap geometry (HEC-23 style).

    top_sta_*:  station of the top of the abutment slope (at the bridge end)
    top_elev_*: elevation of the top of the slope
    toe_elev_*: elevation of the toe of the slope / top of the buried apron
    slope:      H:V slope of the abutment face, e.g. "2:1". Use "0" (or
                "flat") for no slope: a flat riprap blanket at the top
                elevation spanning between the abutments.
    rr_depth:   riprap thickness (ft), normal to the slope and on the apron
    apron_length: horizontal length (ft) of the apron from the toe toward
                the channel
    filter_thickness: filter layer under the riprap (ft); 0 for none
    d50:        median rock size (ft). Defaults to rr_depth / 2 (HEC-23
                thickness = 2 x D50). Sets the drawn rock size and label.

    The toe station is computed from the slope, so the face is always at
    the requested H:V. Returns (left_polygon_points, right_polygon_points,
    abutment_data_dict).
    """
    h, v = parse_slope(slope)
    if rr_depth <= 0:
        raise ValueError("Riprap depth must be greater than zero.")
    if apron_length < 0:
        raise ValueError("Apron length cannot be negative.")
    if d50 is not None and d50 <= 0:
        raise ValueError("Riprap D50 must be greater than zero.")

    if h == 0:
        # no slope: one straight riprap blanket between the abutments. Each
        # side runs to mid-span so the two halves join (drawn and dimensioned
        # as one combined element). Toe elevation and apron length are not used.
        half = (float(top_sta_right) - float(top_sta_left)) / 2.0
        if half <= 0:
            raise ValueError("Right top of riprap station must be greater than the left.")
        apron_length = half
    abutment_data_dict = {
        "left": _abutment_side(top_sta_left, top_elev_left, toe_elev_left, h, v,
                               rr_depth, apron_length, filter_thickness, +1, d50),
        "right": _abutment_side(top_sta_right, top_elev_right, toe_elev_right, h, v,
                                rr_depth, apron_length, filter_thickness, -1, d50),
    }
    left_polygon_points = abutment_data_dict["left"]["riprap"]
    right_polygon_points = abutment_data_dict["right"]["riprap"]
    return left_polygon_points, right_polygon_points, abutment_data_dict


def clip_polygon_at_station(points, station, keep="right"):
    """
    Clip a polygon with a vertical line x = station (Sutherland-Hodgman).

    keep="right" keeps the part with x >= station, keep="left" keeps x <= station.
    Returns the clipped vertex list (empty if nothing remains).
    """
    if points is None or station is None:
        return points
    sign = 1.0 if keep == "right" else -1.0
    inside = lambda pt: sign * (pt[0] - station) >= 0
    out = []
    pts = [tuple(map(float, p)) for p in points]
    for i, cur in enumerate(pts):
        prev = pts[i - 1]
        if inside(cur):
            if not inside(prev):
                t = (station - prev[0]) / (cur[0] - prev[0])
                out.append((station, prev[1] + t * (cur[1] - prev[1])))
            out.append(cur)
        elif inside(prev):
            t = (station - prev[0]) / (cur[0] - prev[0])
            out.append((station, prev[1] + t * (cur[1] - prev[1])))
    return out


def _bridge_opening(left_face_sta, right_face_sta, bridge_low_chord):
    """Data box between the abutment wall faces and below the low chord."""
    try:
        low_chord = float(pd.to_numeric(bridge_low_chord['Low Chord Elev'], errors='coerce').min())
    except Exception:
        low_chord = None
    if low_chord is not None and not np.isfinite(low_chord):
        low_chord = None
    return (left_face_sta, right_face_sta, None, low_chord)


def find_abutment_ids(pier_data_dict, bent_ids):
    """
    Return (left_abutment_id, right_abutment_id): the bents with the lowest
    and highest 'Bent CL Sta'. Raises ValueError if fewer than two are found.
    """
    found = []
    for bid in bent_ids:
        if bid is None or (isinstance(bid, float) and np.isnan(bid)):
            continue
        try:
            cl = float(pier_data_dict[bid]['Bent CL Sta'])
        except (KeyError, TypeError, ValueError):
            continue
        if not np.isnan(cl):
            found.append((cl, bid))
    if len(found) < 2:
        raise ValueError("Could not find two abutments in the structure data.")
    found.sort(key=lambda t: t[0])
    return found[0][1], found[-1][1]


ABUTMENT_WALL_FILL = "white"     # fill colour for abutment walls / footings


def abutment_face_stations(pier_data_dict, bent_ids):
    """
    Channel-side face stations of the left and right abutment walls.

    pier_data_dict: structure data keyed by Bent ID (dict or DataFrame)
    bent_ids:       Bent IDs to consider (e.g. all_pile_elements['Bent ID'])
    The left abutment is the bent with the lowest station and the right
    abutment the bent with the highest station, so row order does not matter.
    Returns (left_face_sta, right_face_sta): left = CL + half stem width,
    right = CL - half stem width. The riprap is cut off at these stations.
    """
    def _num(v):
        try:
            v = float(v)
            return 0.0 if np.isnan(v) else v
        except (TypeError, ValueError):
            return 0.0

    walls = []
    for bid in bent_ids:
        if bid is None or (isinstance(bid, float) and np.isnan(bid)):
            continue
        try:
            pd_ = pier_data_dict[bid]
            cl = float(pd_['Bent CL Sta'])
        except (KeyError, TypeError, ValueError):
            continue
        if np.isnan(cl):
            continue
        half = max(_num(pd_['Pier Stem Top Width']), _num(pd_['Pier Stem Bottom Width'])) / 2.0
        walls.append((cl, half))
    if len(walls) < 2:
        raise ValueError("Could not find two abutments in the structure data.")
    walls.sort()
    (l_cl, l_half), (r_cl, r_half) = walls[0], walls[-1]
    return l_cl + l_half, r_cl - r_half


def draw_sloping_abutments(ax, left_polygon_points, right_polygon_points,
                           abutment_data_dict=None, include_riprap=True,
                           rock_scale=1.0, image_path=None,
                           left_face_sta=None, right_face_sta=None,
                           show_callouts=True, filter_label="Filter",
                           label_region=None, show_dimensions=True):
    """
    Render sloping abutments in the style of the HEC-23 abutment riprap
    detail: riprap layer on the slope and buried apron (tiled rock texture,
    rock D50 = half the riprap thickness), filter layer underneath, and an
    H:V slope label.

    left_face_sta / right_face_sta: optional channel-side faces of the
    abutment walls. The riprap and filter are cut off vertically at these
    stations so the slope ends against the abutment.
    show_callouts: add elevation call-outs (top of riprap, top of apron,
    bottom of riprap, bottom of filter) plus rock size and filter labels to
    the abutments, split between the left and right so they do not stack up
    (see CALLOUTS_LEFT / CALLOUTS_RIGHT).
    filter_label: description used in the filter call-out.
    label_region: (x0, x1, y0, y1) data-coordinate box the call-out labels
    must stay inside, e.g. the bridge opening. None entries = axes edge.
    Defaults to between the abutment wall faces.
    """
    sides = []
    if abutment_data_dict and "riprap" in abutment_data_dict.get("left", {}):
        sides = [abutment_data_dict["left"], abutment_data_dict["right"]]
    else:  # geometry supplied without the data dict
        sides = [{"riprap": left_polygon_points}, {"riprap": right_polygon_points}]

    texture = load_image(image_path) if include_riprap else None
    faces = [(left_face_sta, "right"), (right_face_sta, "left")]
    callout_anns = []
    drawn_sides = []
    # visible end of each apron: when the aprons meet or overlap, each side's
    # call-outs point only at its own half of the combined apron
    try:
        ls = next(sd for sd in sides if sd.get("direction") == 1 and "apron_end" in sd)
        rs = next(sd for sd in sides if sd.get("direction") == -1 and "apron_end" in sd)
        if ls["apron_end"][0] >= rs["apron_end"][0]:
            mid = 0.5 * (ls["toe"][0] + rs["toe"][0])
            sides = [dict(sd, apron_vis_end=mid, aprons_joined=True) if "apron_end" in sd else sd
                     for sd in sides]
    except StopIteration:
        pass
    for side, (face_sta, keep) in zip(sides, faces):
        side = dict(side)
        if "top" in side:
            side["visible_top"] = side["top"]
        if face_sta is not None:
            side["riprap"] = clip_polygon_at_station(side["riprap"], face_sta, keep)
            if side.get("filter"):
                side["filter"] = clip_polygon_at_station(side["filter"], face_sta, keep) or None
            if len(side["riprap"]) < 3:
                continue
            # keep the slope label on the visible part of the face
            if "toe" in side and side.get("slope_h", 0) > 0:
                m = side["slope_h"] / side["slope_v"]
                d = side["direction"]
                top_x, top_y = side["top"]
                start_x = top_x if d * (top_x - face_sta) >= 0 else face_sta
                start_y = top_y - d * (start_x - top_x) / m
                side["visible_top"] = (start_x, start_y)
                rise = start_y - side["toe"][1]
                if rise > 0:
                    # mid-slope, clear of the abutment footing
                    k = 0.2 * rise
                    p0 = (start_x + d * m * 0.55 * rise, start_y - 0.55 * rise)
                    p1 = (p0[0] + d * m * k, p0[1])
                    side["slope_triangle"] = [p0, p1, (p1[0], p1[1] - k)]
                else:
                    side["slope_triangle"] = None
        # Outlines are drawn edge by edge so the top and the end of the apron
        # can be left open (no border there).
        skip = _apron_open_edges(side)
        # filter layer
        if side.get("filter"):
            # cross-hatched so the filter reads differently from the stippled
            # concrete; hatch colour comes from edgecolor (border drawn separately)
            ax.add_patch(Polygon(side["filter"], closed=True, zorder=ABUTMENT_ZORDER["filter"],
                                 **FILTER_FILL))
            _draw_open_outline(ax, side["filter"], skip, 0.6, ABUTMENT_ZORDER["filter"] + 0.01)
        # riprap layer (fill without border, then the border edges)
        if include_riprap:
            draw_riprap(ax, side["riprap"], texture,
                        rock_px_func=_rock_px_func(side, rock_scale), linewidth=0)
        else:
            ax.add_patch(Polygon(side["riprap"], closed=True, facecolor="none",
                                 edgecolor="none", linewidth=0, zorder=ABUTMENT_ZORDER["riprap"]))
        _draw_open_outline(ax, side["riprap"], skip, 1.0, ABUTMENT_ZORDER["riprap"] + 0.01)
        drawn_sides.append(side)
        # H:V slope label
        tri = side.get("slope_triangle")
        if tri:
            p0, p1, p2 = tri
            ax.plot([p0[0], p1[0], p2[0]], [p0[1], p1[1], p2[1]],
                    color="black", linewidth=0.8, zorder=ABUTMENT_ZORDER["label"])
            ax.annotate(f"{side['slope_h']:g}H", ((p0[0] + p1[0]) / 2, p0[1]),
                        xytext=(0, 2), textcoords="offset points",
                        ha="center", va="bottom", fontsize=_fs(8), zorder=ABUTMENT_ZORDER["label"])
            ax.annotate(f"{side['slope_v']:g}V", (p1[0], (p1[1] + p2[1]) / 2),
                        xytext=(3 * side["direction"], 0), textcoords="offset points",
                        ha="left" if side["direction"] > 0 else "right",
                        va="center", fontsize=_fs(8), zorder=ABUTMENT_ZORDER["label"])
        # elevation / material call-outs, split between the two abutments
        if show_callouts and "toe" in side:
            keys = CALLOUTS_LEFT if side.get("direction") == 1 else CALLOUTS_RIGHT
            callout_anns += _draw_riprap_callouts(ax, side, filter_label, keys)

    # horizontal length dimensions under the riprap
    if show_dimensions:
        try:
            _draw_riprap_dimensions(ax, drawn_sides)
        except Exception:
            pass

    # one placer for both abutments so labels from either side avoid each other
    if callout_anns:
        region = label_region
        if region is None and left_face_sta is not None and right_face_sta is not None:
            region = (left_face_sta, right_face_sta, None, None)
        ax.add_artist(CalloutPlacer(ax, callout_anns, region,
                                    above_polys=[sd["riprap"] for sd in drawn_sides]))


CALLOUT_STYLE = dict(
    fontsize=6.5,
    textcoords="offset points",
    va="center",
    zorder=4,
    arrowprops=dict(arrowstyle="-|>", mutation_scale=6, linewidth=0.6,
                    color="black", shrinkA=0, shrinkB=0),
    bbox=dict(boxstyle="square,pad=0.15", facecolor="white",
              edgecolor="none", alpha=0.85),
)


def _callout(ax, xy, text, dx, dy, ha, anchor=None):
    """
    Leader-line call-out pointing at xy.

    The text sits (dx, dy) points from `anchor` (data coords; defaults to
    xy). Using one anchor for a group keeps the labels evenly stacked at any
    plot scale or vertical exaggeration.
    """
    from matplotlib.text import OffsetFrom
    ref = xy if anchor is None else anchor
    style = dict(CALLOUT_STYLE)
    style["fontsize"] = _fs(CALLOUT_STYLE["fontsize"])
    style["textcoords"] = OffsetFrom(ax.transData, ref, unit="points")
    ax.annotate(text, xy, xytext=(dx, dy), ha=ha, **style)


def _fmt_d50(d50_ft):
    """D50 label in inches (ft if 2 ft or larger)."""
    inches = d50_ft * 12.0
    return f"{inches:.0f} in" if inches < 24 else f"{d50_ft:.2f} ft"


class CalloutPlacer(matplotlib.artist.Artist):
    """
    Places leader call-outs one at a time in open space inside the bridge
    opening, keeping each leader as short as possible.

    At every draw, each label is tried at a grid of positions inside
    `region` (data coords: x0, x1, y0, y1; None = axes edge). The chosen
    spot minimises
        leader length  +  heavy penalty for covering any plot element
                       +  penalty for crossing an earlier leader or label.
    Labels are placed independently (not as a group), and each placed label
    becomes an obstacle for the next. Because placement runs at draw time it
    adapts to the final figure size, axis limits and dpi.
    """

    OVERLAP_WEIGHT = 1.0       # multiplier on the occupancy raster below
    LINE_HIT = 4.0             # per 3 px of line under a label (text masks thin lines)
    AREA_HIT = 5.0             # per px^2 of a filled shape / text / legend covered
    CROSS_PENALTY = 1e6        # leader crossing a leader / label: effectively forbidden
    NEAR_PENALTY = 2e3         # leader running within LEADER_GAP_PT of another leader
    LEADER_GAP_PT = 5.0
    MIN_LEADER_PT = 6.0        # shortest leader allowed, in points

    def __init__(self, ax, annotations, region=None, side=+1, above_polys=None):
        super().__init__()
        self.axes = ax
        self.figure = ax.figure
        self._anns = annotations
        self._region = region
        self._side = side
        # labels must sit above these shapes (data-coordinate polygons)
        self._above = [np.asarray(pg, float) for pg in (above_polys or []) if len(pg) >= 3]
        self.set_zorder(CALLOUT_STYLE["zorder"] - 0.05)

    # -- obstacles: occupancy raster of everything else in the axes ------
    def _occupancy(self, renderer, ab, cs, nx, ny):
        ax = self.axes
        own = set(map(id, self._anns))
        occ = np.zeros((ny, nx))
        gx = ab.x0 + (np.arange(nx) + 0.5) * cs
        gy = ab.y0 + (np.arange(ny) + 0.5) * cs

        def add_points(xy, w=None, step=3.0):
            w = self.LINE_HIT if w is None else w
            xy = np.asarray(xy, float)
            xy = xy[np.isfinite(xy).all(axis=1)]
            if len(xy) == 0:
                return
            segs = [xy[:1]]
            for p0, p1 in zip(xy[:-1], xy[1:]):
                n = int(np.hypot(*(p1 - p0)) // step) + 1
                segs.append(p0 + (p1 - p0) * np.linspace(0, 1, n + 1)[1:, None])
            pts = np.vstack(segs)
            ix = ((pts[:, 0] - ab.x0) / cs).astype(int)
            iy = ((pts[:, 1] - ab.y0) / cs).astype(int)
            ok = (ix >= 0) & (ix < nx) & (iy >= 0) & (iy < ny)
            np.add.at(occ, (iy[ok], ix[ok]), w)

        def add_rect(rb, w=1.0):
            if not np.all(np.isfinite([rb.x0, rb.x1, rb.y0, rb.y1])):
                return
            i0 = int(np.clip((rb.x0 - ab.x0) / cs, 0, nx)); i1 = int(np.clip(np.ceil((rb.x1 - ab.x0) / cs), 0, nx))
            j0 = int(np.clip((rb.y0 - ab.y0) / cs, 0, ny)); j1 = int(np.clip(np.ceil((rb.y1 - ab.y0) / cs), 0, ny))
            occ[j0:j1, i0:i1] += w * self.AREA_HIT * cs * cs

        for ln in ax.lines:
            if ln.get_visible():
                add_points(ln.get_transform().transform(np.asarray(ln.get_xydata(), float)))
        for coll in ax.collections:
            tr = coll.get_transform()
            for path in coll.get_paths():
                add_points(tr.transform(path.vertices))
        # filled shapes: mark the cells actually inside the shape
        for patch in ax.patches:
            if not patch.get_visible():
                continue
            try:
                path = patch.get_transform().transform_path(patch.get_path())
                verts = path.vertices[np.isfinite(path.vertices).all(axis=1)]
                if len(verts) < 2:
                    continue
                add_points(verts)                       # outline
                if not patch.get_fill() and patch.get_facecolor()[3] == 0:
                    continue
                x0, y0 = verts.min(axis=0); x1, y1 = verts.max(axis=0)
                i0 = int(np.clip((x0 - ab.x0) / cs, 0, nx)); i1 = int(np.clip(np.ceil((x1 - ab.x0) / cs), 0, nx))
                j0 = int(np.clip((y0 - ab.y0) / cs, 0, ny)); j1 = int(np.clip(np.ceil((y1 - ab.y0) / cs), 0, ny))
                if i1 <= i0 or j1 <= j0:
                    continue
                XX, YY = np.meshgrid(gx[i0:i1], gy[j0:j1])
                inside = path.contains_points(np.column_stack([XX.ravel(), YY.ravel()]))
                occ[j0:j1, i0:i1] += inside.reshape(XX.shape) * self.AREA_HIT * cs * cs
            except Exception:
                continue
        # riprap / texture images: covered by their outline patches above
        for txt in ax.texts:
            if id(txt) not in own and txt.get_visible() and txt.get_text():
                try:
                    add_rect(matplotlib.text.Text.get_window_extent(txt, renderer))
                except Exception:
                    pass
        leg = ax.get_legend()
        if leg is not None:
            add_rect(leg.get_window_extent(renderer))
        return occ

    def draw(self, renderer):
        if not self._anns:
            return
        try:
            self._place(renderer)
        except Exception:
            self._fallback()

    def _fallback(self):
        """Simple placement used only if the optimiser fails."""
        dpi = self.figure.dpi
        for i, ann in enumerate(self._anns):
            try:
                tx, ty = self.axes.transData.transform(ann.xy)
                ann.set_ha("left")
                ann.xyann = (tx + 20 * dpi / 72.0, ty + (12 + 11 * i) * dpi / 72.0)
            except Exception:
                ann.set_visible(False)

    def _place(self, renderer):
        ax = self.axes
        dpi = self.figure.dpi
        pt = dpi / 72.0
        pad = 2.0 * pt
        ab = ax.bbox

        # allowed region (bridge opening) in display pixels
        rx0, rx1, ry0, ry1 = ab.x0, ab.x1, ab.y0, ab.y1
        if self._region is not None:
            x0, x1, y0, y1 = self._region
            if x0 is not None and np.isfinite(x0):
                rx0 = max(rx0, ax.transData.transform((x0, 0))[0])
            if x1 is not None and np.isfinite(x1):
                rx1 = min(rx1, ax.transData.transform((x1, 0))[0])
            if y0 is not None and np.isfinite(y0):
                ry0 = max(ry0, ax.transData.transform((0, y0))[1])
            if y1 is not None and np.isfinite(y1):
                ry1 = min(ry1, ax.transData.transform((0, y1))[1])
        if rx1 - rx0 < 20 or ry1 - ry0 < 10:
            rx0, rx1, ry0, ry1 = ab.x0, ab.x1, ab.y0, ab.y1

        cs = 2.0
        nx = int(np.ceil(ab.width / cs)) + 1
        ny = int(np.ceil(ab.height / cs)) + 1
        occ = self._occupancy(renderer, ab, cs, nx, ny)
        label_occ = np.zeros_like(occ)          # placed labels only

        # "Above the riprap" rule: forbid every cell at or below the top
        # surface of the riprap. Beyond the riprap's stations the limit is
        # the lowest riprap top (top of apron), so no label sits beside or
        # under the riprap anywhere in the opening.
        forbid = np.zeros_like(occ)
        if self._above:
            gx = ab.x0 + (np.arange(nx) + 0.5) * cs
            env = np.full(nx, -np.inf)
            for pg in self._above:
                pd_ = ax.transData.transform(pg)
                pd_ = pd_[np.isfinite(pd_).all(axis=1)]
                for (xa, ya), (xb, yb) in zip(pd_, np.roll(pd_, -1, axis=0)):
                    lo, hi = min(xa, xb), max(xa, xb)
                    m = (gx >= lo) & (gx <= hi)
                    if not m.any():
                        continue
                    if hi - lo < 1e-9:
                        yv = np.full(m.sum(), max(ya, yb))
                    else:
                        yv = ya + (gx[m] - xa) * (yb - ya) / (xb - xa)
                    env[m] = np.maximum(env[m], yv)
            covered = np.isfinite(env)
            if covered.any():
                env[~covered] = env[covered].min()
                clear = 3.0 * pt                       # small gap above the riprap
                rows = np.clip(np.ceil((env + clear - ab.y0) / cs).astype(int), 0, ny)
                jj = np.arange(ny)[:, None]
                forbid = (jj < rows[None, :]).astype(float)
        forbid_sat = None

        def sat_of(a):
            t = np.zeros((a.shape[0] + 1, a.shape[1] + 1))
            t[1:, 1:] = a.cumsum(0).cumsum(1)
            return t

        def box_sum(t, x0, x1, y0, y1):
            i0 = np.clip(((x0 - ab.x0) / cs).astype(int), 0, nx)
            i1 = np.clip(np.ceil((x1 - ab.x0) / cs).astype(int), 0, nx)
            j0 = np.clip(((y0 - ab.y0) / cs).astype(int), 0, ny)
            j1 = np.clip(np.ceil((y1 - ab.y0) / cs).astype(int), 0, ny)
            return t[j1, i1] - t[j0, i1] - t[j1, i0] + t[j0, i0]

        def cross(a0, a1, b0, b1):
            """Vectorised proper-intersection test of segments a and b."""
            def orient(p, q, r):
                return np.sign((q[..., 0] - p[..., 0]) * (r[..., 1] - p[..., 1])
                               - (q[..., 1] - p[..., 1]) * (r[..., 0] - p[..., 0]))
            return ((orient(a0, a1, b0) * orient(a0, a1, b1) < 0) &
                    (orient(b0, b1, a0) * orient(b0, b1, a1) < 0))

        step = max(3.0, 3.0 * pt)
        min_lead = self.MIN_LEADER_PT * pt
        search_r = 160.0 * pt                    # search near the target first

        anns = self._anns
        n_lab = len(anns)
        targets = [np.array(ax.transData.transform(a.xy), float) for a in anns]
        sizes = []
        for a in anns:
            bb = matplotlib.text.Text.get_window_extent(a, renderer)
            sizes.append((bb.width + 2 * pad, bb.height + 2 * pad))
        base_sat = sat_of(occ)
        forbid_sat = sat_of(forbid)

        def cells(x0, x1, y0, y1):
            return (int(np.clip((x0 - ab.x0) / cs, 0, nx)), int(np.clip(np.ceil((x1 - ab.x0) / cs), 0, nx)),
                    int(np.clip((y0 - ab.y0) / cs, 0, ny)), int(np.clip(np.ceil((y1 - ab.y0) / cs), 0, ny)))

        gap_px = self.LEADER_GAP_PT * pt

        def seg_hits_box(p0, p1, bx0, bx1, by0, by1):
            """Vectorised: does segment p0->p1 pass through the box? (Liang-Barsky)"""
            p0 = np.asarray(p0, float); p1 = np.asarray(p1, float)
            dx = p1[..., 0] - p0[..., 0]; dy = p1[..., 1] - p0[..., 1]
            t0 = np.zeros(np.broadcast(dx, bx0).shape); t1 = np.ones_like(t0)
            ok = np.ones_like(t0, dtype=bool)
            for pp, qq in ((-dx, p0[..., 0] - bx0), (dx, bx1 - p0[..., 0]),
                           (-dy, p0[..., 1] - by0), (dy, by1 - p0[..., 1])):
                pp = np.broadcast_to(pp, t0.shape); qq = np.broadcast_to(qq, t0.shape)
                par = np.abs(pp) < 1e-12
                ok &= ~(par & (qq < 0))
                with np.errstate(divide='ignore', invalid='ignore'):
                    r = np.where(par, 0.0, qq / np.where(par, 1.0, pp))
                t0 = np.where(~par & (pp < 0), np.maximum(t0, r), t0)
                t1 = np.where(~par & (pp > 0), np.minimum(t1, r), t1)
            return ok & (t0 < t1 - 1e-9)

        def pt_seg_dist(pts, b0, b1):
            """Distance from each point to segment b0->b1."""
            d = b1 - b0
            L2 = float(d @ d)
            if L2 < 1e-12:
                return np.hypot(pts[:, 0] - b0[0], pts[:, 1] - b0[1])
            t = np.clip(((pts - b0) @ d) / L2, 0.0, 1.0)
            proj = b0 + t[:, None] * d
            return np.hypot(pts[:, 0] - proj[:, 0], pts[:, 1] - proj[:, 1])

        def best_spot(idx, placed):
            """Cheapest position for label idx with the `placed` labels fixed."""
            tx, ty = targets[idx]
            w, h = sizes[idx]
            lab = np.zeros_like(occ)
            lead_occ = np.zeros_like(occ)
            leaders = []
            boxes = []
            for j, pl in placed.items():
                if j == idx:
                    continue
                x, y, wj, hj, p0 = pl
                i0, i1, j0, j1 = cells(x - 2 * pad, x + wj + 2 * pad, y - 2 * pad, y + hj + 2 * pad)
                lab[j0:j1, i0:i1] = 1.0
                boxes.append((x - pad, x + wj + pad, y - pad, y + hj + pad))
                t1 = targets[j]
                leaders.append((p0, t1))
                n = int(np.hypot(*(t1 - p0)) // 3) + 2
                ix = np.clip(((np.linspace(p0[0], t1[0], n) - ab.x0) / cs).astype(int), 0, nx - 1)
                iy = np.clip(((np.linspace(p0[1], t1[1], n) - ab.y0) / cs).astype(int), 0, ny - 1)
                lead_occ[iy, ix] = 2000.0          # labels may not sit on a leader
            tot_sat = sat_of(occ + lead_occ)
            lsat = sat_of(lab)

            def evaluate(xs, ys):
                X, Y = np.meshgrid(xs, ys, indexing="ij")
                X, Y = X.ravel(), Y.ravel()
                px = np.clip(tx, X, X + w)
                py = np.clip(ty, Y, Y + h)
                lead = np.hypot(px - tx, py - ty)
                cost = lead.copy()
                cost += self.OVERLAP_WEIGHT * box_sum(tot_sat, X - pad, X + w + pad, Y - pad, Y + h + pad)
                cost += 1e6 * (box_sum(lsat, X - pad, X + w + pad, Y - pad, Y + h + pad) > 0)
                cost += 1e7 * (box_sum(forbid_sat, X, X + w, Y, Y + h) > 0)
                cost += 50.0 * np.clip(min_lead - lead, 0, None)
                a0 = np.column_stack([px, py])
                a1 = np.broadcast_to(np.array([tx, ty]), a0.shape)
                for (b0, b1) in leaders:
                    B0 = np.broadcast_to(b0, a0.shape); B1 = np.broadcast_to(b1, a0.shape)
                    # 1) leaders may not cross
                    cost += self.CROSS_PENALTY * cross(a0, a1, B0, B1)
                    # 2) another leader may not run through this label
                    cost += self.CROSS_PENALTY * seg_hits_box(B0, B1, X - pad, X + w + pad,
                                                              Y - pad, Y + h + pad)
                    # 3) keep leaders apart (no near-parallel bundles)
                    dmin = np.full(len(X), np.inf)
                    for f in (0.15, 0.35, 0.55, 0.75, 0.95):
                        sp = a0 + f * (a1 - a0)
                        dmin = np.minimum(dmin, pt_seg_dist(sp, b0, b1))
                    cost += self.NEAR_PENALTY * (dmin < gap_px)
                # 4) this leader may not run through any placed label
                for (bx0, bx1, by0, by1) in boxes:
                    cost += self.CROSS_PENALTY * seg_hits_box(a0, a1, bx0, bx1, by0, by1)
                # 5) prefer leaders that do not run over structure / other lines
                for f in np.linspace(0.1, 0.9, 9):
                    sx = px + f * (tx - px); sy = py + f * (ty - py)
                    ix = np.clip(((sx - ab.x0) / cs).astype(int), 0, nx - 1)
                    iy = np.clip(((sy - ab.y0) / cs).astype(int), 0, ny - 1)
                    cost += 1.5 * occ[iy, ix]
                k = int(np.argmin(cost))
                return cost[k], X[k], Y[k], np.array([px[k], py[k]])

            lo_x, hi_x = rx0 + 1, rx1 - w - 1
            lo_y, hi_y = ry0 + 1, ry1 - h - 1
            if hi_x <= lo_x or hi_y <= lo_y:
                lo_x, hi_x = ab.x0 + 1, ab.x1 - w - 1
                lo_y, hi_y = ab.y0 + 1, ab.y1 - h - 1
            # near the target first ...
            xs = np.arange(max(lo_x, tx - w - search_r), min(hi_x, tx + search_r) + step, step)
            ys = np.arange(max(lo_y, ty - h - search_r), min(hi_y, ty + search_r) + step, step)
            xs = xs[(xs >= lo_x) & (xs <= hi_x)]; ys = ys[(ys >= lo_y) & (ys <= hi_y)]
            best = None
            if len(xs) and len(ys):
                best = evaluate(xs, ys)
            # ... the whole opening only if nothing clear was found nearby
            if best is None or best[0] >= 1e4:
                full = evaluate(np.arange(lo_x, hi_x + step, 2 * step),
                                np.arange(lo_y, hi_y + step, 2 * step))
                if best is None or full[0] < best[0]:
                    best = full
            return best

        # greedy pass (highest targets first), then refine each label with
        # the others fixed so early labels do not crowd out later ones
        def solve(order):
            placed, costs = {}, {}
            for idx in order:
                c, x, y, p0 = best_spot(idx, placed)
                placed[idx] = (x, y, sizes[idx][0], sizes[idx][1], p0)
                costs[idx] = c
            for _ in range(4):
                changed = False
                for idx in order:
                    c, x, y, p0 = best_spot(idx, placed)
                    if c < costs[idx] - 1e-6:
                        placed[idx] = (x, y, sizes[idx][0], sizes[idx][1], p0)
                        costs[idx] = c
                        changed = True
                if not changed:
                    break
            # final costs with every other label fixed
            total = sum(best_spot(i, placed)[0] for i in order)
            return total, placed

        # try a few placement orders and keep the cleanest layout
        orders = [sorted(range(n_lab), key=lambda i: -targets[i][1]),
                  sorted(range(n_lab), key=lambda i: targets[i][0]),
                  sorted(range(n_lab), key=lambda i: -targets[i][0])]
        best_total, placed = None, None
        for order in orders:
            total, pl = solve(order)
            if best_total is None or total < best_total:
                best_total, placed = total, pl
            if best_total < 1e3 * n_lab:          # no crossings: good enough
                break

        for idx, (x, y, w, h, p0) in placed.items():
            ann = anns[idx]
            ann.set_ha("left"); ann.set_va("center")
            ann.xyann = (x + pad, y + h / 2.0)
            # leader leaves the box at the point nearest the target
            ann._arrow_relpos = ((p0[0] - x) / w, (p0[1] - y) / h)


# Which call-outs go on which abutment. Each label appears once; splitting
# them between the abutments keeps the labels from stacking up on one side.
CALLOUTS_LEFT = ("top_riprap", "d50", "top_apron")
CALLOUTS_RIGHT = ("bottom_riprap", "filter", "bottom_filter")


def _draw_riprap_callouts(ax, side, filter_label="Filter", keys=None):
    """
    Create the elevation / material call-outs for one sloping abutment and
    return the annotations (placed later by a CalloutPlacer).

    keys selects which call-outs this abutment carries (all when None):
        top_riprap     Top of Riprap El.      -> top of the visible riprap
        d50            Riprap D50 / thickness -> middle of the apron riprap
        top_apron      Top of Apron El.       -> top corner of the apron
        bottom_riprap  Bottom of Riprap El.   -> bottom corner of the riprap
        filter         Filter (thickness)     -> filter layer under the apron
        bottom_filter  Bottom of Filter El.   -> bottom corner of the filter
    Values are taken from this abutment's own geometry.
    """
    t = side["rr_depth"]
    toe_x, toe_y = side["toe"]
    end_x = side.get("apron_vis_end", side["apron_end"][0])
    bot_r = side["bottom_riprap"]
    bot_f = side.get("bottom_filter")
    has_filter = bool(side.get("filter")) and bot_f is not None
    vx, vy = side.get("visible_top", side["top"])
    bot_r_y = bot_r[1]
    bot_f_y = bot_f[1] if has_filter else None

    def along(f):
        """Station a fraction f along this side's visible apron."""
        return toe_x + f * (end_x - toe_x)

    # targets are spread along the apron so leaders fan out instead of
    # converging on one corner
    items = {
        # report the specified top of slope elevation; the leader points to
        # the top of the riprap that is drawn (at the wall face when cut off)
        "top_riprap": ((vx, vy), f"Top of Riprap El. {side['top'][1]:.2f}"),
        "d50": ((along(0.25), toe_y - 0.5 * t),
                f"Riprap D50 = {_fmt_d50(side['d50'])}, {t:g} ft thick"),
        "top_apron": ((along(0.75), toe_y), f"Top of Apron El. {toe_y:.2f}"),
        "bottom_riprap": ((along(0.80), bot_r_y), f"Bottom of Riprap El. {bot_r_y:.2f}"),
    }
    if has_filter:
        items["filter"] = ((along(0.55), (bot_r_y + bot_f_y) / 2.0),
                           f"{filter_label} ({side['filter_thickness']:g} ft thick)")
        items["bottom_filter"] = ((along(0.30), bot_f_y), f"Bottom of Filter El. {bot_f_y:.2f}")
    if side.get("flat"):
        items.pop("top_apron", None)          # same elevation as top of riprap
    keys = list(items) if keys is None else [k for k in keys if k in items]

    style = dict(CALLOUT_STYLE)
    style["fontsize"] = _fs(CALLOUT_STYLE["fontsize"])
    style["textcoords"] = "figure pixels"
    return [ax.annotate(items[k][1].upper(), items[k][0], xytext=(0, 0), ha="left", **style)
            for k in keys]


DIM_TIER1_PT = 14.0      # segment dimension line, points below the riprap
DIM_TIER2_PT = 30.0      # overall dimension line
DIM_FOOT_IN = 0.55       # sheet space (in) reserved below the riprap for dims


def _riprap_dimension_strings(sides):
    """
    Horizontal dimension strings for the sloping-abutment riprap.

    Returns (segments, overall, bottom_y) where segments / overall are lists
    of (x_start, x_end) stations. Segments break at every elevation change:
    top of riprap (at the wall face) -> toe of slope -> end of apron. When
    the two aprons meet or overlap they are reported as one combined apron
    from the left toe to the right toe, and the overall dimension runs from
    the left top of riprap to the right top of riprap.
    """
    info = []
    for side in sides:
        if "toe" not in side or "apron_end" not in side:
            continue
        d = side["direction"]
        top_x = side.get("visible_top", side["top"])[0]
        info.append(dict(d=d, top=float(top_x), toe=float(side["toe"][0]),
                         end=float(side["apron_end"][0]),
                         low=min(p[1] for p in (side.get("filter") or side["riprap"]))))
    if not info:
        return [], [], None
    bottom_y = min(i["low"] for i in info)
    left = next((i for i in info if i["d"] > 0), None)
    right = next((i for i in info if i["d"] < 0), None)

    segments, overall = [], []
    if left and right and left["end"] >= right["end"] - 1e-6:
        # aprons meet or overlap: one combined apron between the toes
        segments = [(left["top"], left["toe"]), (left["toe"], right["toe"]),
                    (right["toe"], right["top"])]
        overall = [(left["top"], right["top"])]
    else:
        for i in (left, right):
            if not i:
                continue
            a, b, c = i["top"], i["toe"], i["end"]
            segments += [(min(a, b), max(a, b)), (min(b, c), max(b, c))]
            overall.append((min(a, c), max(a, c)))
    segments = [sg for sg in segments if sg[1] - sg[0] > 1e-6]
    overall = [sg for sg in overall if sg[1] - sg[0] > 1e-6]
    # an overall dimension that repeats a single segment (e.g. a flat
    # blanket with no slope) is not drawn twice
    overall = [ov for ov in overall
               if sum(1 for sg in segments if sg[0] >= ov[0] - 1e-6 and sg[1] <= ov[1] + 1e-6) > 1]
    return segments, overall, bottom_y


def _draw_riprap_dimensions(ax, sides):
    """
    Draw the riprap length dimensions as construction-drawing dimension
    strings below the riprap: extension lines, dimension lines with oblique
    ticks, and the horizontal length centred above each dimension line.
    Tier 1 = segments (break at elevation changes), tier 2 = overall length.
    Offsets are in points, so the strings keep their spacing at any scale.
    """
    from matplotlib.transforms import offset_copy
    from matplotlib.lines import Line2D
    segments, overall, y = _riprap_dimension_strings(sides)
    if y is None:
        return
    fig = ax.figure
    ax._riprap_dim_bottom = y          # lets the figure reserve room below

    def tr(dy):
        return offset_copy(ax.transData, fig, x=0, y=dy, units='points')

    def add(xs, ys_pt, lw=0.5):
        for x0, x1, dy in ys_pt:
            ln = Line2D([x0, x1], [y, y], transform=tr(dy), color='black',
                        linewidth=lw, zorder=2.4)
            ax.add_line(ln)

    def tick(x, dy):
        ln = Line2D([x], [y], transform=tr(dy), marker=(2, 0, -45), markersize=6,
                    markeredgewidth=0.7, color='black', linestyle='none', zorder=2.4)
        ax.add_line(ln)

    labels = []

    def label(x0, x1, dy):
        length = x1 - x0
        ann = ax.annotate(f"{length:.1f}'", ((x0 + x1) / 2.0, y), xycoords=tr(dy),
                          xytext=(0, 1.5), textcoords='offset points', ha='center',
                          va='bottom', fontsize=_fs(6.5), zorder=3.2, annotation_clip=True,
                          bbox=dict(boxstyle='square,pad=0.1', facecolor='white',
                                    edgecolor='none'))
        labels.append((ann, x0, x1))

    # extension lines from the bottom of the riprap past the lowest tier
    ext_x = sorted({x for sg in segments + overall for x in sg})
    lowest = -(DIM_TIER2_PT if overall else DIM_TIER1_PT) - 3.0
    for x in ext_x:
        ax.annotate('', (x, y), xycoords=tr(lowest), xytext=(x, y), textcoords=tr(-3.0),
                    arrowprops=dict(arrowstyle='-', linewidth=0.4, color='black',
                                    shrinkA=0, shrinkB=0), zorder=2.4,
                    annotation_clip=True)

    for tier, sgs in ((-DIM_TIER1_PT, segments), (-DIM_TIER2_PT, overall)):
        for x0, x1 in sgs:
            add(None, [(x0, x1, tier)], lw=0.5)
            tick(x0, tier); tick(x1, tier)
            label(x0, x1, tier)
    if labels:
        ax.add_artist(_DimLabelShifter(ax, labels))


class _DimLabelShifter(matplotlib.artist.Artist):
    """
    At draw time, slide each dimension label along its dimension line to the
    spot that overlaps the least structure (piers, footings, deck), keeping
    it as close to the middle of the dimension as possible.
    """

    def __init__(self, ax, labels):
        super().__init__()
        self.axes = ax
        self.figure = ax.figure
        self._labels = labels
        self.set_zorder(3.15)

    def draw(self, renderer):
        try:
            ax = self.axes
            obstacles = []
            for pt in ax.patches:
                if pt.get_visible() and pt.get_zorder() >= 0.9:
                    bb = pt.get_window_extent(renderer)
                    if np.all(np.isfinite([bb.x0, bb.x1, bb.y0, bb.y1])):
                        obstacles.append(bb)
            for ann, x0, x1 in self._labels:
                best, best_cost = 0.5, np.inf
                for f in (0.5, 0.45, 0.55, 0.4, 0.6, 0.35, 0.65, 0.3, 0.7,
                          0.25, 0.75, 0.2, 0.8, 0.15, 0.85):
                    ann.xy = (x0 + f * (x1 - x0), ann.xy[1])
                    bb = ann.get_window_extent(renderer)
                    hit = sum(max(0.0, min(bb.x1, o.x1) - max(bb.x0, o.x0)) *
                              max(0.0, min(bb.y1, o.y1) - max(bb.y0, o.y0))
                              for o in obstacles)
                    cost = hit * 10.0 + abs(f - 0.5)
                    if cost < best_cost:
                        best, best_cost = f, cost
                    if hit == 0:
                        break
                ann.xy = (x0 + best * (x1 - x0), ann.xy[1])
        except Exception:
            pass


def _apron_open_edges(side):
    """
    Return a test f(p0, p1) -> True for outline edges that are NOT drawn:
    the finished top surface (the sloping face from the top of slope to the
    toe, and the top of the apron). The vertical end of the apron is drawn
    so the riprap and filter are closed. Without geometry info nothing is
    skipped.
    """
    if "toe" not in side or "apron_end" not in side:
        return lambda p0, p1: False
    toe_x, toe_y = side["toe"]
    end_x = side["apron_end"][0]
    lo, hi = min(toe_x, end_x), max(toe_x, end_x)
    tol = 1e-6 * max(1.0, abs(end_x), abs(toe_y))

    # finished surface of the sloping face: line from top of slope to toe
    top_x, top_y = side.get("top", (toe_x, toe_y))
    run = toe_x - top_x
    rate = (toe_y - top_y) / run if abs(run) > 1e-9 else None
    slo, shi = min(top_x, toe_x), max(top_x, toe_x)

    def on_face(x, y):
        return (rate is not None and slo - tol <= x <= shi + tol and
                abs(y - (top_y + (x - top_x) * rate)) <= 1e-6 * max(1.0, abs(top_y)))

    joined = bool(side.get("aprons_joined"))

    def skip(p0, p1):
        (x0, y0), (x1, y1) = p0, p1
        top_of_apron = (abs(y0 - toe_y) <= tol and abs(y1 - toe_y) <= tol and
                        min(x0, x1) >= lo - tol and max(x0, x1) <= hi + tol)
        end_of_apron = abs(x0 - end_x) <= tol and abs(x1 - end_x) <= tol
        slope_face = on_face(x0, y0) and on_face(x1, y1)
        # The top surface (sloping face + top of apron) is drawn. The vertical
        # end of the apron closes the riprap and filter only when the two
        # aprons are separate; when they meet or overlap they form one
        # continuous apron, so the end lines are left out.
        # Return `top_of_apron or slope_face` here to leave the top open.
        return joined and end_of_apron
    return skip


def _draw_open_outline(ax, pts, skip, linewidth, zorder):
    """Draw a closed polygon's border, leaving out edges where skip() is True."""
    from matplotlib.collections import LineCollection
    pts = [tuple(map(float, p)) for p in pts]
    segs = [(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))
            if not skip(pts[i], pts[(i + 1) % len(pts)])]
    if segs:
        ax.add_collection(LineCollection(segs, colors="black", linewidths=linewidth,
                                         capstyle="round", zorder=zorder),
                          autolim=False)


def _rock_px_func(side, rock_scale=1.0):
    """
    Typical rock size (D50) in screen pixels for one abutment.

    HEC-23 riprap thickness is 2*D50, so D50 is half the riprap layer's
    on-screen thickness. The thinner of the sloping face and the apron (as
    actually drawn, including any vertical exaggeration) is used, so roughly
    two rocks always fit across the layer.
    """
    t = float(side.get("rr_depth", 2.0))
    d50_frac = float(side.get("d50", t / 2.0)) / t     # D50 as a fraction of thickness
    m = side["slope_h"] / side["slope_v"]
    if m <= 0:                                        # flat blanket: thickness is vertical
        def flat_func(ax):
            (x0, y0), (x1, y1) = ax.transData.transform([(0, 0), (1, 1)])
            return d50_frac * t * abs(y1 - y0) * (rock_scale or 1.0)
        return flat_func
    k = np.sqrt(1.0 + 1.0 / m ** 2)

    def func(ax):
        (x0, y0), (x1, y1) = ax.transData.transform([(0, 0), (1, 1)])
        px_x, px_y = abs(x1 - x0), abs(y1 - y0)       # pixels per ft in x and y
        apron_px = t * px_y
        # vertical offset t*k on screen, measured normal to the drawn slope
        screen_rise_per_run = (px_y / px_x) / m
        face_px = t * k * px_y / np.sqrt(1.0 + screen_rise_per_run ** 2)
        return d50_frac * min(apron_px, face_px) * (rock_scale or 1.0)
    return func


def generate_irregular_shape( left_p_x,left_p_y,rr_size,num_points=4):
    """
    Generate an irregular 2D closed shape by sampling points at random distances
    from the origin with random angles.
    """
    rand_x = []
    rand_y = []
    if num_points < 3:
        raise ValueError("An irregular shape must have at least 3 points.")

    # Random angles (sorted so the polygon does not self-intersect)
    
    for x , y in zip(left_p_x,left_p_y):
        
        rand_x.append([np.random.uniform(x-rr_size/2, x+rr_size/2,num_points),np.random.uniform(y-rr_size/2, y+rr_size/2, num_points)])
        rand_y.append(np.random.uniform(y-rr_size/2, y+rr_size/2, num_points))
        
    angles_x = rand_x
   
   
    angles_y = rand_y
   
    
    

    # Random radius for each angle
    

    return rand_x  # shape (num_points, 2)

def get_top_y(x, slope, intercept):
    return slope * x + intercept
def calculate_slope_intercept(x_min, x_max, y_min, y_max):
    slope = (y_max - y_min) / (x_max - x_min)
    intercept = y_min - slope * x_min
    return slope, intercept

def get_bottom_y(x, slope, intercept, rr_depth):
    return get_top_y(x, slope, intercept) - rr_depth



def draw_totalScour(contraction_station,total_scour_arr,left_idx,left_abut_shift,pier_data_dict,all_pile_elements,ground_line,right_idx,right_abut_shift,contract_elev,left_abut_match,right_abut_match,recur,lateral_stability):
    if recur == 0:
        if lateral_stability == "Yes":
            total_scour_plot = np.array([contraction_station,total_scour_arr])
            total_scour_plot[1][:(left_idx+left_abut_shift)] = [pier_data_dict[all_pile_elements['Bent ID'][0]]['Scour Elevation 100yr'] for i in range(len(ground_line['Offset Station'][:(left_idx+left_abut_shift)]))]
            total_scour_plot[1][(right_idx+right_abut_shift):] =[pier_data_dict[all_pile_elements['Bent ID'][1]]['Scour Elevation 100yr'] for i in range(len(total_scour_plot[0])-(right_idx+right_abut_shift))]
            total_scour_plot[1][left_idx+left_abut_shift:right_idx+right_abut_shift] = [contract_elev[0] for i in range((right_idx+right_abut_shift)-(left_idx+left_abut_shift))]
            total_scour_plot[1][left_idx+left_abut_match:left_idx+left_abut_shift] = np.nan
            total_scour_plot[0][left_idx+left_abut_match:left_idx+left_abut_shift] =np.nan
            
            total_scour_plot[0][left_idx+left_abut_match:left_idx+left_abut_shift+left_abut_match] =np.nan
            total_scour_plot[1][right_idx+right_abut_shift:right_idx+right_abut_match] = np.nan
            total_scour_plot[0][right_idx+right_abut_shift:right_idx+right_abut_match] =np.nan
            total_scour_plot = total_scour_plot[:, ~np.isnan(total_scour_plot).any(axis=0)]
            return total_scour_plot
        elif lateral_stability == "No":
            total_scour_plot = np.array([contraction_station,total_scour_arr])
            total_scour_plot[1][:(left_idx+left_abut_shift)] = [pier_data_dict[all_pile_elements['Bent ID'][0]]['Scour Elevation 100yr'] for i in range(len(ground_line['Offset Station'][:(left_idx+left_abut_shift)]))]
            total_scour_plot[1][(right_idx+right_abut_shift):] =[pier_data_dict[all_pile_elements['Bent ID'][1]]['Scour Elevation 100yr'] for i in range(len(total_scour_plot[0])-(right_idx+right_abut_shift))]
            total_scour_plot[1][left_idx+left_abut_shift:right_idx+right_abut_shift] = [contract_elev[0] for i in range((right_idx+right_abut_shift)-(left_idx+left_abut_shift))]
            total_scour_plot[1][left_idx+left_abut_match:left_idx+left_abut_shift] = np.nan
            total_scour_plot[0][left_idx+left_abut_match:left_idx+left_abut_shift] =np.nan
       
            total_scour_plot[0][left_idx+left_abut_match:left_idx+left_abut_shift+left_abut_match] =np.nan
            total_scour_plot[1][right_idx+right_abut_shift:right_idx+right_abut_match] = np.nan
            total_scour_plot[0][right_idx+right_abut_shift:right_idx+right_abut_match] =np.nan
            total_scour_plot = total_scour_plot[:, ~np.isnan(total_scour_plot).any(axis=0)]
            return total_scour_plot
    if recur == 1:
        total_scour_plot = np.array([contraction_station,total_scour_arr])
        total_scour_plot[1][:(left_idx+left_abut_shift)] = [pier_data_dict[all_pile_elements['Bent ID'][0]]['Scour Elevation 500yr'] for i in range(len(ground_line['Offset Station'][:(left_idx+left_abut_shift)]))]
        total_scour_plot[1][(right_idx+right_abut_shift):] =[pier_data_dict[all_pile_elements['Bent ID'][1]]['Scour Elevation 500yr'] for i in range(len(total_scour_plot[0])-(right_idx+right_abut_shift))]
        total_scour_plot[1][left_idx+left_abut_shift:right_idx+right_abut_shift] = [contract_elev[0] for i in range((right_idx+right_abut_shift)-(left_idx+left_abut_shift))]

        total_scour_plot[1][left_idx+left_abut_match:left_idx+left_abut_shift] = np.nan
        total_scour_plot[0][left_idx+left_abut_match:left_idx+left_abut_shift] =np.nan
        total_scour_plot[1][right_idx+right_abut_shift:right_idx+right_abut_match] = np.nan
        total_scour_plot[0][right_idx+right_abut_shift:right_idx+right_abut_match] =np.nan
        total_scour_plot = total_scour_plot[:, ~np.isnan(total_scour_plot).any(axis=0)]
        return total_scour_plot
def clean_contractionScour(contract_array_plot,left_idx,left_abut_shift,right_idx,right_abut_shift,left_abut_match,right_abut_match):
    contract_array_plot[0][:left_idx+left_abut_shift+left_abut_match] = np.nan
    contract_array_plot[1][:left_idx+left_abut_shift+left_abut_match] = np.nan
    contract_array_plot[0][right_idx+right_abut_match+right_abut_shift:] = np.nan
    contract_array_plot[1][right_idx+right_abut_match+right_abut_shift:] = np.nan

    return contract_array_plot

def clean_LTD(ltd_array_plot,left_idx,right_idx,left_abut_match,right_abut_match):
    
    ltd_array_plot[0][:left_idx+left_abut_match] = np.nan
    ltd_array_plot[1][:left_idx+left_abut_match] = np.nan
    ltd_array_plot[0][right_idx+right_abut_match:] = np.nan
    ltd_array_plot[1][right_idx+right_abut_match:] = np.nan
    #ltd_array_plot = ltd_array_plot[:, ~np.isnan(ltd_array_plot).any(axis=0)]

    return ltd_array_plot

def calculate_pier_data(pier_data_dict,pier_id,cse_data):
    """
    Calculates the plotting data for a pier based on its ID.
    Args:
        pier_data_dict (dict): Dictionary containing pier data.
        pier_id (str): ID of the pier.
    Returns:
        tuple: Two lists containing the plotting data for the left and right sides of the pier.
    """
    # Initialize lists to hold the plotting data for the left and right sides of the pier
    pier_plotting_data_left = []
    pier_plotting_data_right = []
    cse_data 
    
    pier_data = pier_data_dict[pier_id]
    #x1, y1
    # Calculate the plotting data for the left and right sides of the pier by taking the pier data and calculating the coordinates based on the pier stem top width, bottom width, footing cap width, and footing width.
    pier_plotting_data_left.append([pier_data['Bent CL Sta']-(pier_data['Pier Stem Top Width']/2),pier_data['Low Chord Elev']])
    #x2, y2
    pier_plotting_data_left.append([pier_data['Bent CL Sta']-(pier_data['Pier Stem Bottom Width']/2),(pier_data['Bottom of Footing Elev'] + pier_data['Footing Cap Height'] + pier_data['Footing Height'])])
    #x3, y3
    pier_plotting_data_left.append([pier_data['Bent CL Sta']-pier_data['Footing Cap Width']/2,(pier_data['Bottom of Footing Elev'] + pier_data['Footing Cap Height'] + pier_data['Footing Height'])])
    #x4, y4
    pier_plotting_data_left.append([pier_data['Bent CL Sta']-pier_data['Footing Cap Width']/2,(pier_data['Bottom of Footing Elev']+pier_data['Footing Height'])])
    #x5, y5
    pier_plotting_data_left.append([pier_data['Bent CL Sta']-(pier_data['Footing Width']/2),(pier_data['Bottom of Footing Elev']+pier_data['Footing Height'])])
    #x6, y6
    pier_plotting_data_left.append([pier_data['Bent CL Sta']-(pier_data['Footing Width']/2),pier_data['Bottom of Footing Elev']])
    #x7, y7
    pier_plotting_data_left.append([pier_data['Bent CL Sta'],pier_data['Bottom of Footing Elev']])


    #x1, y1
    pier_plotting_data_right.append([pier_data['Bent CL Sta']+(pier_data['Pier Stem Top Width']/2),pier_data['Low Chord Elev']])
    #x2, y2
    pier_plotting_data_right.append([pier_data['Bent CL Sta']+(pier_data['Pier Stem Bottom Width']/2),(pier_data['Bottom of Footing Elev'] + pier_data['Footing Cap Height'] + pier_data['Footing Height'])])
    #x3, y3
    pier_plotting_data_right.append([pier_data['Bent CL Sta']+pier_data['Footing Cap Width']/2,(pier_data['Bottom of Footing Elev'] + pier_data['Footing Cap Height'] + pier_data['Footing Height'])])
    #x4, y4
    pier_plotting_data_right.append([pier_data['Bent CL Sta']+pier_data['Footing Cap Width']/2,(pier_data['Bottom of Footing Elev']+pier_data['Footing Height'])])
    #x5, y5
    pier_plotting_data_right.append([pier_data['Bent CL Sta']+(pier_data['Footing Width']/2),(pier_data['Bottom of Footing Elev']+pier_data['Footing Height'])])
    #x6, y6
    pier_plotting_data_right.append([pier_data['Bent CL Sta']+(pier_data['Footing Width']/2),pier_data['Bottom of Footing Elev']])
    #x7, y7
    pier_plotting_data_right.append([pier_data['Bent CL Sta'],pier_data['Bottom of Footing Elev']])
    cse_data.append([pier_data['Bent CL Sta'], pier_data['cse']])

    return pier_plotting_data_left, pier_plotting_data_right,cse_data
